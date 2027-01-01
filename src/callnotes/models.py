"""The data types that the other modules pass to each other."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from difflib import SequenceMatcher
from enum import StrEnum
from typing import ClassVar, NewType


class CallNotesError(Exception):
    """A known problem whose message is shown to the user."""


class Mode(StrEnum):
    """A separate place in the app. It decides where pages are and what their notes are for."""

    WORK = "work"
    PERSONAL = "personal"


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


@dataclass(frozen=True)
class Change:
    """Something that changed in the recording, such as another microphone."""

    at: float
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
class NoteEdits:
    """What a request does to the notes of a page. The old notes are as the model saw them."""

    added: tuple[Content, ...] = ()
    changed: tuple[tuple[Note, Content], ...] = ()
    removed: tuple[Note, ...] = ()


@dataclass(frozen=True)
class TextBlock:
    """A piece of text on a page, or a message that is ready to be sent."""

    kind: ClassVar[str] = "text"
    id: BlockId
    text: str
    title: str = ""
    is_message: bool = False


@dataclass(frozen=True)
class TableBlock:
    """A table. Every row has as many cells as there are columns."""

    kind: ClassVar[str] = "table"
    id: BlockId
    title: str
    columns: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]


class NodeKind(StrEnum):
    """What a box in a diagram stands for, which decides its shape."""

    START = "start"
    STEP = "step"
    DECISION = "decision"
    END = "end"
    USER = "user"
    APP = "app"
    SERVICE = "service"
    DATABASE = "database"
    QUEUE = "queue"
    EXTERNAL = "external"


@dataclass(frozen=True)
class Node:
    """One box in a diagram. The user can drag it away from where the app puts it."""

    id: str
    label: str
    kind: NodeKind = NodeKind.STEP
    moved_x: float = 0.0
    moved_y: float = 0.0


@dataclass(frozen=True)
class Edge:
    """An arrow between two boxes, named by their ids."""

    source: str
    target: str
    label: str = ""


@dataclass(frozen=True)
class DiagramBlock:
    """A flowchart or a system diagram. Every arrow joins two boxes that exist."""

    kind: ClassVar[str] = "diagram"
    id: BlockId
    title: str
    nodes: tuple[Node, ...]
    edges: tuple[Edge, ...]


@dataclass(frozen=True)
class ChartPoint:
    """One value in a chart."""

    label: str
    value: float
    is_marked: bool = False


@dataclass(frozen=True)
class ChartBlock:
    """A chart with bars or a line."""

    kind: ClassVar[str] = "chart"
    id: BlockId
    title: str
    is_line: bool
    unit: str
    points: tuple[ChartPoint, ...]


Block = TextBlock | TableBlock | DiagramBlock | ChartBlock


@dataclass(frozen=True)
class CallInfo:
    """What was recorded. A part that is not known is blank, None or 0."""

    app: str
    started: datetime | None
    seconds: float
    is_final: bool = True  # False until the full pass. Older pages count as finished.


class Flow(StrEnum):
    """Whether lines or notes of a call are keeping up."""

    STARTING = "starting"
    WORKING = "working"
    BEHIND = "behind"
    STOPPED = "stopped"


LINES_BEHIND_SECONDS = 10.0
NOTES_BEHIND_SECONDS = 20.0


@dataclass(frozen=True)
class CallStatus:
    """What works now in a call. The window only shows it."""

    lines: Flow
    notes: Flow
    reason: str  # one sentence, blank when everything works


@dataclass(frozen=True)
class OpenTask:
    """A task that is not done, and the page it belongs to. Not saved; read from pages."""

    page: PageId
    note: NoteId
    text: str
    deadline: str
    heading: str
    owner: Speaker


@dataclass(frozen=True)
class Found:
    """One place where a search matched. Not saved."""

    page: PageId
    text: str
    at: float | None  # the moment in the call, or None for a title or note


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
    mode: Mode = Mode.WORK  # set by the store from its folder, and not saved in the page


Lines = Sequence[Utterance]
Notes = tuple[Note, ...]

# Models often write a curly quotation mark as a straight one. Same length, so positions match.
REQUOTE_SECONDS = 20  # a line of the full pass can begin this much earlier
REQUOTE_SHARE = 0.6  # of the words must still be there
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


def requote(quote: Quote, lines: Lines) -> Quote | None:
    """Find a quote again after the call was transcribed anew, which can change a few words
    and move a line by some seconds. None means that it is no longer there."""
    near = [
        line
        for line in lines
        if line.speaker is quote.speaker and -REQUOTE_SECONDS < line.start - quote.at < 10
    ]
    near.sort(key=lambda line: abs(line.start - quote.at))
    for line in near:
        if exact := quote_from(line, quote.text):
            return exact
    wanted = re.findall(r"\w+", quote.text.lower())
    for line in near:
        words = list(re.finditer(r"\w+", line.text))
        spoken = [word.group().lower() for word in words]
        matcher = SequenceMatcher(None, wanted, spoken, autojunk=False)
        blocks = [block for block in matcher.get_matching_blocks() if block.size]
        if sum(block.size for block in blocks) >= REQUOTE_SHARE * len(wanted) > 0:
            first, last = words[blocks[0].b], words[blocks[-1].b + blocks[-1].size - 1]
            text = line.text[first.start() : last.end()]
            if len(text) <= 2 * len(quote.text):
                return Quote(line.start, line.speaker, text)
    return None


def call_status(
    *,
    speech_ready: bool,
    speech_ok: bool,
    notes_ok: bool,
    piece_age: float | None = None,
    line_age: float | None = None,
) -> CallStatus:
    """Compute the status of a call from ages and whether each side can work."""
    if not speech_ready:
        lines, line_reason = Flow.STARTING, "No lines yet. The recording goes on."
    elif not speech_ok:
        lines, line_reason = Flow.STOPPED, "Lines are delayed. The recording goes on."
    elif piece_age is not None and piece_age > LINES_BEHIND_SECONDS:
        lines, line_reason = Flow.BEHIND, "Lines are behind. The recording goes on."
    else:
        lines, line_reason = Flow.WORKING, ""
    if not notes_ok:
        notes, note_reason = (
            Flow.STOPPED,
            "Notes are delayed. The recording and lines go on.",
        )
    elif line_age is not None and line_age > NOTES_BEHIND_SECONDS:
        notes, note_reason = Flow.BEHIND, "Notes are behind. Lines go on."
    else:
        notes, note_reason = Flow.WORKING, ""
    return CallStatus(lines, notes, line_reason or note_reason)


def make_task(owner: str, text: str, deadline: str) -> Task:
    """Build a task from an owner in free text. A name other than "Me" or "Them" is the
    other side, and is kept in the text."""
    name = owner.strip()
    if name.lower() == Speaker.ME.lower():
        return Task(text, Speaker.ME, deadline)
    is_known = name.lower() in ("", Speaker.THEM.lower())
    return Task(text if is_known else f"{name}: {text}", Speaker.THEM, deadline)
