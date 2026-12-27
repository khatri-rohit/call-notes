"""Tests for judging a model's notes of the made-up call."""

from callnotes import checks
from callnotes.models import (
    Content,
    Decision,
    Note,
    NoteId,
    Notes,
    Question,
    Quote,
    Speaker,
    Task,
)

RIGHT: list[Content] = [
    Task("Send the pricing text", Speaker.ME, "Wednesday", "Tuesday"),
    Task("List search keywords", Speaker.THEM, "Monday"),
    Decision("Launch on 27 January"),
    Question("Who writes the help pages?"),
]


def notes_of(contents: list[Content]) -> Notes:
    """Build notes that each have a quote."""
    quote = Quote(0, Speaker.ME, "x")
    return tuple(Note(NoteId(f"i{n}"), c, (quote,)) for n, c in enumerate(contents))


def failed(notes: Notes) -> list[str]:
    """List the questions that these notes answer wrongly."""
    return [question for question, passed in checks.judge(notes).items() if not passed]


def test_right_notes_pass_and_each_mistake_is_named() -> None:
    """A model that misses the corrected deadline must fail exactly that check."""
    assert failed(notes_of(RIGHT)) == []
    late = Task("Send the pricing text", Speaker.ME, "Tuesday")
    assert failed(notes_of([late, *RIGHT[1:]])) == ["Its corrected deadline is used"]
    answered = Question("Who writes the help pages?", is_answered=True)
    assert failed(notes_of([*RIGHT[:3], answered])) == ["The unanswered question is open"]


def test_note_without_its_words_fails() -> None:
    """The highlighter needs them. No notes at all must not pass either."""
    first, *others = notes_of(RIGHT)
    unmarked = Note(first.id, first.content)
    assert failed((unmarked, *others)) == ["Every note has its exact words"]
    assert "Every note has its exact words" in failed(())
