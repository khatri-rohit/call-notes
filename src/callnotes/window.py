"""The window. The web page in ui/ calls the methods of Api, and gets events back.

Everything about recording runs on one thread, because Windows ties audio devices to it.
"""

import json
import logging
import queue
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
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
    log,
    pipeline,
    report,
    session,
    sources,
)
from callnotes.choices import Remembered
from callnotes.config import (
    PROFILE_KEYS,
    Settings,
    load_settings,
    locked_names,
    needs_setup,
    save_profile,
)
from callnotes.improver import Improver
from callnotes.models import BlockId, CallNotesError, NoteId, Page, PageId
from callnotes.pipeline import Stage, SummarizingPart, Transcribed
from callnotes.session import Idle, InCall, Picked, Speech, add_spoken, describe
from callnotes.storage import NAME_FORMAT, call_info
from callnotes.store import Kind, PageInfo, Store
from callnotes.view import Data, list_view, page_view, start_view

UI = Path(__file__).with_name("ui")
MAX_EVENTS = 200  # a window that stops reading loses old events, not memory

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
        except OSError:
            return {"error": "Windows could not read or write a file. Try again."}
        except comtypes.COMError:
            return {"error": "Windows reported a problem with the sound device."}
        except Exception as e:  # a fault in the program, which must leave a trace
            log.unexpected(logging.getLogger("callnotes"), method.__name__, e)
            return {"error": "That did not work. The log file has the details."}

    return call


def _text(value: object) -> str:
    """Take text from the window, or fail with a sentence the window can show."""
    if not isinstance(value, str):
        raise CallNotesError("The window asked for something in the wrong form.")
    return value


def _flag(value: object) -> bool:
    """Take a yes or no from the window."""
    if not isinstance(value, bool):
        raise CallNotesError("The window asked for something in the wrong form.")
    return value


def _number(value: object) -> float:
    """Take a position from the window."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise CallNotesError("The window asked for something in the wrong form.")
    number = float(value)
    if number != number or number in (float("inf"), float("-inf")):
        raise CallNotesError("The window asked for something in the wrong form.")
    return number


def _page_id(value: object) -> PageId:
    """Take the name of a page from the window."""
    return PageId(_text(value))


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
        self._improver = Improver(settings, emit, self._try_describe, self.is_in_call)
        self._ask_run = 0

    # --- the start page

    @_safe
    def start_page(self) -> Data:
        """Describe the sentence, and what can be chosen."""
        return self._on_audio(self._describe_start)

    @_safe
    def choose(self, part: object, name: object) -> Data:
        """Remember another app, speaker or microphone, and use it at once in a call. A blank
        device means the same as Windows, and a blank app means every sound."""
        self._on_audio(lambda: self._choose(_text(part), _text(name)))
        return self._on_audio(self._describe_start)

    @_safe
    def pages(self, search: object = "") -> Data:
        """List earlier pages, newest first."""
        found = self._store.list(_text(search))
        return {"pages": list_view(found, datetime.now().date())}

    @_safe
    def search(self, text: object = "") -> Data:
        """Find sentences and notes that match, newest page first."""
        from callnotes.view import hits_view

        query = _text(text)
        return {
            "hits": hits_view(self._store.hits(query), datetime.now().date()),
            "pages": list_view(self._store.list(query), datetime.now().date()),
        }

    @_safe
    def open_tasks(self, older: object = False) -> Data:
        """Tasks that are not done, from every page."""
        from callnotes.view import tasks_view

        return tasks_view(self._store.open_tasks(), datetime.now().date(), older=_flag(older))

    # --- a call

    @_safe
    def start_call(self, app: object = None) -> Data:
        """Record a call with what is chosen, or with this app. If a call is recorded
        already, that one goes on. Either way the window is told to show it."""
        name = None if app is None else _text(app)
        self._on_audio(lambda: self._start_call(name))
        self._announce()
        return {}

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
        if not self._finish_call():
            return {"error": "No call is running."}
        return {}

    # --- a page

    @_safe
    def open(self, page: object) -> Data:
        """Describe one page."""
        return self._describe(PageId(_text(page)))

    @_safe
    def new_page(self) -> Data:
        """Make a page without a call."""
        name = PageId(datetime.now().strftime(NAME_FORMAT) + "-page")
        self._store.save(Page(name))
        return self._describe(name)

    @_safe
    def rename(self, page: object, title: object) -> Data:
        """Change the title."""
        return self._change(_page_id(page), lambda p: edit.rename(p, _text(title)))

    @_safe
    def rename_other(self, page: object, name: object) -> Data:
        """Change the name of the other person."""
        return self._change(_page_id(page), lambda p: edit.rename_other(p, _text(name)))

    @_safe
    def tick(self, page: object, note: object, done: object) -> Data:
        """Mark a task as done, or not."""
        return self._change(
            _page_id(page), lambda p: edit.tick(p, NoteId(_text(note)), _flag(done))
        )

    @_safe
    def rewrite(self, page: object, note: object, text: object) -> Data:
        """Correct a note. A blank text removes it."""
        return self._change(
            _page_id(page), lambda p: edit.rewrite(p, NoteId(_text(note)), _text(text))
        )

    @_safe
    def set_deadline(self, page: object, note: object, deadline: object) -> Data:
        """Correct a deadline."""
        return self._change(
            _page_id(page),
            lambda p: edit.set_deadline(p, NoteId(_text(note)), _text(deadline)),
        )

    @_safe
    def mark(self, page: object) -> Data:
        """Keep the last spoken line as a note of the user's."""
        name = _page_id(page)
        lines = self._store.load_lines(name)
        if not lines:
            raise CallNotesError("Nothing has been said yet.")
        return self._change(name, lambda now: edit.mark_line(now, lines[-1]))

    @_safe
    def add_note(self, page: object, text: object) -> Data:
        """Add a note that the user typed."""
        words = _text(text)
        return self._change(
            _page_id(page), lambda p: edit.add_note(p, words) if words.strip() else p
        )

    @_safe
    def write_text(self, page: object, block: object, text: object) -> Data:
        """Correct a block of text."""
        return self._change(
            _page_id(page),
            lambda p: edit.write_text(p, BlockId(_text(block)), _text(text)),
        )

    @_safe
    def remove_block(self, page: object, block: object) -> Data:
        """Remove a block."""
        return self._change(
            _page_id(page), lambda p: edit.remove_block(p, BlockId(_text(block)))
        )

    @_safe
    def rename_node(self, page: object, block: object, node: object, label: object) -> Data:
        """Rename a box."""
        return self._change(
            _page_id(page),
            lambda p: edit.rename_node(p, BlockId(_text(block)), _text(node), _text(label)),
        )

    @_safe
    def move_node(
        self, page: object, block: object, node: object, x: object, y: object
    ) -> Data:
        """Move a box."""
        return self._change(
            _page_id(page),
            lambda p: edit.move_node(
                p, BlockId(_text(block)), _text(node), _number(x), _number(y)
            ),
        )

    @_safe
    def remove_node(self, page: object, block: object, node: object) -> Data:
        """Remove a box."""
        return self._change(
            _page_id(page),
            lambda p: edit.remove_node(p, BlockId(_text(block)), _text(node)),
        )

    @_safe
    def undo(self, page: object) -> Data:
        """Go back one step."""
        name = _page_id(page)
        self._refuse_while_improving(name)
        self._store.undo(name)
        return self._written(name)

    @_safe
    def delete(self, page: object) -> Data:
        """Move a page to the recycle bin."""
        name = _page_id(page)
        self._refuse_while_improving(name)
        state = self._state
        if isinstance(state, InCall) and state.page == name:
            raise CallNotesError("End the call first.")
        self._store.delete(name)
        return {}

    @_safe
    def improve(self, page: object) -> Data:
        """Make the notes again from the full recording."""
        name = _page_id(page)
        self._improver.queue(name)
        return self._describe(name)

    @_safe
    def copy(self, page: object) -> Data:
        """Copy the notes and blocks, without the conversation."""
        info = self._store.info(_page_id(page))
        is_text = info.kind is Kind.TEXT
        text = self._store.load_text(info.id) if is_text else None
        clipboard.copy(text or report.format_notes(self._store.load(info.id)))
        return {}

    @_safe
    def copy_text(self, text: object) -> Data:
        """Copy one text, such as a message."""
        clipboard.copy(_text(text))
        return {}

    # --- the line

    @_safe
    def ask(self, page: object, request: object, target: object = None) -> Data:
        """Start a request. The answer arrives as an asked event, so Stop can run meanwhile."""
        name = _page_id(page)
        words = _text(request)
        block = BlockId(_text(target)) if target is not None else None
        self._idle()
        self._ask_run += 1
        mine = self._ask_run
        threading.Thread(
            target=self._run_ask, args=(mine, name, words, block), daemon=True
        ).start()
        return {}

    @_safe
    def stop_ask(self) -> Data:
        """Ignore the request that is running. Its answer will not appear."""
        self._ask_run += 1
        return {}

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
    def settings_page(self) -> Data:
        """Describe the settings the window can show and change."""
        settings = self._settings
        return {
            "needs_setup": needs_setup(),
            "locked": sorted(locked_names()),
            "in_call": self.is_in_call(),
            "your_name": settings.your_name,
            "summary_language": settings.summary_language,
            "vocabulary": settings.vocabulary,
            "summary_provider": settings.summary_provider,
            "summary_url": settings.summary_url,
            "summary_model": settings.summary_model,
            "has_api_key": bool(settings.summary_api_key),
            "language": settings.language,
            "speech_device": settings.speech_device,
            "keep_audio": "yes" if settings.keep_audio else "no",
            "data_dir": str(settings.data_dir),
            "is_cloud": settings.uses_cloud_summary,
            "uses_notes": settings.uses_notes,
            "speech_ready": _speech_ready(settings),
            "notes_ready": _notes_ready(settings),
        }

    @_safe
    def save_settings(self, changes: object, api_key: object = None) -> Data:
        """Save settings to the Windows profile. A running call keeps what it started with."""
        if not isinstance(changes, dict):
            raise CallNotesError("The window asked for something in the wrong form.")
        parsed = {_setting_name(name): _text(value) for name, value in changes.items()}
        key = None if api_key is None else _text(api_key)
        save_profile(parsed, api_key=key)
        if self.is_in_call():
            return {"applied": "next"} | self.settings_page()
        self._reload_settings()
        return {"applied": "now"} | self.settings_page()

    @_safe
    def test_notes(self) -> Data:
        """Check that the notes model answers, without changing anything."""
        from callnotes import services

        try:
            services.check_summary_provider(self._settings)
        except CallNotesError as e:
            return {"ok": False, "text": str(e)}
        if not self._settings.uses_notes:
            return {"ok": True, "text": "No notes model. Recording still works."}
        return {"ok": True, "text": "The notes model answered."}

    @_safe
    def heard(self, before: object = "") -> Data:
        """Stop listening, and return the words added to those before, or "" if nothing was
        heard. Whisper may still be starting, so this waits off the audio thread: Start must
        not wait behind it."""
        so_far = _text(before)

        def take() -> Speech | None:
            """Close the microphone on the thread that owns the audio devices."""
            speech, self._speech = self._speech, None
            return speech

        speech = self._on_audio(take)
        said = speech.finish() if speech else ""
        return {"text": add_spoken(so_far, said) if said else ""}

    # --- for the program itself, not for the window

    def apps_to_offer(self, using: set[str]) -> set[str]:
        """Which of the apps that use a microphone are the chosen one."""
        remembered = choices.load(self._settings)
        return choices.apps_to_offer(remembered.app, self._settings.app, using)

    def is_in_call(self) -> bool:
        """Whether a call is being recorded."""
        return isinstance(self._state, InCall)

    def resume_passes(self) -> None:
        """Finish calls that never got the full recording, such as after a restart."""
        self._improver.resume()

    def mark_now(self) -> Data:
        """Keep the last spoken line of the running call. Used by the shortcut."""
        state = self._state
        if not isinstance(state, InCall):
            return {}
        result = self.mark(state.page)
        page = result.get("page")
        if isinstance(page, dict):
            notes = page.get("notes")
            new = [notes[-1]["id"]] if isinstance(notes, list) and notes else []
            self._emit({"type": "notes", "new": new} | result)
        return result

    def _reload_settings(self) -> None:
        """Load settings again after the window saved them. A running call is unchanged."""
        self._settings = load_settings()
        self._store = Store(self._settings)
        self._improver.use(self._settings)
        if isinstance(self._state, Idle):
            self._state = Idle(self._settings)

    def close(self) -> None:
        """End a running call, whose recording is saved, and wait for a full pass."""
        self._on_audio(self._end_call)
        self._improver.close()
        self._audio.shutdown(wait=True)

    def _run_ask(self, mine: int, name: PageId, words: str, block: BlockId | None) -> None:
        """Carry out a request off the window's thread. A newer ask or Stop drops the answer."""
        try:
            state = self._idle()
            before = {b.id for b in self._store.load(name).blocks}
            changed = state.ask(name, words, block, lambda: mine == self._ask_run)
            if changed is None:
                return
            new = [b.id for b in changed.blocks if b.id not in before]
            self._emit(
                {"type": "asked", "changed": block or (new[0] if new else None)}
                | self._written(name)
            )
        except CallNotesError as e:
            if mine == self._ask_run:
                self._emit({"type": "asked", "error": str(e), "page": None})
        except Exception as e:
            log.unexpected(logging.getLogger("callnotes"), "ask", e)
            if mine == self._ask_run:
                self._emit(
                    {
                        "type": "asked",
                        "error": "That did not work. Try again.",
                        "page": None,
                    }
                )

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
        speech_ready = _speech_ready(self._settings)
        notes_ready = _notes_ready(self._settings)
        ready, is_ready_problem = _ready_line(
            self._settings, speech_ready, notes_ready, view["hint"], view["is_problem"]
        )
        return view | {
            "is_cloud": self._settings.uses_cloud_summary,
            "follows_microphone": not remembered.microphone,
            "follows_speaker": not remembered.speaker,
            "speech_ready": speech_ready,
            "notes_ready": notes_ready,
            "uses_notes": self._settings.uses_notes,
            "ready": ready,
            "is_ready_problem": is_ready_problem,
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

    def _start_call(self, app: str | None) -> None:
        """Begin to record, with live lines and notes, unless a call is recorded already."""
        if isinstance(self._state, InCall):
            return
        if app is not None:
            self._choose("app", app)
        if self._speech:
            self._speech.cancel()
            self._speech = None
        # If this fails there is still no call, so the next start can work.
        self._state = self._state.start(self._picked(), self._on_call_event)
        logging.getLogger("callnotes").info("Call started: %s", self._state.page)

    def _announce(self, problem: str = "") -> None:
        """Tell the window that a call began or ended, and why if it was not the user. The
        window then asks for call_state, so it always shows what is true."""
        self._emit({"type": "call", "problem": problem})

    def _end_call(self) -> InCall | None:
        """End the call, if there is one, and return what it was."""
        state = self._state
        if not isinstance(state, InCall):
            return None
        self._state = state.stop()
        saved = ", ".join(f"{side} {time:.1f} s" for side, time in state.saved_seconds.items())
        logging.getLogger("callnotes").info("Call ended: %s, saved %s", state.page, saved)
        return state

    def _finish_call(self, problem: str = "") -> bool:
        """End the call, improve its notes in the background, and tell the window. Returns
        whether there was a call."""
        ended = self._on_audio(self._end_call)
        if ended is None:
            return False
        with suppress(CallNotesError):  # the recording is gone; the notes still open
            self._improver.queue(ended.page, ended.picked.app)
        self._announce(problem)
        return True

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
            case live.Status(status):
                self._emit(
                    {
                        "type": "status",
                        "lines": status.lines,
                        "notes": status.notes,
                        "reason": status.reason,
                    }
                )
            case live.Trouble(message):
                self._emit({"type": "trouble", "text": message, "is_lasting": False})
            case audio.Silent():
                self._emit({"type": "trouble", "text": describe(event), "is_lasting": True})
            case audio.Failed():
                self._finish_call(describe(event))
            case audio.HeardAgain():
                self._emit({"type": "trouble", "text": "", "is_lasting": True})
            case audio.Switched():
                self._emit({"type": "switched", "text": describe(event)})
            case Stage() | Transcribed() | SummarizingPart():
                self._emit({"type": "stage", "text": pipeline.stage_text(event)})

    def _live_page(self, page: Page) -> Data:
        """Describe the page of the running call."""
        return {
            "page": page_view(self._store, PageInfo(page.id, Kind.PAGE, page), is_live=True)
        }

    def _try_describe(self, page: PageId) -> Data:
        """Describe a page that may have been deleted meanwhile."""
        try:
            return self._describe(page)
        except CallNotesError:
            return {"page": None}

    def _refuse_while_improving(self, page: PageId) -> None:
        """Protect a page whose notes are being made."""
        if self._improver.is_running(page):
            raise CallNotesError("Wait until the notes are ready.")

    def _describe(self, page: PageId) -> Data:
        """Describe a page and whether its notes are being improved."""
        view = page_view(self._store, self._store.info(page))
        return {"page": view | {"is_improving": self._improver.is_running(page)}}

    def _change(self, page: PageId, change: Callable[[Page], Page]) -> Data:
        """Change a page, also during its call, and describe it."""
        state = self._state
        if isinstance(state, InCall) and state.page == page:
            return self._live_page(state.change(change))
        self._store.change(page, change)
        return self._written(page)

    def _written(self, page: PageId) -> Data:
        """Write the text files of a changed call, and describe the page."""
        saved = self._store.load(page)
        if saved.call and not self._improver.is_running(page):
            lines = self._store.load_lines(page)
            pipeline.write_files(self._store.folder(page), saved, lines)
        return self._describe(page)


def _speech_ready(settings: Settings) -> bool:
    """Whether the speech service answers. A short wait, so the start page stays quick."""
    try:
        requests.get(f"{settings.speech_url}/v1/models", timeout=0.3)
        return True
    except requests.RequestException:
        return False


def _notes_ready(settings: Settings) -> bool:
    """Whether the notes model answers. Without a model, notes are not expected."""
    if not settings.uses_notes:
        return True
    # Ollama can take seconds to list its models, which once looked like no answer.
    path = "/api/version" if settings.summary_provider == "ollama" else "/models"
    try:
        requests.get(settings.summary_url + path, headers=settings.summary_headers, timeout=0.3)
        return True
    except requests.RequestException:
        return False


def _ready_line(
    settings: Settings,
    speech_ready: bool,
    notes_ready: bool,
    hint: str,
    is_problem: bool,
) -> tuple[str, bool]:
    """The one sentence beside Start: the most important problem, or Ready."""
    if not speech_ready:
        return "Speech to text is not running. Start Docker Desktop.", True
    if settings.uses_notes and not notes_ready:
        return "The notes model is not answering.", True
    if is_problem:
        return hint, True
    if not settings.uses_notes:
        return "Ready. Recording works; notes can follow later.", False
    return "Ready.", False


def _setting_name(value: object) -> str:
    """Take a setting name the window may save."""
    name = _text(value)
    if name not in PROFILE_KEYS:
        raise CallNotesError(f"There is no setting called {name}.")
    return name


def _join_windows_audio() -> None:
    """Let the audio thread use the sound system of Windows for as long as it lives."""
    comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)


class Events:
    """Sends events to the web page one after another, without holding up who sends them."""

    def __init__(self, logger: logging.Logger | None = None) -> None:
        """Collect events until there is a window."""
        self._queue: queue.Queue[Data] = queue.Queue(maxsize=MAX_EVENTS)
        self._stop = threading.Event()
        self._log = logger or logging.getLogger("callnotes")

    def send(self, data: Data) -> None:
        """Queue one event. If the window stopped reading, the oldest goes."""
        if self._stop.is_set():
            return
        while True:
            try:
                self._queue.put_nowait(data)
                return
            except queue.Full:
                with suppress(queue.Empty):
                    self._queue.get_nowait()

    def deliver(self, run_script: Callable[[str], Any]) -> None:
        """Hand all events to the page from now on, on another thread."""

        def work() -> None:
            """Send until the program ends, and stop when the window is gone."""
            while not self._stop.is_set():
                try:
                    data = self._queue.get(timeout=0.2)
                except queue.Empty:
                    continue
                try:
                    run_script(f"receive({json.dumps(data)})")
                except Exception as e:
                    # The window is closing or gone; the next event is tried anyway.
                    if not self._stop.is_set():
                        log.problem(self._log, "Sending an event to the window", e)

        threading.Thread(target=work, daemon=True).start()

    def stop(self) -> None:
        """Stop sending. A window that was just destroyed gets nothing more."""
        self._stop.set()
