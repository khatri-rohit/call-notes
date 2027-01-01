"""The window. The React page in web/ calls the methods of Api, and gets events back.

Everything about recording runs on one thread, because Windows ties audio devices to it.
"""

import json
import logging
import queue
import textwrap
import threading
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from dataclasses import dataclass, replace
from datetime import datetime
from functools import wraps
from pathlib import Path
from typing import Any, Concatenate, Literal, ParamSpec, TypeVar

import comtypes
import requests

from callnotes import (
    apps,
    audio,
    choices,
    clipboard,
    edit,
    home,
    live,
    log,
    pipeline,
    report,
    services,
    session,
    sources,
)
from callnotes.ask import lists_in_work
from callnotes.choices import Remembered
from callnotes.config import (
    PROFILE_KEYS,
    Settings,
    load_settings,
    locked_names,
    needs_setup,
    save_profile,
)
from callnotes.contract import (
    AnyPage,
    Arranged,
    Asked,
    AskedEvent,
    AskFailedEvent,
    CallEvent,
    Data,
    Done,
    Event,
    HearingEvent,
    ImprovedEvent,
    InCallState,
    LineEvent,
    ModeAnswer,
    ModelTest,
    NoCallState,
    NotchPlace,
    NotesEvent,
    NotesPage,
    OpenTasks,
    PageAnswer,
    Pages,
    RunningCall,
    RunningWork,
    SavedSettings,
    SearchResult,
    SettingsPage,
    Spoken,
    StageEvent,
    StartPage,
    StatusEvent,
    SwitchedEvent,
    TroubleEvent,
    Work,
    WorkEvent,
    to_data,
)
from callnotes.improver import Improver
from callnotes.models import BlockId, CallNotesError, Mode, NoteId, Page, PageId, Speaker
from callnotes.pipeline import Stage, SummarizingPart, Transcribed
from callnotes.session import Idle, InCall, Picked, Speech, add_spoken, describe
from callnotes.storage import NAME_FORMAT, call_info
from callnotes.store import Kind, PageInfo, Store
from callnotes.view import app_hint, day_and_time, hits_view, list_view, page_view, tasks_view

UI = Path(__file__).with_name("ui")
MAX_EVENTS = 200  # a window that stops reading loses old events, not memory
MAX_REQUESTS = 3  # at the same time. More wait, so that the provider does not refuse them
MAX_PAGES = 12  # for one answer. Of more, too little of each would fit
CLOSEST_PAGES = 8
TITLE_LENGTH = 60

P = ParamSpec("P")
T = TypeVar("T")


def _safe(
    method: Callable[Concatenate["Api", P], object],
) -> Callable[Concatenate["Api", P], Data]:
    """Answer the window with plain data. A known problem becomes an "error" it can show."""

    @wraps(method)
    def call(self: "Api", /, *args: P.args, **kwargs: P.kwargs) -> Data:
        """Run the method."""
        try:
            answer: Data = to_data(method(self, *args, **kwargs))
            return answer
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


def _mode(value: object) -> Mode:
    """Take a mode from the window."""
    try:
        return Mode(_text(value))
    except ValueError as e:
        raise CallNotesError("There is no such mode.") from e


def _page_id(value: object) -> PageId:
    """Take the name of a page from the window."""
    return PageId(_text(value))


# The block, or else the notes, that a request made or changed.
_Changed = tuple[BlockId | None, list[NoteId]]


@dataclass(frozen=True, eq=False)  # each one is itself, also with the same words
class _Request:
    """A request that runs, with where it began: the user can go to the other mode meanwhile."""

    kind: Literal["request", "question"]
    heading: str
    text: str
    state: Idle
    store: Store
    mode: Mode
    block: BlockId | None = None  # the part that it changes, if that is known
    groups: Sequence[str] = ()


class Api:
    """What the window can ask for. Every answer is plain data, with "error" if it failed."""

    def __init__(self, settings: Settings, emit: Callable[[Data], None]) -> None:
        """Begin without a call. Events for the window go to emit, from any thread."""
        self._settings = settings
        self._store = Store(settings)
        self._send = emit
        self._state: Idle | InCall = Idle(settings)
        self._speech: Speech | None = None
        self._audio = ThreadPoolExecutor(1, initializer=_join_windows_audio)
        self._improver = Improver(settings, self._emit, self._try_describe, self.is_in_call)
        self._requests: dict[PageId, _Request] = {}  # those that run, one for each page
        self._turns = threading.Semaphore(MAX_REQUESTS)
        self._next_settings: Settings | None = None  # saved during a call, used after it
        self._saving = threading.Lock()  # each save reads the file and writes it again

    def _emit(self, event: Event) -> None:
        """Send an event to the window, and what runs now if that changed with it."""
        self._send(to_data(event))
        if isinstance(event, CallEvent | ImprovedEvent):
            self._emit_work()

    def _emit_work(self) -> None:
        """Tell the window what runs now."""
        self._send(to_data(WorkEvent(self._running_work())))

    @_safe
    def work(self) -> Work:
        """Say what runs now, in both modes."""
        return Work(self._running_work())

    @_safe
    def notch_place(self) -> NotchPlace:
        """Say where the line floats."""
        return NotchPlace(choices.load_place(self._settings))

    @_safe
    def move_notch(self, place: object) -> NotchPlace:
        """Let the line float somewhere else, also after a restart."""
        try:
            choices.save_place(self._settings, choices.Place(_text(place)))
        except ValueError as e:
            raise CallNotesError("The line cannot be there.") from e
        return NotchPlace(choices.load_place(self._settings))

    # --- the mode

    @_safe
    def current_mode(self) -> ModeAnswer:
        """Say which mode the window shows."""
        return ModeAnswer(self.mode)

    @_safe
    def switch_mode(self, mode: object) -> ModeAnswer:
        """Show the other mode from now on, also after a restart."""
        wanted = _mode(mode)
        # Starting a call uses the same thread, so a call cannot begin in between.
        self._on_audio(lambda: self._switch_mode(wanted))
        return ModeAnswer(self.mode)

    # --- the start page

    @_safe
    def start_page(self) -> StartPage:
        """Describe the sentence, and what can be chosen."""
        return self._on_audio(self._describe_start)

    @_safe
    def choose(self, part: object, name: object) -> StartPage:
        """Remember another app, speaker or microphone, and use it at once in a call. A blank
        device means the same as Windows, and a blank app means every sound."""
        self._on_audio(lambda: self._choose(_text(part), _text(name)))
        return self._on_audio(self._describe_start)

    @_safe
    def pages(self, search: object = "") -> Pages:
        """List earlier pages in the user's order. What a search finds is newest first."""
        words = _text(search)
        saved = None if words.strip() else home.load(self._settings)[home.HomeList.PAGES]
        return Pages(list_view(self._store.list(words), datetime.now().date(), saved))

    @_safe
    def search(self, text: object = "") -> SearchResult:
        """Find sentences and notes that match, newest page first."""
        query = _text(text)
        today = datetime.now().date()
        return SearchResult(
            hits_view(self._store.hits(query), today), list_view(self._store.list(query), today)
        )

    @_safe
    def open_tasks(self, older: object = False) -> OpenTasks:
        """Tasks that are not done, from every page. What you want to learn does not get old,
        so none of it is hidden."""
        shows_all = _flag(older) or self.mode is Mode.PERSONAL
        return tasks_view(
            self._store.open_tasks(),
            datetime.now().date(),
            home.load(self._settings),
            older=shows_all,
        )

    @_safe
    def move_at_home(self, name: object, key: object, before: object = None) -> Arranged:
        """Put something in a list of the home page before another one, or at the end."""
        moved, next_key = _text(key), None if before is None else _text(before)
        return self._arrange(name, lambda shown: home.move(shown, moved, next_key))

    @_safe
    def pin_at_home(self, name: object, key: object, is_pinned: object) -> Arranged:
        """Keep something at the top of a list of the home page, or no longer."""
        pinned, wanted = _text(key), _flag(is_pinned)
        return self._arrange(name, lambda shown: home.pin(shown, pinned, wanted))

    @_safe
    def undo_at_home(self) -> Done:
        """Take back the last move or pin on the home page."""
        home.undo(self._settings)
        return Done()

    @_safe
    def add_topic(self, topic: object) -> Done:
        """Put a topic on the list of what to learn. It gets a page, where its notes go."""
        title = " ".join(_text(topic).split())
        if not title:
            raise CallNotesError("Type what you want to learn.")
        page = Page(self._new_page_id(), title, title_is_mine=True)
        self._store.save(edit.add_task(page, title))
        return Done()

    # --- a call

    @_safe
    def start_call(self, app: object = None) -> Done:
        """Record a call with what is chosen, or with this app. If a call is recorded
        already, that one goes on. Either way the window is told to show it."""
        name = None if app is None else _text(app)
        self._on_audio(lambda: self._start_call(name))
        self._announce()
        return Done()

    @_safe
    def call_state(self) -> InCallState | NoCallState:
        """Describe the running call, or say that there is none."""
        state = self._state
        if not isinstance(state, InCall):
            return NoCallState()
        try:
            info = self._store.info(state.page)
        except CallNotesError:
            info = PageInfo(state.page, Kind.UNFINISHED)
        if info.page is None:  # there are no notes yet
            call_now = call_info(state.call, state.picked.app)
            empty = Page(state.page, call=call_now, mode=self.mode)
            info = PageInfo(state.page, Kind.PAGE, empty)
        call = RunningCall(state.picked.app or "all sound", state.elapsed)
        return InCallState(call, self._view(info, is_live=True))

    @_safe
    def end_call(self) -> Done:
        """End the call, and improve its notes from the full recording in the background."""
        if not self._finish_call():
            raise CallNotesError("No call is running.")
        return Done()

    # --- a page

    @_safe
    def open(self, page: object) -> PageAnswer:
        """Describe one page."""
        return self._describe(PageId(_text(page)))

    @_safe
    def new_page(self) -> PageAnswer:
        """Make a page without a call."""
        name = self._new_page_id()
        self._store.save(Page(name))
        return self._describe(name)

    @_safe
    def rename(self, page: object, title: object) -> PageAnswer:
        """Change the title."""
        return self._change(_page_id(page), lambda p: edit.rename(p, _text(title)))

    @_safe
    def rename_other(self, page: object, name: object) -> PageAnswer:
        """Change the name of the other person."""
        return self._change(_page_id(page), lambda p: edit.rename_other(p, _text(name)))

    @_safe
    def tick(self, page: object, note: object, done: object) -> PageAnswer:
        """Mark a task as done, or not."""
        return self._change(
            _page_id(page), lambda p: edit.tick(p, NoteId(_text(note)), _flag(done))
        )

    @_safe
    def rewrite(self, page: object, note: object, text: object) -> PageAnswer:
        """Correct a note. A blank text removes it."""
        return self._change(
            _page_id(page), lambda p: edit.rewrite(p, NoteId(_text(note)), _text(text))
        )

    @_safe
    def set_deadline(self, page: object, note: object, deadline: object) -> PageAnswer:
        """Correct a deadline."""
        return self._change(
            _page_id(page),
            lambda p: edit.set_deadline(p, NoteId(_text(note)), _text(deadline)),
        )

    @_safe
    def mark(self, page: object) -> PageAnswer:
        """Keep the last spoken line as a note of the user's."""
        return self._mark(_page_id(page))

    @_safe
    def add_note(self, page: object, text: object) -> PageAnswer:
        """Add a note that the user typed."""
        words = _text(text)
        return self._change(
            _page_id(page), lambda p: edit.add_note(p, words) if words.strip() else p
        )

    @_safe
    def add_task(self, page: object, text: object) -> PageAnswer:
        """Add something to do, or to learn, that the user typed."""
        words = _text(text)
        return self._change(
            _page_id(page), lambda p: edit.add_task(p, words) if words.strip() else p
        )

    @_safe
    def write_text(self, page: object, block: object, text: object) -> PageAnswer:
        """Correct a block of text."""
        return self._change(
            _page_id(page),
            lambda p: edit.write_text(p, BlockId(_text(block)), _text(text)),
        )

    @_safe
    def remove_block(self, page: object, block: object) -> PageAnswer:
        """Remove a block."""
        return self._change(
            _page_id(page), lambda p: edit.remove_block(p, BlockId(_text(block)))
        )

    @_safe
    def rename_node(
        self, page: object, block: object, node: object, label: object
    ) -> PageAnswer:
        """Rename a box."""
        return self._change(
            _page_id(page),
            lambda p: edit.rename_node(p, BlockId(_text(block)), _text(node), _text(label)),
        )

    @_safe
    def move_node(
        self, page: object, block: object, node: object, x: object, y: object
    ) -> PageAnswer:
        """Move a box."""
        return self._change(
            _page_id(page),
            lambda p: edit.move_node(
                p, BlockId(_text(block)), _text(node), _number(x), _number(y)
            ),
        )

    @_safe
    def remove_node(self, page: object, block: object, node: object) -> PageAnswer:
        """Remove a box."""
        return self._change(
            _page_id(page),
            lambda p: edit.remove_node(p, BlockId(_text(block)), _text(node)),
        )

    @_safe
    def move_note(
        self, page: object, note: object, heading: object, before: object = None
    ) -> PageAnswer:
        """Move a note under a heading, before another note or at the end."""
        name = _text(heading)
        next_note = None if before is None else NoteId(_text(before))
        return self._change(
            _page_id(page),
            lambda p: edit.move_note(
                p,
                NoteId(_text(note)),
                next_note,
                lambda content: report.fit_heading(content, name, p.mode, p.them),
            ),
        )

    @_safe
    def remove_note(self, page: object, note: object) -> PageAnswer:
        """Take a note off the page."""
        return self._change(_page_id(page), lambda p: edit.remove_note(p, NoteId(_text(note))))

    @_safe
    def move_block(self, page: object, block: object, before: object = None) -> PageAnswer:
        """Move a block before another one, or to the end."""
        next_block = None if before is None else BlockId(_text(before))
        return self._change(
            _page_id(page), lambda p: edit.move_block(p, BlockId(_text(block)), next_block)
        )

    @_safe
    def move_section(self, page: object, heading: object, before: object = None) -> PageAnswer:
        """Move a heading with its notes before another one, on every page of this mode."""
        name = _page_id(page)
        now = self._store.load(name)
        choices.move_section(
            self._settings,
            report.headings(now.mode, now.them),
            _text(heading),
            None if before is None else _text(before),
        )
        return self._describe(name)

    @_safe
    def undo(self, page: object) -> PageAnswer:
        """Go back one step."""
        return self._step(_page_id(page), self._store.undo)

    @_safe
    def redo(self, page: object) -> PageAnswer:
        """Go forward again."""
        return self._step(_page_id(page), self._store.redo)

    def _step(self, page: PageId, step: Callable[[PageId], Page]) -> PageAnswer:
        """Go to another version of a page, unless its notes are being made."""
        self._refuse_while_improving(page)
        step(page)
        return self._written(page)

    @_safe
    def delete(self, page: object) -> Done:
        """Move a page to the recycle bin."""
        name = _page_id(page)
        self._refuse_while_in_use(name)
        self._store.delete(name)
        return Done()

    @_safe
    def move_page(self, page: object, mode: object) -> Done:
        """Take a page to the other mode, where it is found from now on."""
        name, other = _page_id(page), self._other_store(_mode(mode))
        self._refuse_while_in_use(name)
        if name in self._requests:  # its answer would find no page
            raise CallNotesError("Wait for the answer, or press Stop.")
        self._describe_files_again(other, self._store.move(name, other))
        return Done()

    @_safe
    def copy_page(self, page: object, mode: object) -> Done:
        """Make an independent copy of a page in the other mode."""
        name, other = _page_id(page), self._other_store(_mode(mode))
        self._refuse_while_in_use(name)
        self._describe_files_again(other, self._store.copy(name, other))
        return Done()

    @_safe
    def improve(self, page: object) -> PageAnswer:
        """Make the notes again from the full recording."""
        name = _page_id(page)
        self._improver.queue(name)
        self._emit_work()
        return self._describe(name)

    @_safe
    def copy(self, page: object) -> Done:
        """Copy the notes and blocks, without the conversation."""
        info = self._store.info(_page_id(page))
        is_text = info.kind is Kind.TEXT
        text = self._store.load_text(info.id) if is_text else None
        clipboard.copy(text or report.format_notes(self._store.load(info.id)))
        return Done()

    @_safe
    def copy_text(self, text: object) -> Done:
        """Copy one text, such as a message."""
        clipboard.copy(_text(text))
        return Done()

    # --- the line

    @_safe
    def ask(self, page: object, request: object, target: object = None) -> Done:
        """Start a request. The answer arrives as an asked event, so Stop can run meanwhile."""
        name = _page_id(page)
        words = _text(request)
        block = BlockId(_text(target)) if target is not None else None
        request = self._request("request", self._heading(self._store, name), words)
        is_personal = block is None and request.mode is Mode.PERSONAL
        groups = lists_in_work(words) if is_personal else ()
        request = replace(request, block=block, groups=groups)

        def work(is_wanted: Callable[[], bool]) -> _Changed:
            """Change the page, and say which block or notes are new or changed."""
            old = request.store.load(name)
            before = {b.id for b in old.blocks}
            changed = request.state.ask(name, words, block, is_wanted)
            if changed is None:
                return None, []
            new = [b.id for b in changed.blocks if b.id not in before]
            if block or new:
                return block or new[0], []
            known = {note.id: note.content for note in old.notes}
            return None, [n.id for n in changed.notes if known.get(n.id) != n.content]

        self._begin(name, request, work)
        return Done()

    @_safe
    def ask_all(self, question: object, pages: object = None) -> Asked:
        """Start a question about these pages, or about those that fit it best. The answer
        is a new page, so none of them is changed."""
        words = " ".join(_text(question).split())
        if not words:
            raise CallNotesError("Say or type what you want to know.")
        if pages is not None and not isinstance(pages, list):
            raise CallNotesError("The window asked for something in the wrong form.")
        store = self._store
        if pages:
            if len(pages) > MAX_PAGES:
                raise CallNotesError(f"Choose at most {MAX_PAGES} notes for one answer.")
            about: Sequence[Page] = [store.load(_page_id(page)) for page in pages]
        else:
            about = store.closest(words, CLOSEST_PAGES)
        if not about:
            raise CallNotesError("There are no notes to look in yet.")
        name = self._new_page_id()
        request = self._request("question", _shorten(words), words)

        def work(is_wanted: Callable[[], bool]) -> _Changed:
            """Save the answer as a page."""
            blocks = request.state.answer(about, words)
            if is_wanted():
                request.store.save(
                    Page(name, request.heading, title_is_mine=True, blocks=blocks)
                )
            return None, []

        self._begin(name, request, work)
        return Asked(name)

    @_safe
    def stop_ask(self, page: object = None) -> Done:
        """Ignore the request of a page, or every one. Its answer will not appear."""
        if page is None:
            self._requests.clear()
        else:
            self._requests.pop(_page_id(page), None)
        self._emit_work()
        return Done()

    @_safe
    def listen(self) -> Done:
        """Begin to listen to a request."""
        state = self._idle()

        def begin() -> None:
            """Open the chosen microphone."""
            if self._speech:
                self._speech.cancel()
            self._speech = state.listen(self._picked().microphone)

        self._on_audio(begin)
        return Done()

    @_safe
    def settings_page(self) -> SettingsPage:
        """Describe the settings the window can show and change."""
        return self._settings_page()

    def _settings_page(self) -> SettingsPage:
        """Describe the settings, those of the next call if some were saved during this one."""
        settings = self._next_settings or self._settings
        return SettingsPage(
            needs_setup=needs_setup(),
            locked=sorted(locked_names()),
            in_call=self.is_in_call(),
            your_name=settings.your_name,
            summary_language=settings.summary_language,
            vocabulary=settings.vocabulary,
            summary_provider=settings.summary_provider,
            summary_url=settings.summary_url,
            summary_model=settings.summary_model,
            has_api_key=bool(settings.summary_api_key),
            is_cloud=settings.uses_cloud_summary,
            language=settings.language,
            speech_device=settings.speech_device,
            keep_audio="yes" if settings.keep_audio else "no",
            data_dir=str(settings.data_dir),
            speech_ready=_speech_ready(settings),
        )

    @_safe
    def save_settings(self, changes: object, api_key: object = None) -> SavedSettings:
        """Save settings, which then win over .env. A running call keeps what it started
        with, and the next one uses these."""
        if not isinstance(changes, dict):
            raise CallNotesError("The window asked for something in the wrong form.")
        parsed = {_setting_name(name): _text(value) for name, value in changes.items()}
        key = None if api_key is None else _text(api_key)
        with self._saving:
            save_profile(parsed, api_key=key)
            self._next_settings = replace(load_settings(), mode=self.mode)
        if self.is_in_call():
            return SavedSettings("next", self._settings_page())
        self._use_next_settings()
        return SavedSettings("now", self._settings_page())

    @_safe
    def test_notes(self) -> ModelTest:
        """Check that the notes model answers, without changing anything."""
        try:
            services.check_summary_provider(self._settings)
        except CallNotesError as e:
            return ModelTest(str(e))
        if not self._settings.uses_notes:
            return ModelTest("No notes model. Recording still works.")
        return ModelTest("The notes model answered.")

    @_safe
    def heard(self, before: object = "") -> Spoken:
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
        return Spoken(add_spoken(so_far, said) if said else "")

    # --- for the program itself, not for the window

    @property
    def mode(self) -> Mode:
        """Which pages the window shows now."""
        return self._settings.mode

    def _switch_mode(self, mode: Mode) -> None:
        """Remember the mode and use it. A recording belongs to the mode it began in."""
        if isinstance(self._state, InCall):
            raise CallNotesError("End the recording first.")
        if self._speech:
            self._speech.cancel()
            self._speech = None
        choices.save_mode(self._settings, mode)
        self._next_settings = replace(self._settings, mode=mode)
        self._use_next_settings()

    def _new_page_id(self) -> PageId:
        """Name a page without a call after the current time. Two can be made in one second."""
        base = datetime.now().strftime(NAME_FORMAT) + "-page"
        name, number = PageId(base), 2
        while self._store.has_page(name):
            name, number = PageId(f"{base}-{number}"), number + 1
        return name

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
        self._emit_work()

    def mark_now(self) -> None:
        """Keep the last spoken line of the running call. Used by the shortcut."""
        state = self._state
        if not isinstance(state, InCall):
            return
        with suppress(CallNotesError):  # nothing was said yet
            page = self._mark(state.page).page
            new = [page.notes[-1].id] if isinstance(page, NotesPage) else []
            self._emit(NotesEvent(new, page))

    def _mark(self, page: PageId) -> PageAnswer:
        """Make a note of the last spoken line."""
        lines = self._store.load_lines(page)
        if not lines:
            raise CallNotesError("Nothing has been said yet.")
        return self._change(page, lambda now: edit.mark_line(now, lines[-1]))

    def _use_next_settings(self) -> None:
        """Use what the window saved, if anything. During a call that waits for its end."""
        if self._next_settings is None:
            return
        self._settings, self._next_settings = self._next_settings, None
        self._store = Store(self._settings)
        self._improver.use(self._settings)
        if isinstance(self._state, Idle):
            self._state = Idle(self._settings)

    def close(self) -> None:
        """End a running call, whose recording is saved, and wait for a full pass."""
        self._on_audio(self._end_call)
        self._improver.close()
        self._audio.shutdown(wait=True)

    def _request(
        self, kind: Literal["request", "question"], heading: str, text: str
    ) -> _Request:
        """Describe a request that begins now, or fail during a call."""
        return _Request(kind, heading, text, self._idle(), self._store, self.mode)

    def _begin(
        self,
        name: PageId,
        request: _Request,
        work: Callable[[Callable[[], bool]], _Changed],
    ) -> None:
        """Carry out a request off the window's thread. A newer one for the same page takes
        the place of one that still runs."""
        self._requests[name] = request
        self._emit_work()
        threading.Thread(
            target=self._carry_out, args=(name, request, work), daemon=True
        ).start()

    def _carry_out(
        self,
        name: PageId,
        request: _Request,
        work: Callable[[Callable[[], bool]], _Changed],
    ) -> None:
        """Do the work when it is its turn, and tell the window. After Stop, or a newer
        request for the same page, the answer is dropped."""

        def is_wanted() -> bool:
            """Whether nobody stopped it."""
            return self._requests.get(name) is request

        def fail(problem: str) -> None:
            """Say what went wrong, if somebody still waits for it."""
            if is_wanted():
                self._requests.pop(name, None)  # Stop can come in between
                is_question = request.kind == "question"
                self._emit(AskFailedEvent(name, is_question, request.heading, problem))
                self._emit_work()

        try:
            with self._turns:
                if not is_wanted():
                    return
                changed, notes = work(is_wanted)
            if not is_wanted():
                return
            self._write_files(request.store, name)
            self._requests.pop(name, None)
            if request.mode is self.mode:  # else it is there when the user comes back
                page = self._describe(name).page
                self._emit(AskedEvent(name, request.kind == "question", changed, notes, page))
            self._emit_work()
        except CallNotesError as e:
            fail(str(e))
        except requests.RequestException:
            fail("The model is not answering. Is it running?")
        except Exception as e:
            log.unexpected(logging.getLogger("callnotes"), "ask", e)
            fail("That did not work. Try again.")

    def _heading(self, store: Store, page: PageId) -> str:
        """Name a page, also one that cannot be read."""
        with suppress(CallNotesError):
            info = store.info(page)
            if info.page:
                return report.heading(info.page)
        return day_and_time(page)

    def _running_work(self) -> list[RunningWork]:
        """Describe the call, the requests and the full passes that run now."""
        found = []
        state = self._state
        if isinstance(state, InCall):
            app = state.picked.app or "All sound"
            found.append(RunningWork(state.page, "call", app, "Recording", self.mode))
        for name, request in [*self._requests.items()]:
            found.append(
                RunningWork(
                    name,
                    request.kind,
                    request.heading,
                    request.text,
                    request.mode,
                    request.block,
                    request.groups,
                )
            )
        for name, mode in self._improver.running().items():
            heading = self._heading(Store(replace(self._settings, mode=mode)), name)
            found.append(RunningWork(name, "improving", heading, "Making the notes", mode))
        return found

    def _idle(self) -> Idle:
        """Return the idle state, or fail during a call."""
        state = self._state
        if isinstance(state, InCall):
            raise CallNotesError("Requests work after the call.")
        return state

    def _on_audio(self, work: Callable[[], T]) -> T:
        """Run something on the thread that owns the audio devices."""
        return self._audio.submit(work).result()

    def _describe_start(self) -> StartPage:
        """Ask Windows what is there, and choose."""
        remembered = choices.load(self._settings)
        running = apps.list_apps()
        speakers = sources.device_names(speakers=True)
        microphones = sources.device_names(speakers=False)
        if self.mode is Mode.WORK:
            app = choices.choose_app(
                remembered.app, self._settings.app, running, apps.apps_using_microphone()
            )
        else:  # a lesson can be anywhere, and an open call app is the least likely place
            app = choices.choose_app(remembered.app, "", (), set())
        speaker = choices.choose_device(remembered.speaker, self._settings.speaker, speakers)
        mic = choices.choose_device(
            remembered.microphone, self._settings.microphone, microphones
        )
        is_muted = bool(mic.name) and sources.is_muted(mic.name)
        ready, is_problem = _ready_line(
            self._settings, app_hint(app, running, is_muted=is_muted)
        )
        names = [name for name in (app.name, *(a.name for a in running)) if name]
        return StartPage(
            app=app.name,
            apps=list(dict.fromkeys(names)),
            speaker=speaker.name,
            speakers=speakers.names,
            default_speaker=speakers.default,
            follows_speaker=not remembered.speaker,
            microphone=mic.name,
            microphones=microphones.names,
            default_microphone=microphones.default,
            follows_microphone=not remembered.microphone,
            ready=ready,
            is_problem=is_problem,
            is_cloud=self._settings.uses_cloud_summary,
        )

    def _picked(self) -> Picked:
        """Return the names that are chosen now."""
        start = self._describe_start()
        return Picked(start.app, start.speaker, start.microphone)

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
        self._emit(CallEvent(problem))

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
        self._use_next_settings()
        self._announce(problem)
        return True

    def _on_call_event(self, event: session.Event) -> None:
        """Tell the window what happened in the call."""
        match event:
            case live.NewLine(line):
                self._emit(LineEvent(line))
            case live.Hearing(speaker, text):
                self._emit(HearingEvent(speaker, text))
            case live.NewNotes(before, page):
                known = {note.id: note.content for note in before}
                new = [n.id for n in page.notes if known.get(n.id) != n.content]
                self._emit(NotesEvent(new, self._live_page(page).page))
            case live.Status(status):
                self._emit(StatusEvent(status.lines, status.notes, status.reason))
            case live.Trouble(message):
                self._emit(TroubleEvent(message, is_lasting=False))
            case audio.Silent():
                self._emit(TroubleEvent(describe(event), is_lasting=True))
            case audio.Failed():
                self._finish_call(describe(event))
            case audio.HeardAgain():
                self._emit(TroubleEvent("", is_lasting=True))
            case audio.Switched():
                self._emit(SwitchedEvent(describe(event)))
            case Stage() | Transcribed() | SummarizingPart():
                self._emit(StageEvent(pipeline.stage_text(event)))

    def _live_page(self, page: Page) -> PageAnswer:
        """Describe the page of the running call."""
        info = PageInfo(page.id, Kind.PAGE, page)
        return PageAnswer(self._view(info, is_live=True))

    def _view(
        self, info: PageInfo, *, is_live: bool = False, is_improving: bool = False
    ) -> AnyPage:
        """Describe a page with its headings in the user's order."""

        def order(names: Sequence[str]) -> Sequence[str]:
            """Sort the headings of this mode."""
            return choices.order_sections(self._settings, names)

        return page_view(
            self._store, info, is_live=is_live, is_improving=is_improving, order=order
        )

    def _try_describe(self, page: PageId) -> AnyPage | None:
        """Describe a page that may have been deleted meanwhile."""
        try:
            return self._describe(page).page
        except CallNotesError:
            return None

    def _refuse_while_improving(self, page: PageId) -> None:
        """Protect a page whose notes are being made."""
        if self._improver.is_running(page):
            raise CallNotesError("Wait until the notes are ready.")

    def _refuse_while_in_use(self, page: PageId) -> None:
        """Protect a page whose files are being written, by a pass or by its own call."""
        self._refuse_while_improving(page)
        state = self._state
        if isinstance(state, InCall) and state.page == page:
            raise CallNotesError("End the call first.")

    def _other_store(self, mode: Mode) -> Store:
        """Return the pages of the other mode."""
        if mode is self.mode:
            raise CallNotesError("This page is there already.")
        return Store(replace(self._settings, mode=mode))

    def _describe_files_again(self, store: Store, page: PageId) -> None:
        """Write the text files with the headings of their new mode. The page is there
        already, so a problem with them is no reason to say that this failed."""
        with suppress(CallNotesError, OSError):
            if store.info(page).kind is Kind.PAGE:
                self._write_files(store, page)

    def _describe(self, page: PageId) -> PageAnswer:
        """Describe a page and whether its notes are being improved."""
        info, is_improving = self._store.info(page), self._improver.is_running(page)
        return PageAnswer(self._view(info, is_improving=is_improving))

    def _arrange(
        self, name: object, edit: Callable[[home.Arrangement], home.Arrangement]
    ) -> Arranged:
        """Change the order of a list. Older tasks count as well, also while they are hidden."""
        try:
            wanted = home.HomeList(_text(name))
        except ValueError as e:
            raise CallNotesError("There is no such list.") from e
        keys: list[str]
        if wanted is home.HomeList.PAGES:
            keys = [info.id for info in self._store.list()]
        else:
            owner = Speaker.ME if wanted is home.HomeList.MINE else Speaker.THEM
            tasks = self._store.open_tasks()
            keys = [home.task_key(task) for task in tasks if task.owner is owner]
        home.change(self._settings, wanted, keys, edit)
        return Arranged(wanted)

    def _change(self, page: PageId, change: Callable[[Page], Page]) -> PageAnswer:
        """Change a page, also during its call, and describe it."""
        state = self._state
        if isinstance(state, InCall) and state.page == page:
            return self._live_page(state.change(change))
        self._store.change(page, change)
        return self._written(page)

    def _written(self, page: PageId) -> PageAnswer:
        """Write the text files of a changed call, and describe the page."""
        self._write_files(self._store, page)
        return self._describe(page)

    def _write_files(self, store: Store, page: PageId) -> None:
        """Write the text files of a changed call, unless its full pass will do that."""
        saved = store.load(page)
        if saved.call and not self._improver.is_running(page):
            pipeline.write_files(store.folder(page), saved, store.load_lines(page))


def _shorten(words: str) -> str:
    """Make a title of a question."""
    return textwrap.shorten(words, TITLE_LENGTH, placeholder=" …")


def _speech_ready(settings: Settings) -> bool:
    """Whether the speech service answers. A short wait, so the start page stays quick."""
    try:
        requests.get(f"{settings.speech_url}/health", timeout=0.5)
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


def _ready_line(settings: Settings, hint: tuple[str, bool]) -> tuple[str, bool]:
    """The one sentence beside Start, and whether it is a problem: the most important one, or
    that everything is ready."""
    if not _speech_ready(settings):
        return "Speech to text is not running. Start Docker Desktop.", True
    if not _notes_ready(settings):
        return "The notes model is not answering.", True
    _, is_problem = hint
    if is_problem:
        return hint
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
