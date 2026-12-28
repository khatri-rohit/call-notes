"""Find running apps, so that one of them can be recorded."""

import ctypes
import os
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from ctypes import wintypes
from dataclasses import dataclass
from functools import lru_cache

import comtypes
import psutil
from pycaw.api.audiopolicy import IAudioSessionControl2, IAudioSessionManager2
from pycaw.constants import DEVICE_STATE, EDataFlow
from pycaw.utils import AudioUtilities

from callnotes.models import CallNotesError

APPS_HELP = "Run: uv run callnotes apps"
BROWSERS = {"arc", "brave", "chrome", "firefox", "msedge", "opera", "vivaldi"}
# Parts of Windows that own windows or sounds but are not apps to record.
_NOT_APPS = {"applicationframehost", "explorer", "shellexperiencehost", "textinputhost"}
_SESSION_ACTIVE = 1
# Found among open apps when nothing was chosen yet.
CALL_APPS = (
    "cliq",
    "discord",
    "ms-teams",
    "skype",
    "slack",
    "teams",
    "webex",
    "whatsapp",
    "whatsapp.root",
    "zoom",
)
# Some apps, such as WhatsApp and Teams, are web pages and leave their sound to this program.
_WEB_VIEW = "msedgewebview2"


@dataclass(frozen=True)
class App:
    """A running app. The process is the one that started all its others."""

    name: str
    process_id: int
    has_sound: bool = False  # Windows lists it in the volume mixer
    is_playing: bool = False

    @property
    def is_browser(self) -> bool:
        """Whether recording it would include every open tab."""
        return self.name.lower() in BROWSERS


@contextmanager
def windows_audio() -> Iterator[None]:
    """Let a new thread ask Windows about apps and devices. The main thread always can."""
    comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
    try:
        yield
    finally:
        comtypes.CoUninitialize()


def apps_using_microphone() -> set[str]:
    """Names of the programs that listen to a microphone right now, which means a call."""
    names = _process_names()
    sessions = _sound_sessions(EDataFlow.eCapture)
    using = (pid for pid, is_active in sessions.items() if is_active)
    # The first one that is not a web view is the app that shows it.
    owners = (
        next(
            (names[p] for p in _with_ancestors(pid) if names.get(p, _WEB_VIEW) != _WEB_VIEW), ""
        )
        for pid in using
    )
    return {name for name in owners if name}


def list_apps() -> list[App]:
    """List apps that have a window or use sound, with those playing sound first."""
    sounds = _sound_sessions()
    ours = _with_ancestors(os.getpid())  # recording this program itself makes no sense
    ours = tuple(pid for pid in ours if _has_name(pid, _own_name()))
    return sorted(
        (
            app
            for app in _running_apps(sounds, sounds.keys() | _processes_with_windows())
            if app.name.lower() not in _NOT_APPS and app.process_id not in ours
        ),
        key=lambda app: (not app.is_playing, not app.has_sound, app.name.lower()),
    )


def find_app(wanted: str) -> App:
    """Find a running app by name, part of its name, or process number."""
    text = _program_name(wanted)
    # An app in the notification area has no window, so every process is searched.
    process_ids = [
        process_id
        for process_id, name in _process_names().items()
        if text in name.lower() or text == str(process_id)
    ]
    return match_app(_running_apps(_sound_sessions(), process_ids), wanted)


def process_to_record(app: App) -> int | None:
    """Which process to record now, or None while the app is not running.

    Windows records a process and those it started directly, but nothing deeper. Some
    apps play sound from deeper down, so then the process just above the sound is chosen.
    The answer changes when an app restarts or starts to use sound.
    """
    first = app.process_id if _has_name(app.process_id, app.name) else _find_again(app.name)
    if first is None:
        return None
    playing = (pid for pid, is_playing in sorted(_sound_sessions().items()) if is_playing)
    return follow_sound(first, [_with_ancestors(pid) for pid in playing])


def follow_sound(first: int, playing: Sequence[tuple[int, ...]]) -> int:
    """Choose the process that includes an app's sound. Each playing process comes with those
    above it.

    Whatever the app itself plays wins over programs further down, such as one that was
    started in its terminal. This program can be one of those, and must never record itself.
    """
    deeper = [
        above
        for above in playing
        if first in above and above.index(first) > 1 and os.getpid() not in above
    ]
    is_included = any(first in above[:2] for above in playing)
    return first if is_included or not deeper else deeper[0][1]


def match_app(apps: list[App], wanted: str) -> App:
    """Pick the one app that is meant, or fail if that is unclear.

    An exact name beats part of a name. Among copies of one app, the one that uses sound
    is meant.
    """
    text = _program_name(wanted)
    found = (
        [app for app in apps if str(app.process_id) == text]
        or [app for app in apps if app.name.lower() == text]
        or [app for app in apps if text in app.name.lower()]
    )
    if not found:
        raise CallNotesError(f"The app '{wanted}' is not running. Open it first. {APPS_HELP}")
    names = sorted({app.name for app in found})
    if len(names) > 1:
        raise CallNotesError(f"'{wanted}' matches several apps: {', '.join(names)}.")
    for candidates in (
        [app for app in found if app.is_playing],
        [app for app in found if app.has_sound],
        found,
    ):
        if len(candidates) == 1:
            return candidates[0]
    numbers = ", ".join(str(app.process_id) for app in found)
    raise CallNotesError(
        f"{names[0]} is running {len(found)} times. Use one of these numbers instead of "
        f"its name: {numbers}. {APPS_HELP}"
    )


def _own_name() -> str:
    """The program name of this process, usually python or pythonw."""
    return str(psutil.Process().name()).removesuffix(".exe")


def _program_name(file_name: str) -> str:
    """Turn a program's file name into the lower-case name that is searched for."""
    return file_name.lower().removesuffix(".exe")


def _process_names() -> dict[int, str]:
    """The program name of every running process except this one."""
    return {
        process.pid: process.info["name"].removesuffix(".exe")
        for process in psutil.process_iter(["name"])
        if process.info["name"] and process.pid != os.getpid()
    }


def _has_name(process_id: int, name: str) -> bool:
    """Whether a process still runs. Windows reuses numbers, so the name must fit too."""
    try:
        return bool(psutil.Process(process_id).name().removesuffix(".exe") == name)
    except psutil.Error:
        return False


def _find_again(name: str) -> int | None:
    """Find an app by its exact name after a restart. Among several copies, take the one
    with sound, else the oldest. A guess is better here than losing the rest of a call."""
    process_ids = [pid for pid, other in _process_names().items() if other == name]
    copies = _running_apps(_sound_sessions(), process_ids)
    if not copies:
        return None
    return min(
        copies, key=lambda app: (not app.is_playing, not app.has_sound, _started_at(app))
    ).process_id


def _started_at(app: App) -> float:
    """When an app started, or the far future if it just ended."""
    try:
        return float(psutil.Process(app.process_id).create_time())
    except psutil.Error:
        return float("inf")


def _with_ancestors(process_id: int) -> tuple[int, ...]:
    """A process, the one that started it, the one above that, and so on."""
    try:
        return _look_up_ancestors(process_id, psutil.Process(process_id).create_time())
    except psutil.Error:
        return ()


@lru_cache(maxsize=1024)
def _look_up_ancestors(process_id: int, _created: float) -> tuple[int, ...]:
    """Ask Windows once per process, because this stops all of Python for about 50 ms.
    Doing it again and again while recording would leave small gaps in the audio."""
    return (process_id, *(parent.pid for parent in psutil.Process(process_id).parents()))


def _running_apps(sounds: dict[int, bool], process_ids: Iterable[int]) -> list[App]:
    """Group processes into apps. sounds tells which processes use sound, and whether
    they are playing right now. An app also uses the sound of programs it started."""
    apps: dict[int, App] = {}
    with_sound: dict[int, bool] = {}
    for process_id, is_playing in sounds.items():
        for user in _with_ancestors(process_id):
            with_sound[user] = with_sound.get(user, False) or is_playing
    for process_id in process_ids:
        try:
            first = first_process(psutil.Process(process_id))
            name = first.name().removesuffix(".exe")
        except psutil.Error:
            continue  # it just ended, or belongs to Windows
        known = apps.get(first.pid, App(name, first.pid))
        apps[first.pid] = App(
            name,
            first.pid,
            has_sound=known.has_sound or process_id in with_sound,
            is_playing=known.is_playing or with_sound.get(process_id, False),
        )
    return list(apps.values())


def first_process(process: psutil.Process) -> psutil.Process:
    """Climb to the process that started an app. Apps like Cliq run many copies of one
    program, and sound often comes from one of the later ones."""
    name = process.name()
    if _program_name(name) == _WEB_VIEW:
        owner = next(
            (p for p in process.parents() if _program_name(p.name()) != _WEB_VIEW), None
        )
        return first_process(owner) if owner else process
    same = [parent for parent in process.parents() if parent.name() == name]
    return same[-1] if same else process


def _sound_sessions(direction: EDataFlow = EDataFlow.eRender) -> dict[int, bool]:
    """Processes in the volume mixer of any speaker, or using any microphone, and whether
    each is active."""
    sounds: dict[int, bool] = {}
    speakers = AudioUtilities.GetDeviceEnumerator().EnumAudioEndpoints(
        direction.value, DEVICE_STATE.ACTIVE.value
    )
    for index in range(speakers.GetCount()):
        manager = speakers.Item(index).Activate(
            IAudioSessionManager2._iid_, comtypes.CLSCTX_ALL, None
        )
        sessions = manager.QueryInterface(IAudioSessionManager2).GetSessionEnumerator()
        for number in range(sessions.GetCount()):
            session = sessions.GetSession(number).QueryInterface(IAudioSessionControl2)
            process_id = session.GetProcessId()
            if process_id:  # 0 is Windows itself
                is_playing = session.GetState() == _SESSION_ACTIVE
                sounds[process_id] = sounds.get(process_id, False) or is_playing
    return sounds


def _processes_with_windows() -> set[int]:
    """Processes that show a window with a title."""
    user32 = ctypes.windll.user32
    found: set[int] = set()

    def visit(window: int, _: int) -> bool:
        """Note who owns one window. Returning True asks for the next one."""
        if user32.IsWindowVisible(window) and user32.GetWindowTextLengthW(window):
            process_id = wintypes.DWORD()
            user32.GetWindowThreadProcessId(window, ctypes.byref(process_id))
            found.add(process_id.value)
        return True

    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows(callback(visit), 0)
    return found
