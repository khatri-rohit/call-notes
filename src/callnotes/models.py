"""The data types that the other modules pass to each other."""

from dataclasses import dataclass
from enum import StrEnum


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


@dataclass(frozen=True)
class ActionItem:
    """Something a person agreed or was asked to do."""

    owner: str
    task: str
    deadline: str


@dataclass(frozen=True)
class CallNotes:
    """The finished summary of a call."""

    summary: str
    key_points: list[str]
    decisions: list[str]
    action_items: list[ActionItem]
    open_questions: list[str]
