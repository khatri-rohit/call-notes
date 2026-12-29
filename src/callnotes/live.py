"""Follow a call while it is recorded: pieces of audio become lines, and lines become notes.

It only reads the growing recordings, so it can never slow down or harm them. One thread
makes lines and another makes notes, so slow notes never delay lines. A third says how both
are doing, so that it is told even while they wait for an answer. Whatever fails is tried
again. The full pass after the call makes everything again anyway.
"""

import threading
import time
from collections import deque
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, replace
from pathlib import Path
from types import TracebackType
from typing import Self

import numpy as np
import requests

from callnotes import pipeline, wav
from callnotes.config import Settings
from callnotes.edit import take_model_notes
from callnotes.models import (
    CallNotesError,
    CallStatus,
    Flow,
    Mode,
    Notes,
    Page,
    PageId,
    Speaker,
    Utterance,
    call_status,
)
from callnotes.review import tidy_notes
from callnotes.storage import Call, call_info
from callnotes.store import Store
from callnotes.transcription import SUBTITLE_PHRASES, transcribe_piece
from callnotes.update import EARLIER_LINES, PART_LINES, update

WINDOW = wav.SAMPLE_RATE // 10  # loudness is measured in steps of 0.1 seconds
PAUSE_WINDOWS = 7  # a pause this long ends a piece
LONGEST_WINDOWS = 150  # a piece without a pause is cut here
CUT_SEARCH_WINDOWS = 30  # at the quietest moment of its last part
BEFORE_WINDOWS = 3  # kept from before the speech, so its first sound is not lost
SHORTEST_WINDOWS = 2  # less loud than this is a click
NOISE_WINDOWS = 300  # how far back the noise of the room is measured
QUIETEST_SPEECH = 40.0
LOUDEST_NOISE = 1_500.0
# Whisper invents words in a quiet piece of noise, because it is made louder first. In seven
# real calls, nothing below this loudness was speech, nor anything far below the speaker's own
# voice. What is left out here is still in the recording, so the full pass hears it.
QUIETEST_PIECE = 300.0
QUIETEST_SHARE = 0.1

POLL_SECONDS = 0.2
LATE_SECONDS = 1.0  # Windows sends nothing while an app is quiet, which is a pause too
PIECE_TIMEOUT = 30.0
HEARING_SECONDS = 1.0  # how much more must be said before the caption is made again
PIECE_ATTEMPTS = 3
RETRY_SECONDS = 5.0
NOTES_AFTER_LINES = 3
NOTES_AFTER_QUIET = 2.0  # seconds without a new line
NOTES_AFTER_SECONDS = 10.0
LIVE_REPLY_SECONDS = 120.0
TIDY_AFTER_NOTES = 8  # new ones since the list was tidied


@dataclass(frozen=True)
class NewLine:
    """Something was said."""

    line: Utterance


@dataclass(frozen=True)
class Hearing:
    """Somebody is still speaking. The words can change until the line is complete."""

    speaker: Speaker
    text: str


@dataclass(frozen=True)
class NewNotes:
    """The notes changed."""

    before: Notes
    page: Page


@dataclass(frozen=True)
class Trouble:
    """Lines or notes are delayed. The recording goes on."""

    message: str


@dataclass(frozen=True)
class Status:
    """What works now. Replaces a disappearing toast."""

    status: CallStatus


Event = NewLine | Hearing | NewNotes | Trouble | Status | pipeline.Event


@dataclass(frozen=True)
class Piece:
    """Speech between two pauses, with the sample at which it starts."""

    start: int
    samples: wav.Samples


class Cutter:
    """Cuts the sound of one side into pieces at its pauses."""

    def __init__(self) -> None:
        """Start at the beginning of a recording."""
        self._position = 0  # of the first sample in _rest
        self._rest = np.zeros(0, np.int16)
        self._windows: list[wav.Samples] = []  # the current piece, or what was before it
        self._levels: list[float] = []  # the loudness of each of them
        self._loud = 0
        self._quiet = 0  # in a row
        self._recent: deque[float] = deque(maxlen=NOISE_WINDOWS)

    @property
    def is_speaking(self) -> bool:
        """Whether a piece has begun."""
        return self._loud > 0

    @property
    def position(self) -> int:
        """How many samples have arrived."""
        return self._position + len(self._rest)

    def add(self, samples: wav.Samples) -> list[Piece]:
        """Add new sound, and return the pieces that ended in it."""
        sound = np.concatenate([self._rest, samples])
        pieces = []
        whole = len(sound) - len(sound) % WINDOW
        for start in range(0, whole, WINDOW):
            self._position += WINDOW
            if piece := self._add_window(sound[start : start + WINDOW]):
                pieces.append(piece)
        self._rest = sound[whole:]
        return pieces

    def unfinished(self) -> Piece | None:
        """Return what was said since the last pause, or None while nobody speaks."""
        if not self.is_speaking or not self._windows:
            return None
        samples = np.concatenate(self._windows)
        return Piece(self._position - len(samples), samples)

    def end_piece(self) -> Piece | None:
        """End the current piece now. None means that it was no speech."""
        if len(self._rest) and self._windows:
            self._windows.append(self._rest)
            self._levels.append(0.0)
            self._position += len(self._rest)
            self._rest = np.zeros(0, np.int16)
        return self._take(len(self._windows))

    def _add_window(self, window: wav.Samples) -> Piece | None:
        """Add 0.1 seconds, and return the piece if this ends it."""
        level = float(np.sqrt(np.mean(window.astype(np.float32) ** 2)))
        self._recent.append(level)
        self._windows.append(window)
        self._levels.append(level)
        if level > self._limit():
            self._loud += 1
            self._quiet = 0
        else:
            self._quiet += 1
        if not self.is_speaking:
            del self._windows[:-BEFORE_WINDOWS], self._levels[:-BEFORE_WINDOWS]
            return None
        if self._quiet >= PAUSE_WINDOWS:
            return self._take(len(self._windows))
        if len(self._windows) >= LONGEST_WINDOWS:
            last_part = self._levels[-CUT_SEARCH_WINDOWS:]
            quietest = len(self._windows) - len(last_part) + int(np.argmin(last_part))
            return self._take(quietest + 1)
        return None

    def _limit(self) -> float:
        """How loud speech must be: clearly above the noise of the room."""
        noise = float(np.percentile(self._recent, 10)) if len(self._recent) > 20 else 0.0
        return max(QUIETEST_SPEECH, min(3 * noise, LOUDEST_NOISE))

    def _take(self, count: int) -> Piece | None:
        """Return the first windows as a piece, and go on with those after it."""
        start = self._position - sum(map(len, self._windows))
        taken, self._windows = self._windows[:count], self._windows[count:]
        self._levels = self._levels[count:]
        was_speech = self._loud >= SHORTEST_WINDOWS
        self._loud = sum(level > self._limit() for level in self._levels)
        self._quiet = 0
        return Piece(start, np.concatenate(taken)) if was_speech else None


class Follower:
    """Reads one side's recording while it grows."""

    def __init__(self, path: Path) -> None:
        """Follow this file from its beginning."""
        self._path = path
        self._cutter = Cutter()
        self._loudest = 0.0

    def read(self, elapsed: float) -> list[Piece]:
        """Return the pieces that ended since last time. `elapsed` is the time since the
        recording began, which shows a pause when nothing arrives."""
        with self._path.open("rb") as file:
            file.seek(wav.HEADER_BYTES + 2 * self._cutter.position)
            data = file.read()
        pieces = self._cutter.add(np.frombuffer(data[: len(data) // 2 * 2], np.int16))
        is_late = elapsed - self._cutter.position / wav.SAMPLE_RATE > LATE_SECONDS
        if is_late and self._cutter.is_speaking and (piece := self._cutter.end_piece()):
            pieces.append(piece)
        return [piece for piece in pieces if self._is_loud_enough(piece)]

    def unfinished(self) -> Piece | None:
        """Return the piece that is being spoken now, if it is long and loud enough."""
        piece = self._cutter.unfinished()
        if piece is None or len(piece.samples) < HEARING_SECONDS * wav.SAMPLE_RATE:
            return None
        return piece if self._is_loud_enough(piece) else None

    def _is_loud_enough(self, piece: Piece) -> bool:
        """Whether this can be the speaker, and not only the noise of the room."""
        loudness = wav.loudness(piece.samples)
        self._loudest = max(self._loudest, loudness)
        return loudness >= max(QUIETEST_PIECE, QUIETEST_SHARE * self._loudest)


class Live:
    """Makes lines and notes for as long as its "with" block runs.

    Events arrive on other threads. Nothing is saved or reported after the block ends.
    """

    def __init__(
        self,
        settings: Settings,
        call: Call,
        app: str,
        clock: Callable[[], float],
        on_event: Callable[[Event], None],
    ) -> None:
        """Follow the recording in this call's folder. The clock gives its length."""
        self._settings = settings
        self._store = Store(settings)
        self._call = call
        self._app = app
        self._clock = clock
        self._on_event = on_event
        self._followers = {speaker: Follower(call.audio(speaker)) for speaker in Speaker}
        self._captioned = dict.fromkeys(Speaker, 0)  # up to which sample
        self._ended = threading.Event()
        self._lock = threading.Lock()  # for everything below, and for saving
        self._lines: list[Utterance] = []
        self._waiting: dict[Utterance, float] = {}  # lines without notes yet, and since when
        self._waiting_since = 0.0
        self._page = Page(PageId(call.name))
        self._speech_ready = False
        self._speech_ok = True
        self._notes_ok = True
        self._piece_since = 0.0
        self._status = CallStatus(Flow.STARTING, Flow.WORKING, "")
        # From the first moment, so that a call that is cut off is finished after a restart.
        self._save_page(self._page)

    def __enter__(self) -> Self:
        """Start all threads."""
        for work in (self._make_lines, self._make_notes, self._watch):
            threading.Thread(target=work, daemon=True).start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """End at once. A request that is still running is ignored when it returns."""
        with self._lock:
            self._ended.set()

    def change(self, edit: Callable[[Page], Page]) -> Page:
        """Apply a change of the user during the call, and save it."""
        with self._lock:
            if self._ended.is_set():
                raise CallNotesError("The call has ended. Try again.")
            self._save_page(edit(self._page))
            return self._page

    def _save_page(self, page: Page) -> None:
        """Save the page. Only call this while holding the lock."""
        info = replace(call_info(self._call, self._app), is_final=False)
        self._page = self._store.save(replace(page, call=info), keep_history=False)

    def _watch(self) -> None:
        """Tell the window when lines or notes fall behind, stop or work again. Only this
        thread does, because the others can be waiting for the answer that is late."""
        while not self._ended.wait(POLL_SECONDS):
            now = time.monotonic()
            piece_since = self._piece_since
            with self._lock:
                oldest = min(self._waiting.values(), default=None)
            status = call_status(
                speech_ready=self._speech_ready,
                speech_ok=self._speech_ok,
                notes_ok=self._notes_ok,
                piece_age=now - piece_since if piece_since else None,
                line_age=None if oldest is None else now - oldest,
            )
            if status != self._status:
                self._status = status
                self._report(Status(status))

    def _report(self, event: Event) -> None:
        """Pass on an event, unless the call has ended."""
        if not self._ended.is_set():
            self._on_event(event)

    def _make_lines(self) -> None:
        """Turn sound into lines until the call ends."""
        self._start_speech()
        pieces: list[tuple[Speaker, Piece]] = []
        attempts = 0
        while not self._ended.is_set():
            try:
                for speaker, follower in self._followers.items():
                    pieces += [(speaker, piece) for piece in follower.read(self._clock())]
                if not pieces:
                    # Complete lines come first, so captions can never delay them.
                    if not self._caption():
                        self._ended.wait(POLL_SECONDS)
                    continue
                speaker, piece = pieces[0]
                # Since it was said, so a queue that grows is noticed too.
                said = (piece.start + len(piece.samples)) / wav.SAMPLE_RATE
                self._piece_since = time.monotonic() - max(0.0, self._clock() - said)
                self._add_lines(
                    transcribe_piece(
                        self._settings,
                        speaker,
                        piece.start / wav.SAMPLE_RATE,
                        piece.samples,
                        PIECE_TIMEOUT,
                    )
                )
                del pieces[0]
                attempts = 0
                self._speech_ok = True
                self._piece_since = 0.0
            except Exception as e:
                # While Whisper is away, pieces wait. One that it refuses must not block
                # the others.
                is_away = isinstance(e, requests.ConnectionError)
                attempts += not is_away
                if pieces and attempts >= PIECE_ATTEMPTS:
                    del pieces[0]
                    attempts = 0
                self._speech_ok = False
                self._report(Trouble("Lines are delayed. The recording goes on."))
                self._ended.wait(RETRY_SECONDS)

    def _caption(self) -> bool:
        """Show the words of whoever is speaking now. Returns whether there was anything new."""
        for speaker, follower in self._followers.items():
            piece = follower.unfinished()
            if piece is None:
                continue
            end = piece.start + len(piece.samples)
            if end - self._captioned[speaker] < HEARING_SECONDS * wav.SAMPLE_RATE:
                continue
            self._captioned[speaker] = end
            start = piece.start / wav.SAMPLE_RATE
            lines = transcribe_piece(
                self._settings, speaker, start, piece.samples, PIECE_TIMEOUT
            )
            text = " ".join(line.text for line in lines)
            # The start of a word can sound like noise. The complete line follows anyway.
            if text and text.lower().strip(" .,!?") not in SUBTITLE_PHRASES:
                self._report(Hearing(speaker, text))
            return True
        return False

    def _start_speech(self) -> None:
        """Start Whisper and load its model, which takes a while, before anyone speaks."""
        while not self._ended.is_set():
            try:
                pipeline.prepare_speech(self._settings, self._report)
                silence = np.zeros(wav.SAMPLE_RATE, np.int16)
                transcribe_piece(self._settings, Speaker.ME, 0, silence)
                self._speech_ready = True
                self._speech_ok = True
                return
            except (CallNotesError, requests.RequestException) as e:
                self._speech_ready = False
                self._report(Trouble(f"No lines yet. The recording goes on. {e}"))
                self._ended.wait(6 * RETRY_SECONDS)

    def _add_lines(self, lines: list[Utterance]) -> None:
        """Save new lines, and queue them for the notes."""
        if not lines:
            return
        with self._lock:
            if self._ended.is_set():
                return
            self._waiting_since = time.monotonic()
            self._waiting |= dict.fromkeys(lines, self._waiting_since)
            self._lines = sorted([*self._lines, *lines])
            self._store.save_lines(self._page.id, self._lines)
        for line in lines:
            self._report(NewLine(line))

    def _make_notes(self) -> None:
        """Turn lines into notes until the call ends. After a delay, all waiting lines go
        into one request."""
        earlier: list[Utterance] = []
        tidied = 0  # how many notes there were then
        while not self._ended.wait(POLL_SECONDS):
            if not self._settings.uses_notes:
                with self._lock:
                    self._waiting.clear()
                continue
            with self._lock:
                new = sorted(self._waiting)[:PART_LINES]
                waited = time.monotonic() - self._waiting_since
            quiet = waited >= NOTES_AFTER_QUIET
            late = waited >= NOTES_AFTER_SECONDS
            if not new or (len(new) < NOTES_AFTER_LINES and not quiet and not late):
                continue
            sent = self._page.notes
            try:
                notes = update(
                    self._settings,
                    sent,
                    earlier,
                    new,
                    timeout=LIVE_REPLY_SECONDS,
                ).notes
                self._save_notes(sent, notes, new)
                earlier = [*earlier, *new][-EARLIER_LINES:]
                self._notes_ok = True
                # Tidying drops explanations, which are what a lesson is about.
                can_tidy = self._settings.mode is Mode.WORK
                if can_tidy and len(self._page.notes) - tidied >= TIDY_AFTER_NOTES:
                    self._tidy()
                    tidied = len(self._page.notes)
            except Exception:
                self._notes_ok = False
                self._report(Trouble("Notes are delayed. The recording and lines go on."))
                self._ended.wait(RETRY_SECONDS)

    def _tidy(self) -> None:
        """Shorten a list that has grown. If that fails, the notes are only longer."""
        sent = self._page.notes
        with suppress(CallNotesError, requests.RequestException):
            self._save_notes(sent, tidy_notes(self._settings, sent, LIVE_REPLY_SECONDS), [])

    def _save_notes(self, sent: Notes, notes: Notes, used: list[Utterance]) -> None:
        """Save the notes first, then show them."""
        with self._lock:
            if self._ended.is_set():
                return
            # What the user did while the model was thinking wins, and ids do not collide.
            before = self._page.notes
            notes = take_model_notes(before, sent, notes)
            if notes != before:
                self._save_page(replace(self._page, notes=notes))
            for line in used:
                self._waiting.pop(line, None)
            self._waiting_since = time.monotonic()
        if notes != before:
            self._report(NewNotes(before, self._page))
