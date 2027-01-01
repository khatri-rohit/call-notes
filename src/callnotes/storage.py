"""Where files live on disk: one folder per call, plus the speech model."""

import msvcrt
import os
import shutil
import wave
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from callnotes import wav
from callnotes.config import Settings
from callnotes.models import CallInfo, CallNotesError, Speaker

CALLS = "calls"
PAGES = "pages"  # pages without a call
SPEECH_MODELS = "speech-models"
LOGS = "logs"
RECORDING_LOCK = "recording.lock"
NAME_FORMAT = "%Y-%m-%d_%H%M%S"
STAMP_LENGTH = 17  # of a name in this format

# What each choice of the "clean" command deletes.
CLEANABLE = {
    "models": (SPEECH_MODELS,),
    "calls": (CALLS,),
    "pages": (PAGES,),
    "all": (SPEECH_MODELS, CALLS, PAGES),
}


@dataclass(frozen=True)
class Call:
    """One recorded call. Gives the path of every file in its folder."""

    folder: Path

    @property
    def name(self) -> str:
        """The folder name, which is the date and time the call started."""
        return self.folder.name

    @property
    def started(self) -> datetime | None:
        """When the call started, or None if the folder was given another name. A copy has a
        number after the time."""
        try:
            return datetime.strptime(self.name[:STAMP_LENGTH], NAME_FORMAT)
        except ValueError:
            return None

    @property
    def page_data(self) -> Path:
        """The page as data. The Markdown and web page are written from it."""
        return self.folder / "page.json"

    @property
    def transcript(self) -> Path:
        """The plain text transcript."""
        return self.folder / "transcript.txt"

    @property
    def transcript_data(self) -> Path:
        """The transcript as data, with exact times."""
        return self.folder / "transcript.json"

    @property
    def note(self) -> Path:
        """The notes as data, in the format before page.json."""
        return self.folder / "note.json"

    @property
    def history(self) -> Path:
        """The folder with earlier versions of the page."""
        return self.folder / "history"

    @property
    def undone(self) -> Path:
        """The folder with versions that were undone, for redo."""
        return self.folder / "undone"

    @property
    def notes(self) -> Path:
        """The finished notes in Markdown."""
        return self.folder / "notes.md"

    @property
    def web_page(self) -> Path:
        """The notes as a web page, which opens after the call."""
        return self.folder / "notes.html"

    def audio(self, speaker: Speaker) -> Path:
        """The recording of one side: me.wav or them.wav."""
        return self.folder / f"{speaker.lower()}.wav"


def new_call(settings: Settings) -> Call:
    """Name a call after the current time. The recorder creates the folder."""
    return Call(settings.mode_dir / CALLS / datetime.now().strftime(NAME_FORMAT))


def find_call(settings: Settings, name: str | None) -> Call:
    """Find a recorded call by name, or the latest one. Names sort by date."""
    calls = settings.mode_dir / CALLS
    folders = [calls / name] if name else sorted(calls.glob("*"), reverse=True)
    for call in map(Call, folders):
        if call.audio(Speaker.ME).exists():
            return call
    if name and Call(calls / name).transcript.exists():
        raise CallNotesError(
            f"The audio of {name} was deleted, so its notes cannot be redone. "
            f"Its transcript and notes are still in {calls / name}"
        )
    raise CallNotesError(f"No recording found at {calls / name if name else calls}")


def delete_audio(call: Call) -> None:
    """Permanently delete a call's recordings. Its transcript and notes stay."""
    for speaker in Speaker:
        call.audio(speaker).unlink(missing_ok=True)


def call_info(folder: Call, app: str = "") -> CallInfo:
    """Describe a recording from its folder name and the length of its audio."""
    return CallInfo(app, folder.started, max(seconds_saved(folder.audio(s)) for s in Speaker))


def seconds_saved(path: Path) -> float:
    """Return the length of a recording, or 0 if it is missing or was cut off."""
    try:
        with wave.open(str(path), "rb") as reader:
            return reader.getnframes() / wav.SAMPLE_RATE
    except (OSError, EOFError, wave.Error):
        return 0.0


def write_atomic(path: Path, text: str) -> None:
    """Write a whole file or nothing, so a crash never leaves half a file."""
    draft = path.with_suffix(".tmp")
    draft.write_text(text, encoding="utf-8")
    os.replace(draft, path)


def write_remembered(path: Path, text: str) -> None:
    """Write a small file with a choice of the user, and make its folder if it is missing."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(path, text)
    except OSError as e:
        raise CallNotesError(f"Cannot write {path}: {e.strerror}.") from e


def create_data_folders(settings: Settings) -> None:
    """Create the data folders, because Docker refuses to mount one that is missing."""
    try:
        for name in (SPEECH_MODELS, CALLS):
            (settings.data_dir / name).mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise CallNotesError(f"Cannot use DATA_DIR {settings.data_dir}: {e.strerror}.") from e


@contextmanager
def recording_lock(settings: Settings) -> Iterator[None]:
    """Make sure that nothing else records, or deletes files, while this block runs.

    Windows gives the lock back by itself when the app crashes.
    """
    create_data_folders(settings)
    with (settings.data_dir / RECORDING_LOCK).open("a+b") as file:
        file.seek(0)
        try:
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as e:
            raise CallNotesError("A call is being recorded. End it first.") from e
        try:
            yield
        finally:
            file.seek(0)
            msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)


def folder_size_gb(folder: Path) -> float:
    """Add up file sizes. lstat skips following Linux links, which fails on Windows."""
    return sum(f.lstat().st_size for f in folder.rglob("*")) / 1e9


def cleanable_folders(settings: Settings, choice: str) -> list[Path]:
    """List the existing folders that a "clean" choice would delete."""
    folders = (settings.data_dir / name for name in CLEANABLE[choice])
    return [f for f in folders if f.exists()]


def delete_folders(folders: list[Path]) -> None:
    """Permanently delete folders. Ask the user before calling this."""
    for folder in folders:
        shutil.rmtree(folder)
