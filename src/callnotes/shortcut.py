"""Puts call-notes on the desktop and in the Start menu, so that it opens like any other app."""

import sys
from pathlib import Path
from typing import Any

import comtypes
import comtypes.client

from callnotes.models import CallNotesError

ICON = Path(__file__).with_name("icon.ico")
PROGRAM = "callnotes-app.exe"  # the entry in pyproject.toml that opens without a terminal
FILE_NAME = "call-notes.lnk"
PLACES = ("Desktop", "Programs")  # what Windows calls the desktop and the Start menu


def add_shortcuts() -> list[Path]:
    """Add the app to the desktop and the Start menu, and return the files. Doing it again
    corrects them, such as after the project folder was moved."""
    shell = comtypes.client.CreateObject("WScript.Shell", dynamic=True)
    program = Path(sys.executable).with_name(PROGRAM)
    return [
        write_shortcut(shell, Path(shell.SpecialFolders(place)) / FILE_NAME, program)
        for place in PLACES
    ]


def write_shortcut(shell: Any, file: Path, program: Path) -> Path:
    """Write one shortcut to a program, over an earlier one."""
    if not program.exists():
        raise CallNotesError(f"{program} is missing. Run 'uv sync' in the project folder.")
    try:
        link = shell.CreateShortcut(str(file))
        link.TargetPath = str(program)
        link.WorkingDirectory = str(program.parent)
        link.IconLocation = f"{ICON},0"
        link.Description = "Take notes on a call"
        link.Save()
    except comtypes.COMError as e:
        raise CallNotesError(f"Windows could not write {file}.") from e
    return file
