"""Read what a language model replied. Models ignore the schema they are given, so this is
where a reply becomes text, lists and quotes that the rest can trust."""

from typing import Any

from callnotes import llm
from callnotes.models import CallNotesError, Lines, Note, Quote, quote_from

Item = dict[str, Any]


class BadReply(CallNotesError):
    """The model did not reply in the form it was asked for."""


def read_lists(reply: str, *names: str) -> dict[str, list[Any]]:
    """Return the lists of a reply. One may be missing, but not all of them."""
    try:
        data = llm.extract_json(reply)
    except ValueError as e:
        raise BadReply("The summary model did not reply with valid JSON.") from e
    if not any(name in data for name in names) or not all(
        isinstance(data.get(name, []), list) for name in names
    ):
        raise BadReply("The summary model did not reply in the form it was asked for.")
    return {name: data.get(name, []) for name in names}


def items(values: list[Any]) -> list[Item]:
    """Return the objects in a list. One bad item must not cost the others."""
    return [value for value in values if isinstance(value, dict)]


def text_of(item: Item, name: str) -> str:
    """Return a field as clean text, or "" if it is missing."""
    value = item.get(name)
    return " ".join(str(value).split()) if value is not None else ""


def quote_of(item: Item, lines: Lines) -> Quote | None:
    """Find an item's words in the line it names. None means they are not there."""
    number = text_of(item, "line").strip("[]")
    if not number.isdecimal() or not 1 <= int(number) <= len(lines):
        return None
    return quote_from(lines[int(number) - 1], text_of(item, "quote"))


def same_words(note: Note) -> tuple[str, str]:
    """Return what two notes share when one repeats the other."""
    return note.content.kind, note.content.text.casefold().rstrip(".?!")
