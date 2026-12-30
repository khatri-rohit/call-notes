"""Tests for the shortcuts, written to a temporary folder instead of the real desktop."""

import struct
from pathlib import Path

import comtypes.client
import pytest

from callnotes.models import CallNotesError
from callnotes.shortcut import ICON, write_shortcut


def test_shortcut_opens_the_program(tmp_path: Path) -> None:
    """It names the program and our icon, also in a folder with spaces, and can be rewritten."""
    shell = comtypes.client.CreateObject("WScript.Shell", dynamic=True)
    folder = tmp_path / "my projects"
    folder.mkdir()
    for name in ("old.exe", "new.exe"):
        (folder / name).touch()
        file = write_shortcut(shell, tmp_path / "call-notes.lnk", folder / name)
    link = shell.CreateShortcut(str(file))
    assert Path(link.TargetPath) == folder / "new.exe"
    assert Path(link.WorkingDirectory) == folder
    assert link.IconLocation == f"{ICON},0"


def test_missing_program_writes_nothing(tmp_path: Path) -> None:
    """A shortcut that opens nothing is worse than a clear message."""
    file = tmp_path / "call-notes.lnk"
    with pytest.raises(CallNotesError, match="uv sync"):
        write_shortcut(None, file, tmp_path / "missing.exe")
    assert not file.exists()


def test_icon_has_every_size() -> None:
    """Windows uses small ones near the clock and large ones on the desktop."""
    data = ICON.read_bytes()
    count = struct.unpack_from("<HHH", data)[2]
    sizes = {data[6 + 16 * i] or 256 for i in range(count)}
    assert {16, 32, 48, 256} <= sizes
