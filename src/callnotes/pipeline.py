"""The steps after a recording: transcript, notes, files. Nothing here prints, so the
command line and a window can both use it."""

import time
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, replace
from enum import Enum, auto
from typing import assert_never

import requests

from callnotes import report, services, storage
from callnotes.codec import OLD_SUMMARY
from callnotes.config import Settings
from callnotes.edit import next_note_id
from callnotes.models import (
    CallNotesError,
    Lines,
    Note,
    Notes,
    Page,
    PageId,
    Quote,
    Speaker,
    requote,
)
from callnotes.page import build_page
from callnotes.review import check_notes
from callnotes.storage import Call, call_info
from callnotes.store import Store
from callnotes.transcription import transcribe_call
from callnotes.update import Update, update_all


class Stage(Enum):
    """A step that has just begun."""

    STARTING_SERVICES = auto()
    DOWNLOADING_SPEECH_MODEL = auto()
    SERVICES_READY = auto()
    TRANSCRIBING = auto()
    SUMMARIZING = auto()


@dataclass(frozen=True)
class Transcribed:
    """How far one side's transcript has come, in seconds of audio."""

    speaker: Speaker
    done: float
    total: float


@dataclass(frozen=True)
class SummarizingPart:
    """Which part of a long transcript is being summarized."""

    number: int
    total: int


Event = Stage | Transcribed | SummarizingPart
OnEvent = Callable[[Event], None]


def prepare_services(settings: Settings, on_event: OnEvent) -> None:
    """Start Whisper, and check the summary provider."""
    prepare_speech(settings, on_event)
    services.check_summary_provider(settings)
    on_event(Stage.SERVICES_READY)


def stage_text(event: Event) -> str:
    """Say what the full pass is doing, in a few words for the window."""
    match event:
        case Stage.STARTING_SERVICES:
            return "Starting speech to text"
        case Stage.DOWNLOADING_SPEECH_MODEL:
            return "Downloading the speech model, once, about 1.6 GB"
        case Stage.SERVICES_READY | Stage.TRANSCRIBING | Transcribed():
            return "Improving from the full recording"
        case Stage.SUMMARIZING | SummarizingPart():
            return "Writing the notes"
        case _:
            assert_never(event)


def prepare_speech(settings: Settings, on_event: OnEvent) -> None:
    """Start Whisper, and download its model if missing."""
    storage.create_data_folders(settings)
    on_event(Stage.STARTING_SERVICES)
    services.start_speech_server(settings)
    if not services.has_speech_model(settings):
        on_event(Stage.DOWNLOADING_SPEECH_MODEL)
        services.download_speech_model(settings)


def write_notes(
    settings: Settings,
    call: Call,
    on_event: OnEvent,
    app: str = "",
    should_wait: Callable[[], bool] | None = None,
) -> Page | None:
    """Turn a finished recording into a saved page. None means that nobody spoke.

    Notes that the user touched stay as they are. The audio is deleted at the very end, and
    only if the settings ask for it. A running call can pause this between pieces.
    """
    store = Store(settings)
    before = _page_before(store, call, app)

    def pause() -> None:
        """Let a live call use Whisper first."""
        while should_wait and should_wait():
            time.sleep(0.5)

    def progress(side: Speaker, done: float, total: float) -> None:
        """Show how far one side is, and wait if a call started."""
        pause()
        on_event(Transcribed(side, done, total))

    pause()
    prepare_services(settings, on_event)
    on_event(Stage.TRANSCRIBING)
    lines = transcribe_call(settings, call, progress)
    if not lines:
        if store.has_page(before.id):  # there is nothing left to do for it
            store.change(before.id, _finished, keep_history=False)
        return None
    call.transcript.write_text(report.format_transcript(lines), encoding="utf-8")
    store.save_lines(before.id, lines)

    on_event(Stage.SUMMARIZING)
    if settings.uses_notes:
        result = update_all(
            settings,
            tuple(note for note in before.notes if note.is_mine),
            lines,
            lambda number, total: on_event(SummarizingPart(number, total)),
        )
        # Without this second look the notes are as good as they were before there was one.
        with suppress(CallNotesError, requests.RequestException):
            result = replace(result, notes=check_notes(settings, result.notes, lines))
    else:
        result = Update(before.title, tuple(note for note in before.notes if note.is_mine))

    # The page can be used meanwhile, so what was done to it since then is kept as well.
    def finish(now: Page) -> Page:
        """Put the new notes on the page as it is now."""
        return replace(
            _finished(replace(now, call=before.call)),
            # Of a call without notes, the model can only say that there was nothing.
            title=(now.title if now.title_is_mine else result.title if result.notes else ""),
            notes=_merge(now.notes, result.notes, lines),
            blocks=tuple(block for block in now.blocks if block.id != OLD_SUMMARY),
        )

    if store.has_page(before.id):
        # The empty page from the start of a call is nothing to go back to.
        was_used = bool(before.notes or before.blocks)
        page = store.change(before.id, finish, keep_history=was_used)
    else:
        _keep_old_text(call)
        page = store.save(finish(before))
    write_files(call, page, lines)
    if not settings.keep_audio:
        storage.delete_audio(call)
    return page


def _finished(page: Page) -> Page:
    """Note that a call had its full pass, so it is not done again after a restart."""
    return replace(page, call=replace(page.call, is_final=True) if page.call else None)


def _page_before(store: Store, call: Call, app: str) -> Page:
    """Return the page that a call already has, or an empty one. The length is measured
    again, because a page from during the call has an earlier one."""
    name = PageId(call.name)
    if not store.has_page(name):
        return Page(name, call=call_info(call, app))
    page = store.load(name)
    return replace(page, call=call_info(call, page.call.app if page.call else app))


def _merge(now: Notes, made: Notes, lines: Lines) -> Notes:
    """Join the notes that the user touched with the newly made ones, which must not repeat
    them. A live note keeps its id when the full pass found the same thing again."""
    mine = [note for note in now if note.is_mine]
    live = [note for note in now if not note.is_mine]
    said = {(note.content.kind, quote) for note in mine for quote in _new_quotes(note, lines)}
    texts = {note.content.text.casefold() for note in mine}
    merged = [replace(note, quotes=_new_quotes(note, lines)) for note in mine]
    used = [note.id for note in mine]
    unused = list(live)
    for note in made:
        quotes = _new_quotes(note, lines) or note.quotes
        is_repeated = note.content.text.casefold() in texts or any(
            kind == note.content.kind and _overlap(quote, other)
            for kind, quote in said
            for other in quotes
        )
        if note.is_mine or is_repeated:
            continue
        match = next(
            (old for old in unused if _same_live(old, replace(note, quotes=quotes))),
            None,
        )
        if match:
            unused.remove(match)
            merged.append(replace(note, id=match.id, quotes=quotes))
            used.append(match.id)
        else:
            new_id = next_note_id(used)
            used.append(new_id)
            merged.append(replace(note, id=new_id, quotes=quotes))
    return tuple(merged)


def _same_live(old: Note, new: Note) -> bool:
    """Whether the full pass found the same note that was shown live."""
    if old.content.kind != new.content.kind:
        return False
    old_text = old.content.text.casefold().rstrip(".?!")
    new_text = new.content.text.casefold().rstrip(".?!")
    if old_text and old_text == new_text:
        return True
    return any(_overlap(one, other) for one in old.quotes for other in new.quotes)


def _new_quotes(note: Note, lines: Lines) -> tuple[Quote, ...]:
    """Look up a note's quotes in a new transcript, leaving out those that are gone."""
    return tuple(found for quote in note.quotes if (found := requote(quote, lines)))


def _overlap(one: Quote, other: Quote) -> bool:
    """Whether two quotes mark the same words."""
    is_same_line = (one.at, one.speaker) == (other.at, other.speaker)
    return is_same_line and (one.text in other.text or other.text in one.text)


def _keep_old_text(call: Call) -> None:
    """Notes from before there were pages exist only as text, so those go to history."""
    if call.notes.exists():
        call.history.mkdir(exist_ok=True)
        call.notes.replace(call.history / call.notes.name)


def write_files(call: Call, page: Page, lines: Lines) -> None:
    """Write the page as Markdown and as a web page."""
    call.notes.write_text(report.format_report(page, lines), encoding="utf-8")
    call.web_page.write_text(build_page(page, lines), encoding="utf-8")
