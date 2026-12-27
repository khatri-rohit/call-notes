"""The data types that the other modules pass to each other."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import ClassVar, NewType


class CallNotesError(Exception):
    """A known problem whose message is shown to the user."""


class Speaker(StrEnum):
    """One side of the call. Each side has its own recording."""

    ME = "Me"
    THEM = "Them"


@dataclass(frozen=True, order=True)
class Utterance:
    """One spoken line. Sorting uses the field order, so lines sort by start time."""

    start: float
    speaker: Speaker
    text: str


PageId = NewType("PageId", str)
NoteId = NewType("NoteId", str)
BlockId = NewType("BlockId", str)


@dataclass(frozen=True)
class Quote:
    """Exact words from the transcript. Built only by quote_from(), which checks them, or
    read back from a saved page."""

    at: float  # start of the line in seconds, because line numbers change
    speaker: Speaker
    text: str


@dataclass(frozen=True)
class Task:
    """Something a person agreed to do."""

    kind: ClassVar[str] = "task"
    text: str
    owner: Speaker
    deadline: str = ""
    earlier_deadline: str = ""  # shown struck out during the call
    done: bool = False


@dataclass(frozen=True)
class Decision:
    """Something both sides agreed on."""

    kind: ClassVar[str] = "decision"
    text: str


@dataclass(frozen=True)
class Question:
    """Something that was asked. It stays open until somebody answers it."""

    kind: ClassVar[str] = "question"
    text: str
    is_answered: bool = False


@dataclass(frozen=True)
class Point:
    """Another fact worth remembering."""

    kind: ClassVar[str] = "point"
    text: str


Content = Task | Decision | Question | Point


@dataclass(frozen=True)
class Note:
    """One note on a page, with the words that prove it."""

    id: NoteId
    content: Content
    quotes: tuple[Quote, ...] = ()  # two when a plan changed, none when nothing was found
    is_mine: bool = False  # you edited, ticked or added it, so the model may not touch it


@dataclass(frozen=True)
class TextBlock:
    """A piece of text on a page."""

    id: BlockId
    text: str


# Tables, diagrams and charts join in phase 3.
Block = TextBlock


@dataclass(frozen=True)
class CallInfo:
    """What was recorded. A part that is not known is blank, None or 0."""

    app: str
    started: datetime | None
    seconds: float


@dataclass(frozen=True)
class Page:
    """Notes and blocks, from a call or from an idea."""

    id: PageId
    title: str = ""  # blank until the full pass or the user names it
    title_is_mine: bool = False
    them: str = Speaker.THEM.value  # the other person's name
    call: CallInfo | None = None  # None for a page without a call
    notes: tuple[Note, ...] = ()
    blocks: tuple[Block, ...] = ()
    revision: int = 0  # 0 until it is saved


Lines = Sequence[Utterance]
Notes = tuple[Note, ...]

# Models often write a curly quotation mark as a straight one. Same length, so positions match.
_STRAIGHT = str.maketrans("\u2018\u2019\u201c\u201d", "''\"\"")


def quote_from(line: Utterance, words: str) -> Quote | None:
    """Find these exact words in a line, and return them as the line has them.

    Capitals, spacing and the final full stop may differ. None means that they were not
    said there, so they must not be shown as a quote.
    """
    wanted = words.translate(_STRAIGHT).strip(' \n"').rstrip(" .,!?\u0964").split()
    if not wanted:
        return None
    pattern = r"(?<!\w)" + r"\s+".join(map(re.escape, wanted)) + r"(?!\w)"
    found = re.search(pattern, line.text.translate(_STRAIGHT), re.IGNORECASE)
    if not found:
        return None
    return Quote(line.start, line.speaker, line.text[found.start() : found.end()])


def make_task(owner: str, text: str, deadline: str) -> Task:
    """Build a task from an owner in free text. A name other than "Me" or "Them" is the
    other side, and is kept in the text."""
    name = owner.strip()
    if name.lower() == Speaker.ME.lower():
        return Task(text, Speaker.ME, deadline)
    is_known = name.lower() in ("", Speaker.THEM.lower())
    return Task(text if is_known else f"{name}: {text}", Speaker.THEM, deadline)
