"""The only code that reads or writes pages.

page.json is the page. The text files next to it are written from it and never read back,
except for calls from before page.json, which have nothing else.
"""

import json
import os
import wave
from collections.abc import Callable, Iterator, Sequence
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from enum import Enum, auto
from pathlib import Path
from typing import Any, TypeVar

from callnotes import wav
from callnotes.config import Settings
from callnotes.models import (
    BlockId,
    CallInfo,
    CallNotesError,
    Content,
    Decision,
    Lines,
    Note,
    NoteId,
    Page,
    PageId,
    Point,
    Question,
    Quote,
    Speaker,
    Task,
    TextBlock,
    Utterance,
    make_task,
)
from callnotes.recycle import recycle
from callnotes.storage import CALLS, PAGES, Call

T = TypeVar("T")

FORMAT_VERSION = 2  # version 1 was note.json, before there were pages
TRANSCRIPT_VERSION = 1
TRANSCRIPT_HEADING = "\n## Transcript\n"
OLD_SUMMARY = BlockId("summary")  # the summary of a note.json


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
    """All pages in DATA_DIR: calls, and pages without a call."""

    def __init__(self, settings: Settings) -> None:
        """Use the data folder from the settings. Nothing is created until a page is saved."""
        self._calls = settings.data_dir / CALLS
        self._pages = settings.data_dir / PAGES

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
            info = _describe(folder)
            if info and all(word in _searchable(folder, info) for word in words):
                found.append(info)
        return found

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
        return _read_page(folder, path)

    def load_text(self, page: PageId) -> str:
        """Read the notes of an older call that has only text files."""
        folder = self.folder(page)
        for path in (folder.notes, folder.transcript):
            if path.exists():
                text = path.read_text(encoding="utf-8")
                return text.partition(TRANSCRIPT_HEADING)[0].strip()
        raise CallNotesError(f"{page} has no notes.")

    def save(self, page: Page) -> Page:
        """Save a page and return it with its new revision. The one before goes to history.

        A page that was changed elsewhere since it was loaded is not overwritten.
        """
        folder = self._folder_for(page)
        current = _current(folder)
        saved = _read_page(folder, current).revision if current else 0
        if page.revision != saved:
            raise CallNotesError(f"{page.id} was changed somewhere else. Open it again.")
        folder.folder.mkdir(parents=True, exist_ok=True)
        if current:
            folder.history.mkdir(exist_ok=True)
            # Copied, not moved, so a crash here never leaves a call without its page.
            _write(folder.history / f"{saved:04}.json", current.read_text(encoding="utf-8"))
        page = replace(page, revision=saved + 1)
        _write_json(folder.page_data, _page_to_data(page))
        folder.note.unlink(missing_ok=True)  # it is in history now
        return page

    def undo(self, page: PageId) -> Page:
        """Go back to the version before. The revision still counts up, so that nobody who
        has the undone version open can save it."""
        folder = self.folder(page)
        now = self.load(page)
        earlier = _history(folder)
        if not earlier:
            raise CallNotesError("There is nothing to undo.")
        restored = replace(_read_page(folder, earlier[-1]), revision=now.revision + 1)
        _write_json(folder.page_data, _page_to_data(restored))
        folder.note.unlink(missing_ok=True)
        earlier[-1].unlink()
        return restored

    def delete(self, page: PageId) -> None:
        """Move a page, with its recording, to the Windows recycle bin."""
        folder = self.folder(page).folder
        if not folder.is_dir():
            raise CallNotesError(f"There is no page called {page}.")
        recycle(folder)

    def load_lines(self, page: PageId) -> Lines:
        """Read what was said, or nothing if only text was kept."""
        path = self.folder(page).transcript_data
        if not path.exists():
            return ()
        return _read(path, lambda data: tuple(map(_line, data["lines"])))

    def save_lines(self, page: PageId, lines: Lines) -> None:
        """Save every spoken line with its exact start time in seconds."""
        _write_json(
            self.folder(page).transcript_data,
            {"version": TRANSCRIPT_VERSION, "lines": [asdict(line) for line in lines]},
        )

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


def call_info(folder: Call, app: str = "") -> CallInfo:
    """Describe a recording from its folder name and the length of its audio."""
    return CallInfo(app, folder.started, max(_seconds(folder.audio(s)) for s in Speaker))


def _seconds(path: Path) -> float:
    """Return the length of a recording, or 0 if it is missing or was cut off."""
    try:
        with wave.open(str(path), "rb") as reader:
            return reader.getnframes() / wav.SAMPLE_RATE
    except (OSError, EOFError, wave.Error):
        return 0.0


def _describe(folder: Call) -> PageInfo | None:
    """Find out what a folder holds. None means that it is not a page at all."""
    name = PageId(folder.name)
    if current := _current(folder):
        try:
            return PageInfo(name, Kind.PAGE, _read_page(folder, current))
        except CallNotesError:
            return PageInfo(name, Kind.DAMAGED)
    if folder.notes.exists():
        return PageInfo(name, Kind.TEXT)
    if any(path.exists() for path in (*map(folder.audio, Speaker), folder.transcript)):
        return PageInfo(name, Kind.UNFINISHED)
    return None


def _searchable(folder: Call, info: PageInfo) -> str:
    """Collect all text of a page in lower case."""
    parts: list[str] = [info.id]
    if info.page:
        parts += [info.page.title, info.page.them]
        parts += [note.content.text for note in info.page.notes]
        parts += [block.text for block in info.page.blocks]
    elif folder.notes.exists():
        parts.append(folder.notes.read_text(encoding="utf-8", errors="replace"))
    if folder.transcript.exists():
        parts.append(folder.transcript.read_text(encoding="utf-8", errors="replace"))
    return "\n".join(parts).casefold()


def _current(folder: Call) -> Path | None:
    """Return the file with the current page, in the new or the old format."""
    return next((path for path in (folder.page_data, folder.note) if path.exists()), None)


def _history(folder: Call) -> list[Path]:
    """List the earlier versions, oldest first."""
    return sorted(folder.history.glob("*.json"))


def _read(path: Path, convert: Callable[[Any], T]) -> T:
    """Read a data file, and turn anything unexpected in it into one clear error."""
    try:
        return convert(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise CallNotesError(f"Cannot read {path}: {e!r}") from e


def _read_page(folder: Call, path: Path) -> Page:
    """Read a page in either format."""

    def convert(data: Any) -> Page:
        """Choose the format by its version number."""
        match data["version"]:
            case 1:
                return _page_from_note(folder, data)
            case 2:
                return _page_from_data(folder, data)
            case newer:
                raise ValueError(f"version {newer} is newer than this app")

    return _read(path, convert)


def _page_to_data(page: Page) -> dict[str, Any]:
    """Write a page as JSON data. _page_from_data reads it back."""
    data = asdict(page)
    if page.call and page.call.started:
        data["call"]["started"] = page.call.started.isoformat()
    for item, note in zip(data["notes"], page.notes, strict=True):
        item["content"] = {"kind": note.content.kind} | item["content"]
    return {"version": FORMAT_VERSION} | data


def _page_from_data(folder: Call, data: dict[str, Any]) -> Page:
    """Read what _page_to_data wrote."""
    call = data["call"]
    started = call and call["started"]
    return Page(
        id=PageId(folder.name),
        title=data["title"],
        title_is_mine=data["title_is_mine"],
        them=data["them"],
        call=CallInfo(
            call["app"], datetime.fromisoformat(started) if started else None, call["seconds"]
        )
        if call
        else None,
        notes=tuple(_note(item) for item in data["notes"]),
        blocks=tuple(TextBlock(BlockId(b["id"]), b["text"]) for b in data["blocks"]),
        revision=int(data["revision"]),
    )


def _note(item: dict[str, Any]) -> Note:
    """Read one note."""
    quotes = (Quote(q["at"], Speaker(q["speaker"]), q["text"]) for q in item["quotes"])
    return Note(NoteId(item["id"]), _content(item["content"]), tuple(quotes), item["is_mine"])


def _content(item: dict[str, Any]) -> Content:
    """Read what a note says."""
    match item["kind"]:
        case Task.kind:
            return Task(
                item["text"],
                Speaker(item["owner"]),
                item["deadline"],
                item["earlier_deadline"],
                item["done"],
            )
        case Decision.kind:
            return Decision(item["text"])
        case Question.kind:
            return Question(item["text"], item["is_answered"])
        case Point.kind:
            return Point(item["text"])
        case unknown:
            raise ValueError(f"unknown kind of note {unknown}")


def _page_from_note(folder: Call, data: dict[str, Any]) -> Page:
    """Read note.json from before pages. Its summary becomes a block of text."""
    contents: list[Content] = [
        *(
            make_task(item["owner"], item["task"], item["deadline"])
            for item in data["action_items"]
        ),
        *map(Decision, data["decisions"]),
        *map(Question, data["open_questions"]),
        *map(Point, data["key_points"]),
    ]
    summary = data["summary"]
    return Page(
        id=PageId(folder.name),
        call=call_info(folder),
        notes=tuple(Note(NoteId(f"i{n}"), content) for n, content in enumerate(contents, 1)),
        blocks=(TextBlock(OLD_SUMMARY, summary),) if summary else (),
        revision=int(data["revision"]),
    )


def _line(item: dict[str, Any]) -> Utterance:
    """Read one spoken line."""
    return Utterance(float(item["start"]), Speaker(item["speaker"]), item["text"])


def _write_json(path: Path, data: dict[str, Any]) -> None:
    """Write data as JSON."""
    _write(path, json.dumps(data, ensure_ascii=False, indent=2))


def _write(path: Path, text: str) -> None:
    """Write a whole file or nothing, so a crash never leaves half a file."""
    draft = path.with_suffix(".tmp")
    draft.write_text(text, encoding="utf-8")
    os.replace(draft, path)
