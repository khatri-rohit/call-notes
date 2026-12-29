"""Tests for the second look at notes, with fixed replies instead of a model."""

import json
from pathlib import Path
from typing import Any

import pytest

from callnotes import llm
from callnotes.config import Settings, load_settings
from callnotes.models import (
    Note,
    NoteId,
    Notes,
    Point,
    Question,
    Quote,
    Speaker,
    Task,
    Utterance,
)
from callnotes.replies import BadReply
from callnotes.review import check_notes, tidy_notes

ME, THEM = Speaker.ME, Speaker.THEM
LINES = [
    Utterance(0.0, ME, "It keeps the extra columns, I think."),
    Utterance(5.0, THEM, "No, the extra columns are deleted."),
]
SAID = Quote(0.0, ME, "keeps the extra columns")
KEPT = Note(NoteId("i1"), Point("Columns are kept"), (SAID,))
WRONG = {"id": "i1", "verdict": "opposite", "text": "Extra columns are deleted", "line": 2}
PROOF = {"quote": "the extra columns are deleted"}


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Settings with a temporary data folder."""
    return load_settings(tmp_path, {"CALLNOTES_DATA_DIR": str(tmp_path)})


def replies(monkeypatch: pytest.MonkeyPatch, *answers: Any) -> list[dict[str, Any]]:
    """Answer with these, one after another. Returns the requests."""
    left, sent = list(answers), list[dict[str, Any]]()

    def ask(_: Any, _prompt: str, text: str, *_rest: Any, **_kw: Any) -> str:
        """Take the next answer."""
        sent.append(json.loads(text))
        answer = left.pop(0)
        return answer if isinstance(answer, str) else json.dumps(answer)

    monkeypatch.setattr(llm, "ask", ask)
    return sent


def test_a_note_that_says_the_opposite_is_corrected_with_its_proof(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The model is asked twice, and the new note marks the words that prove it."""
    sent = replies(monkeypatch, *[{"checks": [WRONG | PROOF]}] * 2)
    (note,) = check_notes(settings, (KEPT,), LINES)
    assert note.id == "i1" and note.content == Point("Extra columns are deleted")
    assert note.quotes == (Quote(5.0, THEM, "the extra columns are deleted"),)
    assert len(sent) == 2 and sent[0]["lines"][1].startswith("[2] Them: No")


@pytest.mark.parametrize(
    "answers",
    [
        [{"checks": [WRONG | {"quote": "words nobody said"}]}],
        [{"checks": [WRONG | PROOF | {"verdict": "unclear"}]}],
        [{"checks": [WRONG | PROOF | {"line": 9}]}],
        [{"checks": [WRONG | PROOF]}, {"checks": [WRONG | PROOF | {"verdict": "same"}]}],
    ],
)
def test_a_note_stays_when_the_model_is_not_sure(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, answers: list[Any]
) -> None:
    """Changing a right note is worse than keeping a doubtful one."""
    replies(monkeypatch, *answers)
    assert check_notes(settings, (KEPT,), LINES) == (KEPT,)


@pytest.mark.parametrize("answer", ["Sorry.", {"checks": None}, {"notes": []}])
def test_a_reply_that_cannot_be_used_is_one_clear_error(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, answer: Any
) -> None:
    """The callers then keep the notes as they were."""
    replies(monkeypatch, answer)
    with pytest.raises(BadReply):
        check_notes(settings, (KEPT,), LINES)


def test_what_the_user_wrote_is_never_checked(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nor is a note without words, since there is nothing to compare it with, nor a task."""
    sent = replies(monkeypatch)
    mine = Note(NoteId("i1"), Point("Mine"), KEPT.quotes, is_mine=True)
    task = Note(NoteId("i3"), Task("Fix it", ME), KEPT.quotes)
    notes = (mine, Note(NoteId("i2"), Point("No words")), task)
    assert check_notes(settings, notes, LINES) == notes and not sent


def point(number: int, text: str, **more: Any) -> Note:
    """A point with one quote of its own."""
    return Note(NoteId(f"i{number}"), Point(text), (Quote(number, ME, "x"),), **more)


def test_points_are_joined_and_their_words_kept(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A task, a decision or a note of the user is never joined or left out."""
    task = Note(NoteId("i4"), Task("Send it", ME))
    mine = point(5, "Mine", is_mine=True)
    asked = Note(NoteId("i6"), Question("Is it kept?"))
    notes: Notes = (point(1, "Lock is new"), point(2, "Lock lasts 3 h"), task, mine, asked)
    joined = [{"ids": ["i1", "i2", "i4", "i5"], "text": "New lock lasts 3 h"}]
    replies(monkeypatch, {"joined": joined, "dropped": ["i4", "i5", "i6", "i99"]})
    first, *others = tidy_notes(settings, notes)
    assert first.id == "i1" and first.content == Point("New lock lasts 3 h")
    assert [quote.at for quote in first.quotes] == [1, 2]
    assert others == [task, mine]


def test_a_joined_note_does_not_grow_without_end(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The list is tidied many times during a call."""
    twice = Note(NoteId("i1"), Point("Joined"), (Quote(1, ME, "x"), Quote(2, ME, "y")))
    notes = (twice, point(3, "Another"), point(4, "One more"))
    joined = [{"ids": ["i1", "i3"], "text": "All"}, {"ids": ["i3", "i4"], "text": "long " * 40}]
    replies(monkeypatch, {"joined": joined, "dropped": []})
    assert tidy_notes(settings, notes) == notes


def test_a_corrected_note_does_not_repeat_another(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The right note can be there already, next to the guess."""
    replies(monkeypatch, *[{"checks": [WRONG | PROOF]}] * 2)
    right = Note(NoteId("i2"), Point("Extra columns are deleted."))
    assert check_notes(settings, (KEPT, right), LINES) == (right,)


def test_strange_values_in_a_reply_change_nothing(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A model can put anything into a list."""
    notes = (point(1, "One"), point(2, "Two"))
    joined = [{"ids": 5, "text": "x"}, {"ids": [{}, None], "text": "x"}, "i1"]
    replies(monkeypatch, {"joined": joined, "dropped": [{}, 7, None]})
    assert tidy_notes(settings, notes) == notes
