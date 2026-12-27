"""Tests for the page types. All speech is made up."""

import pytest

from callnotes.models import Quote, Speaker, Task, Utterance, make_task, quote_from

LINE = Utterance(4.5, Speaker.THEM, "Yes, the 27th of January works. It\u2019s  settled then.")


@pytest.mark.parametrize(
    ("words", "found"),
    [
        ("the 27th of January works", "the 27th of January works"),
        ("yes, The 27th of January works.", "Yes, the 27th of January works"),
        ("It's settled then", "It\u2019s  settled then"),
        ('"settled then."', "settled then"),
    ],
)
def test_quote_is_returned_as_it_was_said(words: str, found: str) -> None:
    """The highlighter marks these characters, so they must come from the line itself."""
    assert quote_from(LINE, words) == Quote(4.5, Speaker.THEM, found)
    assert found in LINE.text


@pytest.mark.parametrize(
    "words", ["", ".", "the 27 January works", "27th January", "7th of January", "sett"]
)
def test_words_that_were_not_said_are_no_quote(words: str) -> None:
    """Changed, joined or cut off words would mark the wrong thing."""
    assert quote_from(LINE, words) is None


def test_quote_works_in_hindi() -> None:
    """Hindi ends sentences with its own sign, and its vowel signs are not letters."""
    line = Utterance(0, Speaker.ME, "\u0920\u0940\u0915 \u0939\u0948\u0964")
    quote = quote_from(line, line.text)
    assert quote and quote.text == line.text[:-1]


@pytest.mark.parametrize(
    ("owner", "task"),
    [
        ("me", Task("send it", Speaker.ME)),
        ("Them", Task("send it", Speaker.THEM)),
        ("", Task("send it", Speaker.THEM)),
        ("Asha", Task("Asha: send it", Speaker.THEM)),
    ],
)
def test_task_belongs_to_one_side_and_keeps_a_name(owner: str, task: Task) -> None:
    """Only two sides exist, but a spoken name must not get lost."""
    assert make_task(owner, "send it", "") == task
