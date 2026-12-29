"""The small window that offers to take notes when a call begins in the chosen app.

It stays above all other windows, also above call windows that do the same, until it is
answered or closed. It never takes the keyboard, so typing goes on where it was.
"""

import ctypes
import json
import threading
from collections.abc import Callable
from contextlib import suppress
from ctypes import wintypes
from typing import Any, NamedTuple

import webview

from callnotes.models import Mode

TITLE = "call-notes: a call"
SIZE = (440, 132)
FROM_TOP = 24
RAISE_SECONDS = 1.0
_TOPMOST = -1
_NO_ACTIVATE_SHOW_LATER = 0x10 | 0x40 | 0x4000  # later: never wait for the window's thread
_NEAREST = 2
_NORMAL_DPI = 96

_PAGE = """<!DOCTYPE html><meta charset="utf-8"><style>
:root { color-scheme: light dark }
body { margin: 0; padding: 20px 24px; overflow: hidden; background: light-dark(#fff, #161615);
  color: light-dark(#111110, #f1f0ec); font: 500 19px/1.4 "Segoe UI", sans-serif }
p { margin: 0 0 14px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis }
button { font: inherit; font-size: 16px; border: 0; cursor: pointer;
  color: inherit; background: none; padding: 8px 0; margin-right: 22px }
#yes { background: #ffe63b; color: #111; padding: 8px 18px; border-radius: 6px }
</style><p id="text"></p><button id="yes">Start notes</button><button id="no">Not now</button>
<script>document.getElementById('text').textContent = TEXT;
document.getElementById('yes').onclick = () => pywebview.api.accept();
document.getElementById('no').onclick = () => pywebview.api.dismiss();</script>"""


class Area(NamedTuple):
    """A rectangle on the desktop, in the pixels of the screen."""

    left: int
    top: int
    width: int
    height: int


def place(screen: Area, scale: float) -> Area:
    """Put the offer at the top centre of a screen, where people look during a call and
    where call apps rarely put their own small windows."""
    width, height = (round(side * scale) for side in SIZE)
    left = screen.left + (screen.width - width) // 2
    return Area(left, screen.top + round(FROM_TOP * scale), width, height)


class _Buttons:
    """What the page of the offer can call."""

    def __init__(self, on_accept: Callable[[], None], on_dismiss: Callable[[], object]) -> None:
        """Prepare what each button does."""
        self._on_accept = on_accept
        self._on_dismiss = on_dismiss

    def accept(self) -> None:
        """Take notes of this call."""
        self._on_accept()

    def dismiss(self) -> None:
        """Leave this call alone."""
        self._on_dismiss()


class Offer:
    """Shows one offer at a time."""

    def __init__(self, on_accept: Callable[[str], None]) -> None:
        """Set what happens with the name of the app when the user says yes."""
        self._on_accept = on_accept
        self._lock = threading.Lock()
        self._window: Any = None
        self._closed = threading.Event()

    def show(self, app: str, mode: Mode) -> None:
        """Offer to take notes of a call in this app, instead of any earlier offer. It says so
        when they would not go to Work."""
        self.close()

        def accept() -> None:
            """Close first, so that a second click cannot do anything."""
            if self.close():
                self._on_accept(app)

        notes = "notes" if mode is Mode.WORK else "personal notes"
        text = f"{app} is in a call. Start {notes}?"
        area = place(_screen_in_use(), _scale())
        window = webview.create_window(
            TITLE,
            html=_PAGE.replace("TEXT", json.dumps(text).replace("<", "\\u003c")),
            js_api=_Buttons(accept, self.close),
            width=SIZE[0],
            height=SIZE[1],
            x=round(area.left / _scale()),
            y=round(area.top / _scale()),
            on_top=True,
            frameless=True,
            easy_drag=False,
            focus=False,
        )
        with self._lock:
            self._window, self._closed = window, threading.Event()
        threading.Thread(
            target=_keep_on_top, args=(window, area, self._closed), daemon=True
        ).start()

    def close(self) -> bool:
        """Close the offer. Returns whether there was one."""
        with self._lock:
            window, self._window = self._window, None
            self._closed.set()
        if window is None:
            return False
        with suppress(Exception):  # the user may have closed it already
            window.destroy()
        return True


def _keep_on_top(window: Any, area: Area, closed: threading.Event) -> None:
    """Raise the offer again and again. "Always on top" alone is not enough: of several such
    windows, Windows shows the one that was raised last."""
    with suppress(Exception):  # the window can go at any moment
        handle = wintypes.HWND(window.native.Handle.ToInt64())
        while True:
            ctypes.windll.user32.SetWindowPos(
                handle, wintypes.HWND(_TOPMOST), *area, _NO_ACTIVATE_SHOW_LATER
            )
            if closed.wait(RAISE_SECONDS):
                return


class _MonitorInfo(ctypes.Structure):
    """What Windows says about one screen."""

    _fields_ = [
        ("size", wintypes.DWORD),
        ("whole", wintypes.RECT),
        ("work", wintypes.RECT),  # without the taskbar
        ("flags", wintypes.DWORD),
    ]


def _screen_in_use() -> Area:
    """Find the screen of the window that the user works in."""
    user32 = ctypes.windll.user32
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.MonitorFromWindow.restype = wintypes.HMONITOR
    user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_MonitorInfo)]
    info = _MonitorInfo(size=ctypes.sizeof(_MonitorInfo))
    monitor = user32.MonitorFromWindow(user32.GetForegroundWindow(), _NEAREST)
    user32.GetMonitorInfoW(monitor, ctypes.byref(info))
    work = info.work
    return Area(work.left, work.top, work.right - work.left, work.bottom - work.top)


def _scale() -> float:
    """How much larger Windows draws everything. This program sees one value for all screens."""
    return float(ctypes.windll.user32.GetDpiForSystem() / _NORMAL_DPI)
