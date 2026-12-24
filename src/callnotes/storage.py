"""Where files live on disk: one folder per call, plus the speech model."""

import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from callnotes.config import Settings
from callnotes.models import CallNotesError, Speaker

CALLS = "calls"
SPEECH_MODELS = "speech-models"

# What each choice of the "clean" command deletes.
CLEANABLE = {
    "models": (SPEECH_MODELS,),
    "calls": (CALLS,),
    "all": (SPEECH_MODELS, CALLS),
}


@dataclass(frozen=True)
class Call:
    """One recorded call. Knows the name of every file in its folder."""

    folder: Path

    @property
    def name(self) -> str:
        """The folder name, which is the date and time the call started."""
        return self.folder.name

    @property
    def transcript(self) -> Path:
        """The plain text transcript."""
        return self.folder / "transcript.txt"

    @property
    def notes(self) -> Path:
        """The finished notes in Markdown."""
        return self.folder / "notes.md"

    def audio(self, speaker: Speaker) -> Path:
        """The recording of one side: me.wav or them.wav."""
        return self.folder / f"{speaker.lower()}.wav"


def new_call(settings: Settings) -> Call:
    """Name a call after the current time. The recorder creates the folder itself."""
    return Call(settings.data_dir / CALLS / datetime.now().strftime("%Y-%m-%d_%H%M%S"))


def find_call(settings: Settings, name: str | None) -> Call:
    """Find a recorded call by name, or the latest one. Names sort by date."""
    calls = settings.data_dir / CALLS
    folders = [calls / name] if name else sorted(calls.glob("*"), reverse=True)
    for call in map(Call, folders):
        if call.audio(Speaker.ME).exists():
            return call
    raise CallNotesError(f"No recording found at {calls / name if name else calls}")


def create_data_folders(settings: Settings) -> None:
    """Create the data folders, because Docker refuses to mount one that is missing."""
    for name in (SPEECH_MODELS, CALLS):
        (settings.data_dir / name).mkdir(parents=True, exist_ok=True)


def folder_size_gb(folder: Path) -> float:
    """Add up file sizes. lstat is used because Windows cannot follow Linux links."""
    return sum(f.lstat().st_size for f in folder.rglob("*")) / 1e9


def cleanable_folders(settings: Settings, choice: str) -> list[Path]:
    """List the existing folders that a "clean" choice would delete."""
    folders = (settings.data_dir / name for name in CLEANABLE[choice])
    return [f for f in folders if f.exists()]


def delete_folders(folders: list[Path]) -> None:
    """Permanently delete folders. The caller must have asked the user first."""
    for folder in folders:
        shutil.rmtree(folder)
