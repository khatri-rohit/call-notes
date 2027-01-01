"""What Python tells the window: the answers to its questions, and the events in between.

These types and those of models.py are the only description of that data. `mypy` checks that
Python keeps to them, and typescript.py writes the same types for the window.
"""

from collections.abc import Sequence
from dataclasses import dataclass, fields, is_dataclass
from typing import Any, ClassVar, Literal

from callnotes.choices import Place
from callnotes.home import HomeList
from callnotes.models import (
    Block,
    BlockId,
    Change,
    Content,
    Flow,
    Mode,
    NoteId,
    PageId,
    Quote,
    Speaker,
    Utterance,
)

Data = dict[str, Any]


# --- pages


@dataclass(frozen=True)
class NoteView:
    """One note, and the heading it belongs under."""

    id: NoteId
    group: str
    content: Content
    quotes: tuple[Quote, ...]


@dataclass(frozen=True)
class NotesPage:
    """A page with notes and blocks. Most of a call's parts are blank on a page without one."""

    state: ClassVar[str] = "page"
    id: PageId
    mode: Mode
    heading: str
    title: str
    when: str
    length: str
    them: str
    app: str
    is_call: bool
    is_live: bool
    is_improving: bool
    has_audio: bool
    can_undo: bool
    can_redo: bool
    unheard: str
    headings: Sequence[str]
    opening: Sequence[tuple[str, bool]]
    notes: Sequence[NoteView]
    blocks: Sequence[Block]
    lines: Sequence[Utterance]
    changes: Sequence[Change]


@dataclass(frozen=True)
class OtherPage:
    """A page that can only be read, or not even that."""

    state: Literal["text", "unfinished", "damaged"]
    id: PageId
    heading: str
    text: str
    has_audio: bool
    is_improving: bool


AnyPage = NotesPage | OtherPage


@dataclass(frozen=True)
class RunningWork:
    """Something that runs now: a call, a request on one page or on several, or a full pass."""

    id: PageId
    kind: Literal["call", "request", "question", "improving"]
    heading: str
    text: str
    mode: Mode
    block: BlockId | None = None  # what a request changes: this block,
    groups: Sequence[str] = ()  # or the notes under these headings


# --- answers


@dataclass(frozen=True)
class Done:
    """It worked, and there is nothing more to say."""


@dataclass(frozen=True)
class ModeAnswer:
    """The mode that the window shows."""

    mode: Mode


@dataclass(frozen=True)
class PageAnswer:
    """The page as it is now."""

    page: AnyPage


@dataclass(frozen=True)
class StartPage:
    """What can be recorded, what is chosen, and the one thing to know about it."""

    app: str
    apps: Sequence[str]
    speaker: str
    speakers: Sequence[str]
    default_speaker: str
    follows_speaker: bool
    microphone: str
    microphones: Sequence[str]
    default_microphone: str
    follows_microphone: bool
    ready: str
    is_problem: bool
    is_cloud: bool


@dataclass(frozen=True)
class ListedPage:
    """One line in the list of pages."""

    id: PageId
    day: str
    heading: str
    about: str
    is_pinned: bool


@dataclass(frozen=True)
class Pages:
    """The list of pages: pins, and then the newest first, unless the user moved them."""

    pages: Sequence[ListedPage]


@dataclass(frozen=True)
class Hit:
    """One sentence or note that a search found."""

    page: PageId
    text: str
    day: str


@dataclass(frozen=True)
class SearchResult:
    """What a search found, and the pages it was found on."""

    hits: Sequence[Hit]
    pages: Sequence[ListedPage]


@dataclass(frozen=True)
class ListedTask:
    """One open task, and the page it is on. Its key names it in the list."""

    key: str
    page: PageId
    note: NoteId
    text: str
    deadline: str
    heading: str
    day: str
    is_pinned: bool


@dataclass(frozen=True)
class OpenTasks:
    """Open tasks from every page, and how many older ones are left out."""

    mine: Sequence[ListedTask]
    theirs: Sequence[ListedTask]
    older: int


@dataclass(frozen=True)
class Work:
    """Everything that runs now."""

    work: Sequence[RunningWork]


@dataclass(frozen=True)
class Asked:
    """A question about several pages is asked. Its answer will be the page with this name."""

    id: PageId


@dataclass(frozen=True)
class Arranged:
    """Something in this list of the home page was moved, pinned or let go."""

    list: HomeList


@dataclass(frozen=True)
class NotchPlace:
    """Where the line floats in the window."""

    place: Place


@dataclass(frozen=True)
class RunningCall:
    """A call that is recorded now."""

    app: str
    seconds: float


@dataclass(frozen=True)
class InCallState:
    """The running call and its page."""

    call: RunningCall
    page: AnyPage


@dataclass(frozen=True)
class NoCallState:
    """Nothing is recorded."""

    call: None = None


@dataclass(frozen=True)
class Spoken:
    """The text for the line, or "" if nothing was heard."""

    text: str


@dataclass(frozen=True)
class SettingsPage:
    """The settings that the window shows. The API key itself never leaves Python."""

    needs_setup: bool
    locked: Sequence[str]
    in_call: bool
    your_name: str
    summary_language: str
    vocabulary: str
    summary_provider: str
    summary_url: str
    summary_model: str
    has_api_key: bool
    is_cloud: bool
    language: str
    speech_device: str
    keep_audio: str
    data_dir: str
    speech_ready: bool


@dataclass(frozen=True)
class SavedSettings:
    """The settings after a change, and from when it counts."""

    applied: Literal["now", "next"]
    settings: SettingsPage


@dataclass(frozen=True)
class ModelTest:
    """Whether the notes model answers, in one sentence."""

    text: str


# --- events


@dataclass(frozen=True)
class LineEvent:
    """Something was said."""

    type: ClassVar[str] = "line"
    line: Utterance


@dataclass(frozen=True)
class HearingEvent:
    """The words so far of somebody who is still speaking."""

    type: ClassVar[str] = "hearing"
    speaker: Speaker
    text: str


@dataclass(frozen=True)
class NotesEvent:
    """The notes of the running call changed."""

    type: ClassVar[str] = "notes"
    new: Sequence[NoteId]
    page: AnyPage


@dataclass(frozen=True)
class StatusEvent:
    """Whether lines and notes keep up. The reason is blank when they do."""

    type: ClassVar[str] = "status"
    lines: Flow
    notes: Flow
    reason: str


@dataclass(frozen=True)
class TroubleEvent:
    """A problem with the recording. A blank text means that it is solved."""

    type: ClassVar[str] = "trouble"
    text: str
    is_lasting: bool


@dataclass(frozen=True)
class SwitchedEvent:
    """Something else is recorded from now on."""

    type: ClassVar[str] = "switched"
    text: str


@dataclass(frozen=True)
class StageEvent:
    """What the running call is waiting for."""

    type: ClassVar[str] = "stage"
    text: str


@dataclass(frozen=True)
class CallEvent:
    """A call began or ended. The window asks for call_state to see which."""

    type: ClassVar[str] = "call"
    problem: str


@dataclass(frozen=True)
class AskedEvent:
    """A request was carried out. The answer about several pages is a new page."""

    type: ClassVar[str] = "asked"
    id: PageId
    is_question: bool
    changed: BlockId | None
    notes: Sequence[NoteId]  # new or changed by the request
    page: AnyPage


@dataclass(frozen=True)
class AskFailedEvent:
    """A request could not be carried out."""

    type: ClassVar[str] = "ask_failed"
    id: PageId
    is_question: bool
    heading: str
    error: str


@dataclass(frozen=True)
class WorkEvent:
    """Something began or ended."""

    type: ClassVar[str] = "work"
    work: Sequence[RunningWork]


@dataclass(frozen=True)
class ProgressEvent:
    """How far the full pass of a call is."""

    type: ClassVar[str] = "progress"
    id: PageId
    text: str


@dataclass(frozen=True)
class ImprovedEvent:
    """The full pass of a call ended. The page is None if it was deleted meanwhile, or
    is in the other mode."""

    type: ClassVar[str] = "improved"
    id: PageId
    problem: str
    summary: str
    changed: Sequence[NoteId]
    page: AnyPage | None


@dataclass(frozen=True)
class ProblemEvent:
    """Something went wrong that nobody asked for."""

    type: ClassVar[str] = "problem"
    text: str


Event = (
    LineEvent
    | HearingEvent
    | NotesEvent
    | StatusEvent
    | TroubleEvent
    | SwitchedEvent
    | StageEvent
    | CallEvent
    | AskedEvent
    | AskFailedEvent
    | WorkEvent
    | ProgressEvent
    | ImprovedEvent
    | ProblemEvent
)


# The class attributes that tell the variants of a type apart.
VARIANT_NAMES = ("kind", "state", "type")


def variant(cls: type) -> dict[str, str]:
    """Return what tells this type apart from the others in its union, such as its kind."""
    own = vars(cls).keys() - {field.name for field in fields(cls)}
    return {name: getattr(cls, name) for name in VARIANT_NAMES if name in own}


def to_data(value: Any) -> Any:
    """Turn an answer or event into plain data, which travels to the window as JSON."""
    if is_dataclass(value):
        parts = {field.name: to_data(getattr(value, field.name)) for field in fields(value)}
        return variant(type(value)) | parts
    if isinstance(value, list | tuple):
        return [to_data(item) for item in value]
    return value
