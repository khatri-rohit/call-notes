"""What the app is doing now: nothing, or recording a call.

Requests exist only while no call is running, so nothing that is said in a call can become a
command. Only the window uses this. The command line does one thing at a time anyway.
"""

import shutil
import threading
from collections.abc import Callable, Sequence
from contextlib import ExitStack
from dataclasses import dataclass, replace

import numpy as np
import soxr

from callnotes import apps, audio, live, pipeline, sources, storage, wav
from callnotes.ask import answer, ask, suggest_title
from callnotes.config import Settings
from callnotes.edit import edit_notes, put_block
from callnotes.models import (
    Block,
    BlockId,
    CallNotesError,
    Change,
    NoteEdits,
    Page,
    PageId,
    Speaker,
)
from callnotes.store import Store
from callnotes.transcription import transcribe_piece

MAX_SPEECH_SECONDS = 120
# A sentence that goes on after a breath begins with one of these, in English or Hinglish.
_GOING_ON = frozenset(
    "and or but so then also plus with without including like such as than that which who "
    "where when while because since if unless until to for from in on at of by into between "
    "before after through aur ya phir lekin kyunki toh jo jisme ki ke ka mein".split()
)

Event = live.Event | audio.Event


@dataclass(frozen=True)
class Picked:
    """What to record, by the names that Windows shows. Without an app, "Them" is
    everything on the speaker."""

    app: str
    speaker: str
    microphone: str


def describe(event: audio.Event) -> str:
    """Say what happened to the recording, in one short sentence."""
    match event:
        case audio.Switched(speaker, name, was_unplugged):
            verb = "using" if speaker is Speaker.ME else "recording"
            start = "Unplugged. Now" if was_unplugged else "Now"
            return f"{start} {verb} {name}."
        case audio.Silent(Speaker.ME):
            return "No sound from your microphone. Is it muted?"
        case audio.Silent():
            return "Nothing heard from the other side yet."
        case audio.HeardAgain(Speaker.ME):
            return "Your microphone can be heard again."
        case audio.HeardAgain():
            return "The other side can be heard."
        case audio.Failed(speaker, reason):
            who = "your microphone" if speaker is Speaker.ME else "the other side"
            return f"Recording of {who} stopped: {reason}. What was recorded is kept."


def add_spoken(before: str, said: str) -> str:
    """Add what was just said to what is in the line already. A request often takes a few
    breaths, and Whisper writes each as a sentence of its own, so one that goes on is joined.
    """
    before = before.rstrip().removesuffix("...").removesuffix("…")
    said = said.strip()
    if not before or not said:
        return before or said
    is_question = before.endswith(("?", "!"))
    if said.split()[0].strip(",").lower() in _GOING_ON and not is_question:
        before = before.removesuffix(".")
        said = said[0].lower() + said[1:]
    return f"{before} {said}"


def find_app(name: str) -> apps.App:
    """Find an app by its full name. One that is not open joins when it opens."""
    found = [app for app in apps.list_apps() if app.name == name]
    return found[0] if found else apps.App(name, 0)


class Idle:
    """No call is running."""

    def __init__(self, settings: Settings) -> None:
        """Be ready for a call or a request."""
        self._settings = settings

    def start(
        self,
        picked: Picked,
        on_event: Callable[[Event], None],
        *,
        with_notes: bool = True,
    ) -> "InCall":
        """Record a new call, with live lines and notes unless told otherwise. It either
        records when this returns, or fails and leaves nothing behind. Events arrive on
        other threads."""
        return InCall(self._settings, picked, on_event, with_notes=with_notes)

    def ask(
        self,
        page: PageId,
        request: str,
        target: BlockId | None,
        is_wanted: Callable[[], bool] = lambda: True,
    ) -> Page | None:
        """Carry out a request on a page, name the page if it has no title, and save it.
        None means that it was no longer wanted when the answer came, so nothing was
        changed."""
        if not self._settings.uses_notes:
            raise CallNotesError("No notes model is chosen. Open Settings to pick one.")
        store = Store(self._settings)
        before = store.load(page)
        made = ask(self._settings, before, store.load_lines(page), request, target)

        def carry_out(now: Page) -> Page:
            """Put what was made on the page."""
            if isinstance(made, NoteEdits):
                return edit_notes(now, made)
            return put_block(now, made, is_new=target is None)

        title = ""
        if not before.title and is_wanted():
            title = suggest_title(self._settings, carry_out(before))
        if not is_wanted():
            return None

        def change(now: Page) -> Page:
            """Change the page, which may be another by now, and name it if nobody did. Both
            are one step for Undo."""
            new = carry_out(now)
            return new if new.title else replace(new, title=title)

        return store.change(page, change)

    def answer(self, pages: Sequence[Page], question: str) -> tuple[Block, ...]:
        """Answer a question from several pages. Nothing is changed or saved."""
        if not self._settings.uses_notes:
            raise CallNotesError("No notes model is chosen. Open Settings to pick one.")
        store = Store(self._settings)
        read = [(page, store.load_lines(page.id)) for page in pages]
        return answer(self._settings, read, question)

    def listen(self, microphone: str) -> "Speech":
        """Begin to listen to a spoken request."""
        return Speech(self._settings, microphone)


class InCall:
    """A call is being recorded, with live lines and notes. Without those, the notes come
    from the full pass after the call."""

    def __init__(
        self,
        settings: Settings,
        picked: Picked,
        on_event: Callable[[Event], None],
        *,
        with_notes: bool,
    ) -> None:
        """Start to record. If anything fails, everything is closed again."""
        self._settings = settings
        self._store = Store(settings)
        self._on_event = on_event
        self.picked = picked
        self.call = storage.new_call(settings)
        self._stopping = threading.Lock()
        self._opened: ExitStack | None = None
        self._live: live.Live | None = None
        with ExitStack() as opened:
            opened.enter_context(storage.recording_lock(settings))
            system = opened.enter_context(sources.open_audio())
            me = sources.find_device(system, picked.microphone, speaker=False)
            them = (
                sources.OneApp(find_app(picked.app))
                if picked.app
                else sources.find_device(system, picked.speaker, speaker=True)
            )
            if not isinstance(me, sources.Microphone):
                raise CallNotesError("No microphone found. Connect one, then start again.")
            if them is None or isinstance(them, sources.Microphone):
                raise CallNotesError("No speaker found to record.")
            self._recorder = audio.Recorder(system, me, them, self.call, self._on_change)
            opened.enter_context(self._recorder)
            if with_notes:
                self._live = opened.enter_context(self._follow(opened))
            # Everything works, so it stays open until stop() instead of closing here.
            self._opened = opened.pop_all()

    @property
    def page(self) -> PageId:
        """The page of this call."""
        return PageId(self.call.name)

    @property
    def elapsed(self) -> float:
        """How long the call is recorded already, in seconds."""
        return self._recorder.elapsed

    @property
    def tracks(self) -> dict[Speaker, audio.Track]:
        """What is recorded on each side, with its level and whether it was silent."""
        return self._recorder.tracks

    @property
    def saved_seconds(self) -> dict[Speaker, float]:
        """How much of each side is on disk. 0 means that nothing was recorded."""
        return {side: storage.seconds_saved(self.call.audio(side)) for side in Speaker}

    def _follow(self, opened: ExitStack) -> live.Live:
        """Prepare the lines and notes of this recording. A recording that has only just
        begun is deleted if that fails."""
        try:
            return live.Live(
                self._settings,
                self.call,
                self.picked.app,
                lambda: self._recorder.elapsed,
                self._on_event,
            )
        except Exception:
            opened.close()
            shutil.rmtree(self.call.folder)
            raise

    def switch(self, picked: Picked) -> None:
        """Record something else from now on, in the same files."""
        if picked.microphone != self.picked.microphone:
            self._recorder.switch_device(Speaker.ME, picked.microphone)
        if picked.app and picked.app != self.picked.app:
            self._recorder.switch_app(find_app(picked.app))
        elif not picked.app and (self.picked.app or picked.speaker != self.picked.speaker):
            self._recorder.switch_device(Speaker.THEM, picked.speaker)
        self.picked = picked

    def change(self, edit: Callable[[Page], Page]) -> Page:
        """Change the page during the call, such as ticking a task."""
        if self._live is None:
            raise CallNotesError("The notes of this call are made after it ends.")
        return self._live.change(edit)

    def stop(self) -> Idle:
        """End the call. The recording and everything so far are saved. Called from any
        thread, also the one that noticed a failed recording; it ends the call only once.
        """
        with self._stopping:
            opened, self._opened = self._opened, None
            if opened:
                opened.close()
        return Idle(self._settings)

    def _on_change(self, event: audio.Event) -> None:
        """Keep a record of another device, and pass the event on. A recording that can no
        longer be saved ends the call, so that nothing after it is believed to be recorded.
        """
        if isinstance(event, audio.Switched):
            change = Change(round(self.elapsed, 1), describe(event))
            self._store.add_change(self.page, change)
        self._on_event(event)
        if isinstance(event, audio.Failed):
            self.stop()


class Speech:
    """Listens to one spoken request. The sound is kept in memory only."""

    def __init__(self, settings: Settings, microphone: str) -> None:
        """Begin to listen, and get Whisper ready meanwhile."""
        self._settings = settings
        self._parts: list[bytes] = []
        self._opened = ExitStack()
        self._failure: Exception | None = None
        self._getting_ready = threading.Thread(target=self._prepare, daemon=True)
        with ExitStack() as opened:
            system = opened.enter_context(sources.open_audio())
            source = sources.find_device(system, microphone, speaker=False)
            if source is None:
                raise CallNotesError("No microphone found. You can type instead.")
            self._source = source
            self._stream = sources.open_stream(system, source, self._parts.append, self._fail)
            opened.callback(self._stream.close)
            self._stream.start()
            self._opened = opened.pop_all()
        self._getting_ready.start()

    def cancel(self) -> None:
        """Stop listening, and forget what was said."""
        self._opened.close()

    def finish(self) -> str:
        """Stop listening and return the words, or "" if there were none."""
        self._opened.close()
        size = MAX_SPEECH_SECONDS * self._source.sample_rate * self._source.channels
        sound = np.frombuffer(b"".join(self._parts), np.int16)[:size]
        mono = sound.reshape(-1, self._source.channels).mean(axis=1).astype(np.int16)
        samples = soxr.resample(mono, self._source.sample_rate, wav.SAMPLE_RATE)
        self._getting_ready.join()
        if self._failure:
            raise CallNotesError(f"Speech cannot be used now. {self._failure}")
        if wav.is_silent(samples):
            return ""
        lines = transcribe_piece(self._settings, Speaker.ME, 0, samples)
        return " ".join(line.text for line in lines)

    def _prepare(self) -> None:
        """Start Whisper if it is not running."""
        try:
            pipeline.prepare_speech(self._settings, lambda _: None)
        except Exception as e:
            self._failure = e

    def _fail(self, error: Exception) -> None:
        """Remember why the microphone stopped."""
        self._failure = error
