"""Choose the mode, the app, the speaker and the microphone, and say why.

Only the window remembers choices. The command line uses its options, .env and Windows.
"""

import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from enum import StrEnum
from pathlib import Path

from callnotes.apps import CALL_APPS, App
from callnotes.config import Settings
from callnotes.models import CallNotesError, Mode
from callnotes.sources import DeviceNames
from callnotes.storage import write_atomic

FILE = "choices.json"  # one for each mode
MODE_FILE = "mode.txt"
SECTIONS_FILE = "sections.json"  # one for each mode
NOTCH_FILE = "notch.txt"


class Place(StrEnum):
    """Where the line floats in the window."""

    TOP_LEFT = "top-left"
    TOP = "top"
    TOP_RIGHT = "top-right"
    BOTTOM_LEFT = "bottom-left"
    BOTTOM = "bottom"
    BOTTOM_RIGHT = "bottom-right"


class Reason(StrEnum):
    """Why something was chosen, as the window says it."""

    LAST_TIME = "Same as last time."
    SETTING = "From your settings."
    WINDOWS = "Same as Windows."
    CALL_APP = "Chosen because it is open."
    EVERYTHING = "Everything you hear is recorded."


@dataclass(frozen=True)
class Remembered:
    """What was chosen last. None means never, and "" means the first option: every app, or
    whatever Windows uses."""

    app: str | None = None
    speaker: str | None = None
    microphone: str | None = None


@dataclass(frozen=True)
class Choice:
    """A name to record, and why. "" stands for every app."""

    name: str
    reason: Reason


def load(settings: Settings) -> Remembered:
    """Read the last choices. A missing or damaged file means that there are none."""
    try:
        data = json.loads((settings.mode_dir / FILE).read_text(encoding="utf-8"))
        return Remembered(data["app"], data["speaker"], data["microphone"])
    except (OSError, ValueError, KeyError, TypeError):
        return Remembered()


def save(settings: Settings, choices: Remembered) -> None:
    """Remember the choices for the next call."""
    _write(settings.mode_dir / FILE, json.dumps(asdict(choices), ensure_ascii=False))


def load_mode(settings: Settings) -> Mode:
    """Read the mode that was used last. A missing or damaged file means Work."""
    try:
        return Mode((settings.data_dir / MODE_FILE).read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return Mode.WORK


def save_mode(settings: Settings, mode: Mode) -> None:
    """Remember the mode for the next start."""
    _write(settings.data_dir / MODE_FILE, mode)


def load_place(settings: Settings) -> Place:
    """Read where the line floats. At first it is at the bottom, below what is read."""
    try:
        return Place((settings.data_dir / NOTCH_FILE).read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return Place.BOTTOM


def save_place(settings: Settings, place: Place) -> None:
    """Remember where the user put the line."""
    _write(settings.data_dir / NOTCH_FILE, place)


def order_sections(settings: Settings, names: Sequence[str]) -> list[str]:
    """Put the headings of a page in the user's order. That is saved as positions, because a
    heading can hold somebody's name. Without a usable one, they stay as they are."""
    try:
        order = json.loads((settings.mode_dir / SECTIONS_FILE).read_text(encoding="utf-8"))
        if sorted(order) == [*range(len(names))]:
            return [names[at] for at in order]
    except (OSError, ValueError, TypeError):
        pass
    return [*names]


def move_section(
    settings: Settings, names: Sequence[str], name: str, before: str | None
) -> None:
    """Put a heading before another one, or at the end, on every page of this mode."""
    if name not in names:
        raise CallNotesError("This heading is not on the page.")
    if name == before:
        return
    order = [other for other in order_sections(settings, names) if other != name]
    order.insert(order.index(before) if before in order else len(order), name)
    positions = [names.index(other) for other in order]
    _write(settings.mode_dir / SECTIONS_FILE, json.dumps(positions))


def _write(path: Path, text: str) -> None:
    """Write a small file, and make its folder if it is missing."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(path, text)
    except OSError as e:
        raise CallNotesError(f"Cannot write {path}: {e.strerror}.") from e


def choose_device(remembered: str | None, setting: str, devices: DeviceNames) -> Choice:
    """Choose a microphone or speaker: the last one, else the setting, else Windows. One
    that is not connected is passed over."""
    if remembered in devices.names:
        return Choice(remembered or "", Reason.LAST_TIME)
    if setting and remembered is None:
        matches = [name for name in devices.names if setting.lower() in name.lower()]
        if len(matches) == 1:
            return Choice(matches[0], Reason.SETTING)
    return Choice(devices.default, Reason.WINDOWS)


def choose_app(
    remembered: str | None, setting: str, running: Sequence[App], in_call: set[str]
) -> Choice:
    """Choose the app: the last one, else the setting, else an open call app. The last one
    counts even when it is closed, because it joins when it opens."""
    if remembered is not None:
        reason = Reason.LAST_TIME if remembered else Reason.EVERYTHING
        return Choice(remembered, reason)
    if setting:
        wanted = setting.lower().removesuffix(".exe")
        names = [app.name for app in running if wanted in app.name.lower()]
        return Choice(names[0] if names else setting, Reason.SETTING)
    if open_app := find_call_app(running, in_call):
        return Choice(open_app, Reason.CALL_APP)
    return Choice("", Reason.EVERYTHING)


def apps_to_offer(remembered: str | None, setting: str, using: set[str]) -> set[str]:
    """Which of the apps that use a microphone are worth an offer to take notes: only the
    chosen one. Without a choice, or with every sound chosen, any known call app."""
    if remembered:
        return {name for name in using if name.lower() == remembered.lower()}
    if remembered is None and setting:
        wanted = setting.lower().removesuffix(".exe")
        return {name for name in using if wanted in name.lower()}
    return {name for name in using if name.lower() in CALL_APPS}


def find_call_app(running: Sequence[App], in_call: set[str]) -> str:
    """Find an open call app, the one that uses a microphone first. "" if there is none."""
    names = [app.name for app in running if app.name.lower() in CALL_APPS]
    return next((name for name in names if name in in_call), names[0] if names else "")
