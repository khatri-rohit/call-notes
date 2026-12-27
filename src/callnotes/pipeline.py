"""The steps after a recording: transcript, notes, files. Nothing here prints, so the
command line and a window can both use it."""

from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum, auto

from callnotes import notes, report, services, storage
from callnotes.config import Settings
from callnotes.models import CallNotes, Speaker
from callnotes.page import build_page
from callnotes.storage import Call
from callnotes.summary import summarize
from callnotes.transcription import transcribe_call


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


def write_notes(settings: Settings, call: Call, on_event: OnEvent) -> CallNotes | None:
    """Turn a finished recording into saved notes. None means that nobody spoke.

    The audio is deleted at the very end, and only if the settings ask for it.
    """
    prepare_services(settings, on_event)
    on_event(Stage.TRANSCRIBING)
    lines = transcribe_call(
        settings, call, lambda side, done, total: on_event(Transcribed(side, done, total))
    )
    if not lines:
        return None
    transcript = report.format_transcript(lines)
    call.transcript.write_text(transcript, encoding="utf-8")
    notes.save_transcript(call, lines)

    on_event(Stage.SUMMARIZING)
    summary = summarize(
        settings, transcript, lambda number, total: on_event(SummarizingPart(number, total))
    )
    notes.save_note(call, summary)
    markdown = report.format_report(report.format_notes(call.name, summary), transcript)
    call.notes.write_text(markdown, encoding="utf-8")
    call.page.write_text(build_page(call.name, summary, lines), encoding="utf-8")
    if not settings.keep_audio:
        storage.delete_audio(call)
    return summary
