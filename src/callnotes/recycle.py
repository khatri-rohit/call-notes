"""Move a folder to the Windows recycle bin."""

import ctypes
from ctypes import wintypes
from pathlib import Path

from callnotes.models import CallNotesError

_DELETE = 3
_ALLOW_UNDO = 0x40  # use the recycle bin
_NO_CONFIRMATION = 0x10
_SILENT = 0x4
_NO_ERROR_WINDOW = 0x400
_WARN_IF_PERMANENT = 0x4000  # asks first when the drive has no recycle bin


class _Operation(ctypes.Structure):
    """SHFILEOPSTRUCTW, as Windows declares it."""

    _fields_ = [
        ("window", wintypes.HWND),
        ("function", wintypes.UINT),
        ("source", wintypes.LPCWSTR),
        ("target", wintypes.LPCWSTR),
        ("flags", ctypes.c_uint16),
        ("was_aborted", wintypes.BOOL),
        ("name_mappings", ctypes.c_void_p),
        ("progress_title", wintypes.LPCWSTR),
    ]


def recycle(folder: Path) -> None:
    """Move a folder to the recycle bin, where the user can restore it."""
    flags = _ALLOW_UNDO | _NO_CONFIRMATION | _SILENT | _NO_ERROR_WINDOW | _WARN_IF_PERMANENT
    # Windows expects a list of paths that ends with an empty one.
    operation = _Operation(function=_DELETE, source=f"{folder.resolve()}\0", flags=flags)
    result = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(operation))
    if result or operation.was_aborted:
        raise CallNotesError(f"Windows could not delete {folder}. Is a file in it open?")
