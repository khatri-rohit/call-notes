"""The data that flows through the app: spoken lines go in, call notes come out."""

from dataclasses import dataclass
from enum import StrEnum


class CallNotesError(Exception):
    """A problem worth explaining to the user in one sentence, without a traceback."""


class Speaker(StrEnum):
    """Which side of the call a line came from. One recording exists per side."""

    ME = "Me"
    THEM = "Them"


@dataclass(frozen=True, order=True)
class Utterance:
    """One spoken line. Field order matters: sorting puts lines in time order."""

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
