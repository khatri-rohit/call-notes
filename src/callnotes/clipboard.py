"""Put text on the Windows clipboard.

Windows is asked directly, because clip.exe leaves an invisible character at the start.
"""

import ctypes
import time
from ctypes import wintypes

from callnotes.models import CallNotesError

_UNICODE_TEXT = 13
_MOVEABLE = 2
_ATTEMPTS = 10  # another program can hold the clipboard for a moment


def copy(text: str) -> None:
    """Replace what is on the clipboard with this text, in any language."""
    user32 = ctypes.WinDLL("user32")
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    user32.SetClipboardData.restype = wintypes.HANDLE

    data = (text.replace("\n", "\r\n") + "\0").encode("utf-16-le")
    memory = kernel32.GlobalAlloc(_MOVEABLE, len(data))
    address = kernel32.GlobalLock(memory) if memory else None
    if not address:
        raise CallNotesError("There is not enough memory to copy the notes.")
    ctypes.memmove(address, data, len(data))
    kernel32.GlobalUnlock(memory)

    for _ in range(_ATTEMPTS):
        if user32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        kernel32.GlobalFree(memory)
        raise CallNotesError("Another program is using the clipboard. Try again.")
    user32.EmptyClipboard()
    is_copied = user32.SetClipboardData(_UNICODE_TEXT, memory)  # Windows owns the memory now
    user32.CloseClipboard()
    if not is_copied:
        kernel32.GlobalFree(memory)
        raise CallNotesError("Windows did not accept the notes on the clipboard.")
