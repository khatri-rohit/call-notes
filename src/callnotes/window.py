"""The window. The web page in ui/ calls the methods of Api, and gets events back.

Everything about recording runs on one thread, because Windows ties audio devices to it.
"""

import json
import queue
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from functools import wraps
from pathlib import Path
from typing import Any, Concatenate, ParamSpec, TypeVar

import comtypes
import requests

from callnotes import (
    apps,
    audio,
    choices,
    clipboard,
    edit,
    live,
    pipeline,
    report,
    session,
    sources,
)
from callnotes.choices import Remembered
from callnotes.config import Settings
from callnotes.models import BlockId, CallNotesError, NoteId, Page, PageId, Speaker
from callnotes.pipeline import Stage, SummarizingPart, Transcribed
from callnotes.session import Idle, InCall, Picked, Speech, describe
from callnotes.storage import NAME_FORMAT
from callnotes.store import Kind, PageInfo, Store, call_info
from callnotes.view import Data, list_view, page_view, start_view

UI = Path(__file__).with_name("ui")

P = ParamSpec("P")
T = TypeVar("T")


def _safe(
    method: Callable[Concatenate["Api", P], Data],
) -> Callable[Concatenate["Api", P], Data]:
    """Turn a known problem into an answer that the window can show."""

    @wraps(method)
    def call(self: "Api", /, *args: P.args, **kwargs: P.kwargs) -> Data:
        """Run the method."""
        try:
            return method(self, *args, **kwargs)
        except CallNotesError as e:
            return {"error": str(e)}
        except requests.RequestException:
            return {"error": "The model or the speech service is not answering. Is it running?"}
        except (OSError, comtypes.COMError) as e:
            return {"error": f"Windows reported a problem: {e}"}

    return call


class Api:
    """What the window can ask for. Every answer is plain data, with "error" if it failed."""

    def __init__(self, settings: Settings, emit: Callable[[Data], None]) -> None:
        """Begin without a call. Events for the window go to emit, from any thread."""
        self._settings = settings
        self._store = Store(settings)
        self._emit = emit
        self._state: Idle | InCall = Idle(settings)
        self._speech: Speech | None = None
        self._audio = ThreadPoolExecutor(1, initializer=_join_windows_audio)
        self._passes = ThreadPoolExecutor(1)  # one full pass at a time
        self._improving: set[PageId] = set()

    # --- the start page

    @_safe
    def start_page(self) -> Data:
        """Describe the sentence, and what can be chosen."""
        return self._on_audio(self._describe_start)

    @_safe
    def choose(self, part: str, name: str) -> Data:
        """Remember another app, speaker or microphone, and use it at once in a call. A blank
        device means the same as Windows, and a blank app means every sound."""
        self._on_audio(lambda: self._choose(part, name))
        return self._on_audio(self._describe_start)

    @_safe
    def pages(self, search: str = "") -> Data:
        """List earlier pages, newest first."""
        found = self._store.list(search)
        return {"pages": list_view(found, datetime.now().date())}

    # --- a call

    @_safe
    def start_call(self) -> Data:
        """Record a call with what is chosen."""
        self._on_audio(self._start_call)
        return self.call_state()

    @_safe
    def call_state(self) -> Data:
        """Describe the running call, or say that there is none."""
        state = self._state
        if not isinstance(state, InCall):
            return {"call": None}
        try:
            info = self._store.info(state.page)
        except CallNotesError:
            info = PageInfo(state.page, Kind.UNFINISHED)
        if info.page is None:  # there are no notes yet
            empty = Page(state.page, call=call_info(state.call, state.picked.app))
            info = PageInfo(state.page, Kind.PAGE, empty)
        page = page_view(self._store, info, is_live=True)
        return {"call": {"seconds": state.elapsed, "app": state.picked.app or "all sound"}} | {
            "page": page
        }

    @_safe
    def end_call(self) -> Data:
        """End the call, and improve its notes from the full recording in the background."""
        ended = self._on_audio(self._end_call)
        if ended is None:
            return {"error": "No call is running."}
        self._improve(ended.page, ended.picked.app)
        return self._describe(ended.page)

    # --- a page

    @_safe
    def open(self, page: str) -> Data:
        """Describe one page."""
        return self._describe(PageId(page))

    @_safe
    def new_page(self) -> Data:
        """Make a page without a call."""
        name = PageId(datetime.now().strftime(NAME_FORMAT) + "-page")
        self._store.save(Page(name))
        return self._describe(name)

    @_safe
    def rename(self, page: str, title: str) -> Data:
        """Change the title."""
        return self._change(page, lambda p: edit.rename(p, title))

    @_safe
    def rename_other(self, page: str, name: str) -> Data:
        """Change the name of the other person."""
        return self._change(page, lambda p: edit.rename_other(p, name))

    @_safe
    def tick(self, page: str, note: str, done: bool) -> Data:
        """Mark a task as done, or not."""
        return self._change(page, lambda p: edit.tick(p, NoteId(note), done))

    @_safe
    def rewrite(self, page: str, note: str, text: str) -> Data:
        """Correct a note. A blank text removes it."""
        return self._change(page, lambda p: edit.rewrite(p, NoteId(note), text))

    @_safe
    def set_deadline(self, page: str, note: str, deadline: str) -> Data:
        """Correct a deadline."""
        return self._change(page, lambda p: edit.set_deadline(p, NoteId(note), deadline))

    @_safe
    def add_note(self, page: str, text: str) -> Data:
        """Add a note that the user typed."""
        return self._change(page, lambda p: edit.add_note(p, text) if text.strip() else p)

    @_safe
    def write_text(self, page: str, block: str, text: str) -> Data:
        """Correct a block of text."""
        return self._change(page, lambda p: edit.write_text(p, BlockId(block), text))

    @_safe
    def remove_block(self, page: str, block: str) -> Data:
        """Remove a block."""
        return self._change(page, lambda p: edit.remove_block(p, BlockId(block)))

    @_safe
    def rename_node(self, page: str, block: str, node: str, label: str) -> Data:
        """Rename a box."""
        return self._change(page, lambda p: edit.rename_node(p, BlockId(block), node, label))

    @_safe
    def move_node(self, page: str, block: str, node: str, x: float, y: float) -> Data:
        """Move a box."""
        return self._change(page, lambda p: edit.move_node(p, BlockId(block), node, x, y))

    @_safe
    def remove_node(self, page: str, block: str, node: str) -> Data:
        """Remove a box."""
        return self._change(page, lambda p: edit.remove_node(p, BlockId(block), node))

    @_safe
    def undo(self, page: str) -> Data:
        """Go back one step."""
        self._refuse_while_improving(PageId(page))
        self._store.undo(PageId(page))
        return self._written(PageId(page))

    @_safe
    def delete(self, page: str) -> Data:
        """Move a page to the recycle bin."""
        self._refuse_while_improving(PageId(page))
        state = self._state
        if isinstance(state, InCall) and state.page == page:
            raise CallNotesError("End the call first.")
        self._store.delete(PageId(page))
        return {}

    @_safe
    def improve(self, page: str) -> Data:
        """Make the notes again from the full recording."""
        self._improve(PageId(page))
        return self._describe(PageId(page))

    @_safe
    def copy(self, page: str) -> Data:
        """Copy the notes and blocks, without the conversation."""
        info = self._store.info(PageId(page))
        is_text = info.kind is Kind.TEXT
        text = self._store.load_text(info.id) if is_text else None
        clipboard.copy(text or report.format_notes(self._store.load(info.id)))
        return {}

    @_safe
    def copy_text(self, text: str) -> Data:
        """Copy one text, such as a message."""
        clipboard.copy(text)
        return {}

    # --- the line

    @_safe
    def ask(self, page: str, request: str, target: str | None = None) -> Data:
        """Carry out a request. This is impossible during a call: InCall cannot ask."""
        state = self._idle()
        before = {block.id for block in self._store.load(PageId(page)).blocks}
        block = BlockId(target) if target else None
        changed = state.ask(PageId(page), request, block)
        new = [b.id for b in changed.blocks if b.id not in before]
        return self._written(PageId(page)) | {"changed": target or (new[0] if new else None)}

    @_safe
    def listen(self) -> Data:
        """Begin to listen to a request."""
        state = self._idle()

        def begin() -> None:
            """Open the chosen microphone."""
            if self._speech:
                self._speech.cancel()
            self._speech = state.listen(self._picked().microphone)

        self._on_audio(begin)
        return {}

    @_safe
    def heard(self) -> Data:
        """Stop listening, and return the words."""

        def finish() -> str:
            """Close the microphone."""
            speech, self._speech = self._speech, None
            return speech.finish() if speech else ""

        return {"text": self._on_audio(finish)}

    # --- for the program itself, not for the window

    def is_in_call(self) -> bool:
        """Whether a call is being recorded."""
        return isinstance(self._state, InCall)

    def close(self) -> None:
        """End a running call, whose recording is saved, and wait for a full pass."""
        self._on_audio(self._end_call)
        self._passes.shutdown(wait=True)

    def _idle(self) -> Idle:
        """Return the idle state, or fail during a call."""
        state = self._state
        if isinstance(state, InCall):
            raise CallNotesError("Requests work after the call.")
        return state

    def _on_audio(self, work: Callable[[], T]) -> T:
        """Run something on the thread that owns the audio devices."""
        return self._audio.submit(work).result()

    def _describe_start(self) -> Data:
        """Ask Windows what is there, and choose."""
        remembered = choices.load(self._settings)
        running = apps.list_apps()
        speakers = sources.device_names(speakers=True)
        microphones = sources.device_names(speakers=False)
        app = choices.choose_app(
            remembered.app, self._settings.app, running, apps.apps_using_microphone()
        )
        speaker = choices.choose_device(remembered.speaker, self._settings.speaker, speakers)
        mic = choices.choose_device(
            remembered.microphone, self._settings.microphone, microphones
        )
        is_muted = bool(mic.name) and sources.is_muted(mic.name)
        view = start_view(app, speaker, mic, running, speakers, microphones, is_muted)
        return view | {
            "is_cloud": self._settings.uses_cloud_summary,
            "follows_microphone": not remembered.microphone,
            "follows_speaker": not remembered.speaker,
        }

    def _picked(self) -> Picked:
        """Return the names that are chosen now."""
        view = self._describe_start()
        return Picked(view["app"], view["speaker"], view["microphone"])

    def _choose(self, part: str, name: str) -> None:
        """Remember a choice, once a running call uses it."""
        old = choices.load(self._settings)
        data = {"app": old.app, "speaker": old.speaker, "microphone": old.microphone}
        if part not in data:
            raise CallNotesError(f"There is no choice called {part}.")
        choices.save(self._settings, Remembered(**data | {part: name}))
        if isinstance(self._state, InCall):
            try:
                self._state.switch(self._picked())
            except (CallNotesError, OSError):
                choices.save(self._settings, old)
                raise

    def _start_call(self) -> None:
        """Begin to record."""
        if self._speech:
            self._speech.cancel()
            self._speech = None
        self._state = self._idle().start(self._picked(), self._on_call_event)

    def _end_call(self) -> InCall | None:
        """End the call, if there is one, and return what it was."""
        state = self._state
        if not isinstance(state, InCall):
            return None
        self._state = state.stop()
        return state

    def _on_call_event(self, event: session.Event) -> None:
        """Tell the window what happened in the call."""
        match event:
            case live.NewLine(line):
                self._emit(
                    {
                        "type": "line",
                        "line": {
                            "start": line.start,
                            "speaker": line.speaker,
                            "text": line.text,
                        },
                    }
                )
            case live.Hearing(speaker, text):
                self._emit({"type": "hearing", "speaker": speaker, "text": text})
            case live.NewNotes(before, page):
                known = {note.id: note.content for note in before}
                new = [n.id for n in page.notes if known.get(n.id) != n.content]
                self._emit({"type": "notes", "new": new} | self._live_page(page))
            case live.Trouble(message):
                self._emit({"type": "trouble", "text": message, "is_lasting": False})
            case audio.Silent():
                self._emit({"type": "trouble", "text": describe(event), "is_lasting": True})
            case audio.HeardAgain():
                self._emit({"type": "trouble", "text": "", "is_lasting": True})
            case audio.Switched():
                self._emit({"type": "switched", "text": describe(event)})
            case Stage() | Transcribed() | SummarizingPart():
                self._emit({"type": "stage", "text": _stage_text(event)})

    def _live_page(self, page: Page) -> Data:
        """Describe the page of the running call."""
        return {
            "page": page_view(self._store, PageInfo(page.id, Kind.PAGE, page), is_live=True)
        }

    def _improve(self, page: PageId, app: str = "") -> None:
        """Queue the full pass of a call. A call without live notes has no page yet that
        knows its app."""
        folder = self._store.folder(page)
        if page in self._improving:
            return
        if not all(folder.audio(speaker).exists() for speaker in Speaker):
            raise CallNotesError("The recording of this call is gone.")
        self._improving.add(page)
        self._passes.submit(self._run_full_pass, page, app)

    def _run_full_pass(self, page: PageId, app: str) -> None:
        """Make transcript and notes from the full recording, and tell the window."""

        def show(event: pipeline.Event) -> None:
            """Say how far it is."""
            self._emit({"type": "progress", "id": page, "text": _stage_text(event)})

        problem = ""
        try:
            folder = self._store.folder(page)
            if pipeline.write_notes(self._settings, folder, show, app) is None:
                problem = "Nobody spoke in this recording."
        except Exception as e:
            problem = f"The notes could not be improved. Your recording is safe. {e}"
        finally:
            self._improving.discard(page)
        self._emit(
            {"type": "improved", "id": page, "problem": problem} | self._try_describe(page)
        )

    def _try_describe(self, page: PageId) -> Data:
        """Describe a page that may have been deleted meanwhile."""
        try:
            return self._describe(page)
        except CallNotesError:
            return {"page": None}

    def _refuse_while_improving(self, page: PageId) -> None:
        """Protect a page whose notes are being made."""
        if page in self._improving:
            raise CallNotesError("Wait until the notes are ready.")

    def _describe(self, page: PageId) -> Data:
        """Describe a page and whether its notes are being improved."""
        view = page_view(self._store, self._store.info(PageId(page)))
        return {"page": view | {"is_improving": page in self._improving}}

    def _change(self, page: str, change: Callable[[Page], Page]) -> Data:
        """Change a page, also during its call, and describe it."""
        state = self._state
        if isinstance(state, InCall) and state.page == page:
            return self._live_page(state.change(change))
        self._store.change(PageId(page), change)
        return self._written(PageId(page))

    def _written(self, page: PageId) -> Data:
        """Write the text files of a changed call, and describe the page."""
        saved = self._store.load(page)
        if saved.call and page not in self._improving:
            lines = self._store.load_lines(page)
            pipeline.write_files(self._store.folder(page), saved, lines)
        return self._describe(page)


def _join_windows_audio() -> None:
    """Let the audio thread use the sound system of Windows for as long as it lives."""
    comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)


def _stage_text(event: pipeline.Event) -> str:
    """Say what the full pass is doing."""
    match event:
        case Stage.STARTING_SERVICES:
            return "Starting speech to text"
        case Stage.DOWNLOADING_SPEECH_MODEL:
            return "Downloading the speech model, once, about 1.6 GB"
        case Stage.SERVICES_READY | Stage.TRANSCRIBING | Transcribed():
            return "Improving from the full recording"
        case Stage.SUMMARIZING | SummarizingPart():
            return "Writing the notes"


class Events:
    """Sends events to the web page one after another, without holding up who sends them."""

    def __init__(self) -> None:
        """Collect events until there is a window."""
        self._queue: queue.Queue[Data | None] = queue.Queue()

    def send(self, data: Data) -> None:
        """Queue one event."""
        self._queue.put(data)

    def deliver(self, run_script: Callable[[str], Any]) -> None:
        """Hand all events to the page from now on, on another thread."""

        def work() -> None:
            """Send until the program ends."""
            while (data := self._queue.get()) is not None:
                run_script(f"receive({json.dumps(data)})")

        threading.Thread(target=work, daemon=True).start()
