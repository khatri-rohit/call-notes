"""The user's own order and pins for the lists on the home page, one file for each mode.

A list holds things from many pages, so no page can say where they stand. This only remembers
keys. What is gone is forgotten at the next change, and what is new stands right below the pins,
where it is seen.
"""

import json
import threading
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Any, TypeVar

from callnotes.config import Settings
from callnotes.models import CallNotesError, OpenTask
from callnotes.storage import write_remembered

FILE = "home.json"
_LOCK = threading.Lock()  # the window can ask for two changes at once

T = TypeVar("T")


class HomeList(StrEnum):
    """A list on the home page."""

    MINE = "mine"  # your tasks, or what you want to learn
    THEIRS = "theirs"
    PAGES = "pages"


@dataclass(frozen=True)
class Arrangement:
    """The keys of one list from top to bottom. Pins always stand above the rest, because
    there is no way to write down anything else."""

    pinned: tuple[str, ...] = ()
    rest: tuple[str, ...] = ()


Home = dict[HomeList, Arrangement]


def task_key(task: OpenTask) -> str:
    """Name a task in a list. Its own id is only unique on its page."""
    return f"{task.page} {task.note}"


def arrange(keys: Iterable[str], saved: Arrangement) -> Arrangement:
    """Put what is there now in the saved order. New keys keep theirs, right below the pins."""
    there = dict.fromkeys(keys)
    pinned = tuple(key for key in saved.pinned if key in there)
    placed = tuple(key for key in saved.rest if key in there)
    known = {*pinned, *placed}
    return Arrangement(pinned, (*(key for key in there if key not in known), *placed))


def sort(
    items: Sequence[T], key_of: Callable[[T], str], saved: Arrangement
) -> list[tuple[T, bool]]:
    """Return the items from top to bottom, each with whether it is pinned."""
    by_key = {key_of(item): item for item in items}
    shown = arrange(by_key, saved)
    return [
        *((by_key[key], True) for key in shown.pinned),
        *((by_key[key], False) for key in shown.rest),
    ]


def move(shown: Arrangement, key: str, before: str | None) -> Arrangement:
    """Put a key before another one, or at the end. It never crosses the line between pins
    and the rest, and stops there instead."""
    _check(shown, key)
    if key == before:
        return shown
    is_pinned = key in shown.pinned
    others = [other for other in (shown.pinned if is_pinned else shown.rest) if other != key]
    if before in others:
        at = others.index(before)
    else:
        at = 0 if before in shown.pinned else len(others)
    moved = (*others[:at], key, *others[at:])
    return Arrangement(moved, shown.rest) if is_pinned else Arrangement(shown.pinned, moved)


def pin(shown: Arrangement, key: str, is_pinned: bool) -> Arrangement:
    """Put a key below the other pins, or take its pin away and put it right below them."""
    _check(shown, key)
    if is_pinned == (key in shown.pinned):
        return shown
    pinned = tuple(other for other in shown.pinned if other != key)
    rest = tuple(other for other in shown.rest if other != key)
    return Arrangement((*pinned, key), rest) if is_pinned else Arrangement(pinned, (key, *rest))


def load(settings: Settings) -> Home:
    """Read the saved order of every list. Without a usable file, nothing was arranged."""
    return _read(settings)[0]


def change(
    settings: Settings,
    name: HomeList,
    keys: Iterable[str],
    edit: Callable[[Arrangement], Arrangement],
) -> None:
    """Change the order of one list, which holds these keys, and keep the one before."""
    with _LOCK:
        now = load(settings)
        shown = arrange(keys, now[name])
        new = edit(shown)
        if new != shown:
            _write(settings, now | {name: new}, now)


def undo(settings: Settings) -> None:
    """Take back the last change. Doing it twice brings the change back."""
    with _LOCK:
        now, before = _read(settings)
        if before is None:
            raise CallNotesError("There is nothing to undo.")
        _write(settings, before, now)


def _check(shown: Arrangement, key: str) -> None:
    """Fail if the key is gone, such as a task that was ticked on its page."""
    if key not in shown.pinned and key not in shown.rest:
        raise CallNotesError("This is no longer in the list.")


def _read(settings: Settings) -> tuple[Home, Home | None]:
    """Read the lists as they are now, and as they were before the last change."""
    try:
        data = json.loads((settings.mode_dir / FILE).read_text(encoding="utf-8"))
        return _home(data["now"]), _home(data["before"])
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return _home({}), None


def _home(data: dict[str, Any]) -> Home:
    """Read every list. One that was never arranged is empty."""
    nothing: dict[str, list[str]] = {"pinned": [], "rest": []}
    lists = {name: data.get(name, nothing) for name in HomeList}
    return {
        name: Arrangement(tuple(map(str, item["pinned"])), tuple(map(str, item["rest"])))
        for name, item in lists.items()
    }


def _write(settings: Settings, now: Home, before: Home) -> None:
    """Save both versions."""
    data = {
        "now": {name: asdict(item) for name, item in now.items()},
        "before": {name: asdict(item) for name, item in before.items()},
    }
    write_remembered(settings.mode_dir / FILE, json.dumps(data))
