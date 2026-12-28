"""The program around the window: the icon near the clock, a shortcut, and the offer to take
notes when a call begins. Closing the window leaves the icon, so that the offer can appear.
"""

import ctypes
import json
import logging
import threading
from collections.abc import Callable
from contextlib import suppress
from ctypes import wintypes
from typing import Any

import comtypes
import webview

from callnotes import apps, log
from callnotes.config import load_settings
from callnotes.models import CallNotesError
from callnotes.storage import LOGS
from callnotes.window import UI, Api, Events

TITLE = "call-notes"
LOOK_SECONDS = 3.0
SHORTCUT = "Ctrl + Alt + N"
_CTRL_ALT_NO_REPEAT = 0x2 | 0x1 | 0x4000
_HOTKEY_MESSAGE = 0x312
_QUIT_MESSAGE = 0x12
_ALREADY_EXISTS = 183
_YES = 6
_YES_NO_QUESTION_ON_TOP = 0x4 | 0x20 | 0x40000 | 0x100  # "No" is chosen at first
_ERROR_ON_TOP = 0x10 | 0x40000
_RESTORE = 9
OFFER_SIZE = (420, 156)

_OFFER_PAGE = """<!DOCTYPE html><meta charset="utf-8"><style>
:root { color-scheme: light dark }
body { margin: 0; padding: 20px 24px; overflow: hidden; background: light-dark(#fff, #161615);
  color: light-dark(#111110, #f1f0ec); font: 500 19px/1.4 "Segoe UI", sans-serif }
p { margin: 0 0 14px } button { font: inherit; font-size: 16px; border: 0; cursor: pointer;
  color: inherit; background: none; padding: 8px 0; margin-right: 22px }
#yes { background: #ffe63b; color: #111; padding: 8px 18px; border-radius: 6px }
</style><p id="text"></p><button id="yes">Start notes</button><button id="no">Not now</button>
<script>document.getElementById('text').textContent = NAME + ' is in a call. Start notes?';
document.getElementById('yes').onclick = () => pywebview.api.accept();
document.getElementById('no').onclick = () => pywebview.api.dismiss();</script>"""


class CallWatcher:
    """Notices when a known call app begins to use the microphone. Each call counts once."""

    def __init__(self) -> None:
        """Nothing is known yet."""
        self._known: set[str] = set()

    def new_call(self, using_microphone: set[str], *, is_recording: bool) -> str | None:
        """Return the app whose call just began. A call that is or was recorded is known, so
        it is not offered again when only the notes were ended."""
        in_call = {name for name in using_microphone if name.lower() in apps.CALL_APPS}
        new = in_call - self._known
        self._known = in_call
        return min(new) if new and not is_recording else None


class _Offer:
    """The buttons of the small window that offers to take notes."""

    def __init__(self, on_accept: Callable[[], None], on_close: Callable[[], None]) -> None:
        """Prepare what each button does."""
        self._on_accept = on_accept
        self._on_close = on_close

    def accept(self) -> None:
        """Start to record."""
        self._on_close()
        self._on_accept()

    def dismiss(self) -> None:
        """Leave this call alone."""
        self._on_close()


class Desktop:
    """Owns the window, the icon and everything that runs while the window is closed."""

    def __init__(self, api: Api, events: Events, logger: logging.Logger) -> None:
        """Create the window. run() shows it."""
        self._api = api
        self._events = events
        self._log = logger
        self._is_quitting = threading.Event()
        self._icon: Any = None
        self._offer: Any = None
        self._shortcut_thread = 0
        window = webview.create_window(
            TITLE,
            str(UI / "index.html"),
            js_api=api,
            width=1120,
            height=800,
            min_size=(420, 560),
        )
        if window is None:
            raise CallNotesError("Windows could not open a window.")
        self._window: Any = window
        self._window.events.closing += self._on_closing

    def run(self) -> None:
        """Show the window, and return when the user quits. The notes of the last call are
        finished after that, which can take a while: the window is gone by then, so a
        second start must not look like nothing happened."""
        webview.start(self._on_started, gui="edgechromium")
        self._is_quitting.set()
        if self._shortcut_thread:
            ctypes.windll.user32.PostThreadMessageW(self._shortcut_thread, _QUIT_MESSAGE, 0, 0)
        self._events.stop()
        self._api.close()

    def _on_started(self) -> None:
        """Start everything else once there is a window."""
        self._window.events.loaded.wait()
        self._events.deliver(self._window.evaluate_js)
        with suppress(Exception):  # without an icon, closing the window quits
            self._on_window(self._add_icon)
        for work in (self._watch_calls, self._watch_shortcut):
            threading.Thread(target=work, daemon=True).start()

    def show(self) -> None:
        """Bring the window to the front."""
        self._on_window(self._bring_to_front)

    def _bring_to_front(self) -> None:
        """Show the window above all others once. This runs on the thread of the window."""
        from System.Windows.Forms import FormWindowState  # type: ignore[import-not-found]

        form = self._window.native
        form.Show()
        if form.WindowState == FormWindowState.Minimized:
            form.WindowState = FormWindowState.Normal
        form.TopMost = True
        form.TopMost = False
        form.Activate()

    def _on_window(self, work: Callable[[], None]) -> None:
        """Run something on the thread of the window. Changing the window from any other one
        can lock both threads for ever."""
        self._window.native.Invoke(_action(work))

    def _hide_icon(self) -> None:
        """Remove the icon at once, instead of when the mouse next passes over it."""
        self._icon.Visible = False

    def quit(self) -> None:
        """Close everything, after asking if a call is recorded."""
        if self._api.is_in_call() and not _confirm_end():
            return
        self._is_quitting.set()
        if self._icon:
            self._on_window(self._hide_icon)
        self._window.destroy()

    def _on_closing(self) -> bool:
        """Decide whether the window may close. It is only hidden if the icon stays."""
        if self._is_quitting.is_set():
            return True
        if self._api.is_in_call():
            if not _confirm_end():
                return False
            # Ending takes a moment, and the window must keep answering meanwhile.
            threading.Thread(target=self._end_and_hide, daemon=True).start()
            return False
        if self._icon is None:
            return True
        self._window.hide()
        return False

    def _end_and_hide(self) -> None:
        """End the call, whose notes are finished while the window is closed."""
        self._api.end_call()
        self._window.evaluate_js("s.call = null; openStart()")
        if self._icon is None:
            self._is_quitting.set()
            self._window.destroy()
        else:
            self._window.hide()

    def _add_icon(self) -> None:
        """Put the icon near the clock. This runs on the thread of the window."""
        import clr

        clr.AddReference("System.Windows.Forms")
        clr.AddReference("System.Drawing")
        from System.Drawing import Bitmap, Brushes, Graphics, Icon  # type: ignore[import-not-found]
        from System.Windows.Forms import (
            ContextMenuStrip,
            MouseButtons,
            NotifyIcon,
        )

        picture = Bitmap(32, 32)
        graphics = Graphics.FromImage(picture)
        graphics.FillRectangle(Brushes.White, 2, 2, 28, 28)
        graphics.FillRectangle(Brushes.Gold, 6, 12, 20, 8)
        graphics.Dispose()

        menu = ContextMenuStrip()
        menu.Items.Add("Open").Click += lambda *_: self._later(self.show)
        menu.Items.Add("Quit").Click += lambda *_: self._later(self.quit)
        icon = NotifyIcon()
        icon.Icon = Icon.FromHandle(picture.GetHicon())
        icon.Text = f"{TITLE} ({SHORTCUT})"
        icon.ContextMenuStrip = menu

        def on_click(_: Any, event: Any) -> None:
            """Open the window with the left button. The right one opens the menu."""
            if event.Button == MouseButtons.Left:
                self._later(self.show)

        icon.MouseClick += on_click
        icon.Visible = True
        self._icon = icon

    def _later(self, work: Callable[[], None]) -> None:
        """Run something away from the thread of the window, which it may have to wait for."""
        threading.Thread(target=work, daemon=True).start()

    def _watch_calls(self) -> None:
        """Offer to take notes when a call begins."""
        watcher = CallWatcher()
        was_recording = False
        with apps.windows_audio():
            while not self._is_quitting.wait(LOOK_SECONDS):
                try:
                    using = apps.apps_using_microphone()
                except (OSError, comtypes.COMError) as e:
                    log.problem(self._log, "Looking for a call", e)
                    continue  # a device just changed
                is_recording = self._api.is_in_call()
                name = watcher.new_call(using, is_recording=is_recording or was_recording)
                was_recording = is_recording
                if name:
                    self._close_offer()
                    self._show_offer(name)
                elif self._offer and not any(n.lower() in apps.CALL_APPS for n in using):
                    self._close_offer()

    def _show_offer(self, name: str) -> None:
        """Open the small window above all others, without taking the keyboard."""

        def accept() -> None:
            """Record this app, in the window."""
            answer = self._api.choose("app", name)
            self.show()
            if "error" not in answer:
                self._events.send({"type": "start_call"})

        width, height = OFFER_SIZE
        screen = webview.screens[0]
        self._offer = webview.create_window(
            f"{TITLE}: a call",
            html=_OFFER_PAGE.replace("NAME", json.dumps(name).replace("<", "\\u003c")),
            js_api=_Offer(accept, self._close_offer),
            width=width,
            height=height,
            x=screen.x + screen.width - width - 24,
            y=screen.y + screen.height - height - 72,
            on_top=True,
            frameless=True,
            easy_drag=False,
            focus=False,
        )

    def _close_offer(self) -> None:
        """Close the small window, if it is open."""
        offer, self._offer = self._offer, None
        if offer:
            with suppress(Exception):  # the user may have closed it already
                offer.destroy()

    def _watch_shortcut(self) -> None:
        """Open the window when the shortcut is pressed anywhere in Windows."""
        user32 = ctypes.windll.user32
        if not user32.RegisterHotKey(None, 1, _CTRL_ALT_NO_REPEAT, ord("N")):
            return  # another program uses it
        self._shortcut_thread = ctypes.windll.kernel32.GetCurrentThreadId()
        message = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == _HOTKEY_MESSAGE:
                self.show()
        user32.UnregisterHotKey(None, 1)


def open_app() -> None:
    """Open the window, or bring the one that is already open to the front. If the earlier
    one is only finishing notes, say so instead of showing nothing."""
    settings = load_settings()
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW(None, False, "call-notes-window")
    if ctypes.get_last_error() == _ALREADY_EXISTS:
        user32 = ctypes.windll.user32
        window = user32.FindWindowW(None, TITLE)
        if window:
            user32.ShowWindow(window, _RESTORE)
            user32.SetForegroundWindow(window)
        else:
            ctypes.windll.user32.MessageBoxW(
                None,
                "call-notes is still writing the notes of your last call. It closes by "
                "itself in a moment; start it again then.",
                TITLE,
                _ERROR_ON_TOP,
            )
        return
    events = Events()
    logger = log.start(settings.data_dir / LOGS)
    logger.info("Started, data in %s", settings.data_dir)
    Desktop(Api(settings, events.send), events, logger).run()
    logger.info("Closed")


def main() -> None:
    """Start without a terminal, and show a problem in a small window."""
    try:
        open_app()
    except CallNotesError as e:
        ctypes.windll.user32.MessageBoxW(None, str(e), TITLE, _ERROR_ON_TOP)


def _confirm_end() -> bool:
    """Ask before a call that is being recorded ends."""
    text = "A call is being recorded. End it? The recording and the notes are kept."
    answer = ctypes.windll.user32.MessageBoxW(None, text, TITLE, _YES_NO_QUESTION_ON_TOP)
    return bool(answer == _YES)


def _action(work: Callable[[], None]) -> Any:
    """Wrap a function so that Windows Forms can run it on its own thread."""
    from System import Action  # type: ignore[import-not-found]

    return Action(work)
