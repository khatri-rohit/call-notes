"""The steps after a recording: transcript, notes, files. Nothing here prints, so the
command line and a window can both use it."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from enum import Enum, auto

from callnotes import report, services, storage
from callnotes.config import Settings
from callnotes.models import Lines, Page, PageId, Speaker
from callnotes.page import build_page
from callnotes.storage import Call
from callnotes.store import OLD_SUMMARY, Store, call_info
from callnotes.transcription import transcribe_call
from callnotes.update import update_all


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
    """Start Whisper, download its model if missing, and check the summary provider."""
    storage.create_data_folders(settings)
    on_event(Stage.STARTING_SERVICES)
    services.start_speech_server(settings)
    if not services.has_speech_model(settings):
        on_event(Stage.DOWNLOADING_SPEECH_MODEL)
        services.download_speech_model(settings)
    services.check_summary_provider(settings)
    on_event(Stage.SERVICES_READY)


def write_notes(
    settings: Settings, call: Call, on_event: OnEvent, app: str = ""
) -> Page | None:
    """Turn a finished recording into a saved page. None means that nobody spoke.

    Notes that the user touched stay as they are. The audio is deleted at the very end, and
    only if the settings ask for it.
    """
    store = Store(settings)
    before = _page_before(store, call, app)
    prepare_services(settings, on_event)
    on_event(Stage.TRANSCRIBING)
    lines = transcribe_call(
        settings, call, lambda side, done, total: on_event(Transcribed(side, done, total))
    )
    if not lines:
        return None
    call.transcript.write_text(report.format_transcript(lines), encoding="utf-8")
    store.save_lines(before.id, lines)

    on_event(Stage.SUMMARIZING)
    result = update_all(
        settings,
        tuple(note for note in before.notes if note.is_mine),
        lines,
        lambda number, total: on_event(SummarizingPart(number, total)),
    )
    page = store.save(
        replace(
            before,
            title=before.title if before.title_is_mine else result.title,
            notes=result.notes,
            blocks=tuple(block for block in before.blocks if block.id != OLD_SUMMARY),
        )
    )
    _write_files(call, page, lines)
    if not settings.keep_audio:
        storage.delete_audio(call)
    return page


def _page_before(store: Store, call: Call, app: str) -> Page:
    """Return the page that a call already has, or an empty one."""
    name = PageId(call.name)
    if store.has_page(name):
        return store.load(name)
    return Page(name, call=call_info(call, app))


def _write_files(call: Call, page: Page, lines: Lines) -> None:
    """Write the page as Markdown and as a web page. Notes from before there were pages
    exist only as text, so those are kept in history."""
    if page.revision == 1 and call.notes.exists():
        call.history.mkdir(exist_ok=True)
        call.notes.replace(call.history / call.notes.name)
    call.notes.write_text(report.format_report(page, lines), encoding="utf-8")
    call.web_page.write_text(build_page(page, lines), encoding="utf-8")
