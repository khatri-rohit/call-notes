"""Saves and loads pages. This is the only code that changes page.json.

The codec turns a page into JSON and back. The text files next to page.json are written
from it and never read back, except for calls from before page.json.
"""

import json
import re
import shutil
import threading
from collections.abc import Callable, Iterator, Sequence
from dataclasses import asdict, dataclass, replace
from enum import Enum, auto
from pathlib import Path
from typing import Any, TypeVar

from callnotes.codec import page_from_data, page_to_data
from callnotes.config import Settings
from callnotes.models import (
    CallNotesError,
    Change,
    Found,
    Lines,
    OpenTask,
    Page,
    PageId,
    Speaker,
    Task,
    Utterance,
)
from callnotes.recycle import recycle
from callnotes.report import block_text, heading
from callnotes.storage import CALLS, PAGES, Call, write_atomic

T = TypeVar("T")
_PAGE_LOCK = threading.RLock()
_TRANSCRIPT_LOCK = threading.Lock()  # lines and changes come from different threads
_COPY_LOCK = threading.Lock()  # its own, because a long recording must not hold up a call
_UNFINISHED_COPY = "unfinished-copy"  # beside calls and pages, so it is never listed

TRANSCRIPT_VERSION = 1
TRANSCRIPT_HEADING = "\n## Transcript\n"


class Kind(Enum):
    """What a folder holds, which decides how it can be opened."""

    PAGE = auto()  # a page, also when it still has to be read from note.json
    TEXT = auto()  # an older call with only text files, which can be read but not changed
    UNFINISHED = auto()  # a recording without notes
    DAMAGED = auto()  # a page that cannot be read


@dataclass(frozen=True)
class PageInfo:
    """One line in the list of pages. The page is there only if its kind is PAGE."""

    id: PageId
    kind: Kind
    page: Page | None = None


class Store:
    """All pages of one mode: calls, and pages without a call."""

    def __init__(self, settings: Settings) -> None:
        """Use the data folder from the settings. Nothing is created until a page is saved."""
        self._mode = settings.mode
        self._root = settings.mode_dir
        self._calls = settings.mode_dir / CALLS
        self._pages = settings.mode_dir / PAGES

    def folder(self, page: PageId) -> Call:
        """Give the paths of a page's files. The folder may not exist."""
        if Path(page).name != page or page in ("", ".", ".."):
            raise CallNotesError(f"'{page}' is not the name of a page.")
        own = self._pages / page
        return Call(own if own.is_dir() else self._calls / page)

    def list(self, search: str = "") -> Sequence[PageInfo]:
        """List the pages, newest first. With a search, only those that contain every word
        in their title, notes or conversation."""
        words = search.casefold().split()
        found = []
        for folder in self._folders():
            info = self._describe(folder)
            if info and all(word in _searchable(folder, info) for word in words):
                found.append(info)
        return found

    def hits(self, search: str) -> Sequence[Found]:
        """Every place a search matches, newest page first."""
        words = search.casefold().split()
        if not words:
            return ()
        found: list[Found] = []
        for info in self.list(search):
            found.extend(_hits(self.folder(info.id), info, words))
        return found

    def closest(self, request: str, limit: int) -> Sequence[Page]:
        """The pages that a question is most likely about, newest first among equals. A word
        that few pages contain says more than one that is everywhere."""
        words = set(re.findall(r"\w{3,}", request.casefold()))
        found = [
            (info.page, _searchable(self.folder(info.id), info))
            for info in self.list()
            if info.page and (info.page.notes or info.page.blocks)
        ]
        spread = {word: sum(word in text for _, text in found) for word in words}

        def fit(text: str) -> float:
            """How well a page fits the words of the request."""
            return sum(1 / spread[word] for word in words if word in text)

        ranked = sorted(found, key=lambda item: fit(item[1]), reverse=True)
        return [page for page, _ in ranked[:limit]]

    def open_tasks(self) -> Sequence[OpenTask]:
        """Tasks that are not done, newest page first."""
        tasks: list[OpenTask] = []
        for info in self.list():
            if info.page is None:
                continue
            for note in info.page.notes:
                if isinstance(note.content, Task) and not note.content.done:
                    tasks.append(
                        OpenTask(
                            info.id,
                            note.id,
                            note.content.text,
                            note.content.deadline,
                            heading(info.page),
                            note.content.owner,
                        )
                    )
        return tasks

    def needing_pass(self) -> Sequence[PageId]:
        """Calls whose notes still come from the live pass, so they need the full recording."""
        return tuple(
            info.id
            for info in self.list()
            if info.page and info.page.call and not info.page.call.is_final
        )

    def info(self, page: PageId) -> PageInfo:
        """Say what one page holds."""
        info = self._describe(self.folder(page))
        if info is None:
            raise CallNotesError("This page no longer exists.")
        return info

    def find(self, name: str = "") -> PageInfo:
        """Find a page by its name, else by words in it. Without a name, take the newest
        one that has notes."""
        everything = self.list()
        if not name:
            readable = [i for i in everything if i.kind in (Kind.PAGE, Kind.TEXT)]
            if not readable:
                raise CallNotesError("There are no notes yet.")
            return readable[0]
        for info in everything:
            if info.id == name:
                return info
        matches = self.list(name)
        if not matches:
            raise CallNotesError(f"No page is called '{name}' or contains it.")
        if len(matches) > 1:
            names = "\n".join(f"  {info.id}" for info in matches)
            raise CallNotesError(f"Several pages contain '{name}'. Choose one:\n{names}")
        return matches[0]

    def has_page(self, page: PageId) -> bool:
        """Whether there is a page to load, in the new or the old format."""
        return _current(self.folder(page)) is not None

    def load(self, page: PageId) -> Page:
        """Read a page. One from before page.json has no quotes."""
        folder = self.folder(page)
        path = _current(folder)
        if path is None:
            raise CallNotesError(f"{page} has no page yet. Make one with 'process {page}'.")
        return self._read_page(folder, path)

    def load_text(self, page: PageId) -> str:
        """Read the notes of an older call that has only text files."""
        folder = self.folder(page)
        for path in (folder.notes, folder.transcript):
            if path.exists():
                text = path.read_text(encoding="utf-8")
                return text.partition(TRANSCRIPT_HEADING)[0].strip()
        raise CallNotesError(f"{page} has no notes.")

    def save(self, page: Page, *, keep_history: bool = True) -> Page:
        """Save a page and return it with its new revision. The one before goes to history,
        except during a call, where nobody wants to undo every small change.

        A page that was changed elsewhere since it was loaded is not overwritten.
        """
        folder = self._folder_for(page)
        current = _current(folder)
        saved = self._read_page(folder, current).revision if current else 0
        if page.revision != saved:
            raise CallNotesError(f"{page.id} was changed somewhere else. Open it again.")
        folder.folder.mkdir(parents=True, exist_ok=True)
        if current and keep_history:
            folder.history.mkdir(exist_ok=True)
            # Copied, not moved, so a crash here never leaves a call without its page.
            write_atomic(
                folder.history / f"{saved:04}.json", current.read_text(encoding="utf-8")
            )
        page = replace(page, revision=saved + 1, mode=self._mode)
        _write_json(folder.page_data, page_to_data(page))
        folder.note.unlink(missing_ok=True)  # it is in history now
        for path in _versions(folder.undone):  # after another change there is no way forward
            path.unlink()
        return page

    def change(
        self, page: PageId, edit: Callable[[Page], Page], *, keep_history: bool = True
    ) -> Page:
        """Load a page, change it and save it, with nothing of this app in between. A page
        that stays the same is not saved again."""
        with _PAGE_LOCK:
            old = self.load(page)
            new = edit(old)
            return old if new == old else self.save(new, keep_history=keep_history)

    def can_undo(self, page: PageId) -> bool:
        """Whether there is an earlier version."""
        return bool(_versions(self.folder(page).history))

    def can_redo(self, page: PageId) -> bool:
        """Whether a version was undone, and nothing else was changed since."""
        return bool(_versions(self.folder(page).undone))

    def undo(self, page: PageId) -> Page:
        """Go back to the version before."""
        folder = self.folder(page)
        return self._step(page, folder.history, folder.undone, "There is nothing to undo.")

    def redo(self, page: PageId) -> Page:
        """Go forward again to the version that was undone last."""
        folder = self.folder(page)
        return self._step(page, folder.undone, folder.history, "There is nothing to redo.")

    def _step(self, page: PageId, source: Path, target: Path, nothing: str) -> Page:
        """Take the newest version from one folder, and leave the present one in the other.
        The revision still counts up, so that nobody who has the version before open can
        save it, and so that the newest file of a folder is always the next step."""
        with _PAGE_LOCK:
            folder = self.folder(page)
            now = self.load(page)
            versions = _versions(source)
            if not versions:
                raise CallNotesError(nothing)
            restored = replace(self._read_page(folder, versions[-1]), revision=now.revision + 1)
            target.mkdir(exist_ok=True)
            # Kept first, so a crash in between loses no version.
            _write_json(target / f"{now.revision:04}.json", page_to_data(now))
            _write_json(folder.page_data, page_to_data(restored))
            folder.note.unlink(missing_ok=True)
            versions[-1].unlink()
            return restored

    def delete(self, page: PageId) -> None:
        """Move a page, with its recording, to the Windows recycle bin."""
        folder = self.folder(page).folder
        if not folder.is_dir():
            raise CallNotesError(f"There is no page called {page}.")
        recycle(folder)

    def move(self, page: PageId, to: "Store") -> PageId:
        """Take a page to another mode with everything that belongs to it: recording,
        conversation and history. Windows moves the whole folder or nothing."""
        with _PAGE_LOCK, _TRANSCRIPT_LOCK:
            source = self._existing(page)
            name = page if to._is_free(page) else _free_name(page, self, to)
            target = to._place_for(source, name)
            source.rename(target)
            return name

    def copy(self, page: PageId, to: "Store") -> PageId:
        """Make a second page in another mode. Nothing is shared, so changing or deleting one
        never touches the other. Its name is new in both modes, so they are never mixed up."""
        with _COPY_LOCK:
            source = self._existing(page)
            draft = to._root / _UNFINISHED_COPY
            shutil.rmtree(draft, ignore_errors=True)  # of a copy that was cut off
            try:
                shutil.copytree(source, draft)
                name = _free_name(page, self, to)
                draft.rename(to._place_for(source, name))
            finally:
                shutil.rmtree(draft, ignore_errors=True)
            return name

    def _existing(self, page: PageId) -> Path:
        """Return the folder of a page, or fail if it is gone."""
        folder = self.folder(page).folder
        if not folder.is_dir():
            raise CallNotesError("This page no longer exists.")
        return folder

    def _is_free(self, name: PageId) -> bool:
        """Whether no page of this mode has this name."""
        return not any((root / name).exists() for root in (self._calls, self._pages))

    def _place_for(self, source: Path, name: PageId) -> Path:
        """Say where a page from another mode goes: calls to calls, and pages to pages."""
        root = self._calls if source.parent.name == CALLS else self._pages
        root.mkdir(parents=True, exist_ok=True)
        return root / name

    def load_changes(self, page: PageId) -> Sequence[Change]:
        """Read which devices were changed during the call."""
        path = self.folder(page).transcript_data
        if not path.exists():
            return []
        return _read(
            path,
            lambda d: [Change(float(c["at"]), c["text"]) for c in d.get("changes", [])],
        )

    def add_change(self, page: PageId, change: Change) -> None:
        """Note a change of device, so that a change in sound can be explained later."""
        with _TRANSCRIPT_LOCK:
            self._write_transcript(
                page, self.load_lines(page), [*self.load_changes(page), change]
            )

    def load_lines(self, page: PageId) -> Lines:
        """Read what was said, or nothing if only text was kept."""
        path = self.folder(page).transcript_data
        if not path.exists():
            return ()
        return _read(path, lambda data: tuple(map(_line, data["lines"])))

    def save_lines(self, page: PageId, lines: Lines) -> None:
        """Save every spoken line with its exact start time in seconds. Changes stay."""
        with _TRANSCRIPT_LOCK:
            self._write_transcript(page, lines, self.load_changes(page))

    def _write_transcript(self, page: PageId, lines: Lines, changes: Sequence[Change]) -> None:
        """Write everything about a conversation."""
        data: dict[str, Any] = {"version": TRANSCRIPT_VERSION}
        data["lines"] = [asdict(line) for line in lines]
        if changes:
            data["changes"] = [asdict(change) for change in changes]
        _write_json(self.folder(page).transcript_data, data)

    def _folders(self) -> Iterator[Call]:
        """Give every folder that may hold a page, newest first."""
        folders = [f for root in (self._calls, self._pages) for f in root.glob("*")]
        for folder in sorted(folders, key=lambda f: f.name, reverse=True):
            if folder.is_dir():
                yield Call(folder)

    def _folder_for(self, page: Page) -> Call:
        """Choose where a page is saved, which may be a new folder."""
        self.folder(page.id)  # checks the name
        return Call((self._calls if page.call else self._pages) / page.id)

    def _describe(self, folder: Call) -> PageInfo | None:
        """Find out what a folder holds. None means that it is not a page at all."""
        name = PageId(folder.name)
        if current := _current(folder):
            try:
                return PageInfo(name, Kind.PAGE, self._read_page(folder, current))
            except CallNotesError:
                return PageInfo(name, Kind.DAMAGED)
        if folder.notes.exists():
            return PageInfo(name, Kind.TEXT)
        if any(path.exists() for path in (*map(folder.audio, Speaker), folder.transcript)):
            return PageInfo(name, Kind.UNFINISHED)
        return None

    def _read_page(self, folder: Call, path: Path) -> Page:
        """Read a page in either format, and mark it with the mode of this store."""

        def convert(data: Any) -> Page:
            """Choose the format by its version number."""
            return replace(page_from_data(folder, data), mode=self._mode)

        return _read(path, convert)


def _free_name(page: PageId, *stores: Store) -> PageId:
    """Add the first number that makes the name of a page new in all these stores."""
    number = 2
    while not all(store._is_free(PageId(f"{page}-{number}")) for store in stores):
        number += 1
    return PageId(f"{page}-{number}")


def _searchable(folder: Call, info: PageInfo) -> str:
    """Collect titles, notes, blocks and spoken words, not the names of JSON fields."""
    return "\n".join(_texts(folder, info)).casefold()


def _texts(folder: Call, info: PageInfo) -> list[str]:
    """The strings a search may match."""
    parts: list[str] = [info.id]
    if info.page:
        parts += [info.page.title, info.page.them]
        parts += [note.content.text for note in info.page.notes]
        parts += [block_text(block) for block in info.page.blocks]
        if info.page.call:
            parts.append(info.page.call.app)
    elif folder.notes.exists():
        parts.append(folder.notes.read_text(encoding="utf-8", errors="replace"))
    parts += [line.text for line in _lines(folder)]
    if not info.page and folder.transcript.exists() and not folder.transcript_data.exists():
        parts.append(folder.transcript.read_text(encoding="utf-8", errors="replace"))
    return parts


def _lines(folder: Call) -> Lines:
    """Spoken lines if the transcript data is there."""
    path = folder.transcript_data
    if not path.exists():
        return ()
    try:
        return _read(path, lambda data: tuple(map(_line, data["lines"])))
    except CallNotesError:
        return ()


def _hits(folder: Call, info: PageInfo, words: list[str]) -> list[Found]:
    """The matching sentences of one page."""
    found: list[Found] = []
    for line in _lines(folder):
        if all(word in line.text.casefold() for word in words):
            found.append(Found(info.id, line.text, line.start))
    if info.page:
        for note in info.page.notes:
            if all(word in note.content.text.casefold() for word in words):
                at = note.quotes[0].at if note.quotes else None
                found.append(Found(info.id, note.content.text, at))
        if info.page.title and all(word in info.page.title.casefold() for word in words):
            found.append(Found(info.id, info.page.title, None))
    if not found:
        heading = info.page.title if info.page and info.page.title else info.id
        found.append(Found(info.id, heading, None))
    return found


def _current(folder: Call) -> Path | None:
    """Return the file with the current page, in the new or the old format."""
    return next((path for path in (folder.page_data, folder.note) if path.exists()), None)


def _versions(folder: Path) -> list[Path]:
    """List the versions of a page in a folder, oldest first."""
    return sorted(folder.glob("*.json"))


def _read(path: Path, convert: Callable[[Any], T]) -> T:
    """Read a data file, and turn anything unexpected in it into one clear error."""
    try:
        return convert(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise CallNotesError(f"Cannot read {path}: {e!r}") from e


def _line(item: dict[str, Any]) -> Utterance:
    """Read one spoken line."""
    return Utterance(float(item["start"]), Speaker(item["speaker"]), item["text"])


def _write_json(path: Path, data: dict[str, Any]) -> None:
    """Write data as JSON."""
    write_atomic(path, json.dumps(data, ensure_ascii=False, indent=2))
