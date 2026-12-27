"""Build the web page of a call: one HTML file that works offline and needs no server."""

from collections.abc import Iterable
from dataclasses import replace
from html import escape
from pathlib import Path
from string import Template

from callnotes.models import (
    Block,
    Lines,
    Note,
    Page,
    Quote,
    Speaker,
    TableBlock,
    Task,
    TextBlock,
    Utterance,
)
from callnotes.report import (
    block_text,
    format_notes,
    format_time,
    grouped_notes,
    heading,
    opening,
    when,
)

TEMPLATE = Path(__file__).with_name("page.html")


def build_page(page: Page, lines: Lines) -> str:
    """Fill the template. The words behind each note are marked in the conversation.

    All text of people and of the model is escaped, so it is never run as code.
    """
    quotes = [quote for note in page.notes for quote in note.quotes]
    title = heading(page)
    return Template(TEMPLATE.read_text(encoding="utf-8")).substitute(
        title=escape(title),
        when=escape(when(page) if page.title else ""),
        opening="".join(
            _mark(text) if marked else escape(text) for text, marked in opening(page)
        ),
        blocks="".join(_block(block) for block in page.blocks),
        notes="".join(
            f"<section><h2>{escape(name)}</h2><ul>"
            + "".join(_note(note, page, lines) for note in notes)
            + "</ul></section>"
            for name, notes in grouped_notes(page)
        ),
        transcript="".join(_line(line, page, quotes) for line in lines),
        plain=escape(format_notes(page)),
    )


def _block(block: Block) -> str:
    """Write a block. A diagram becomes a list of its arrows, since only the window draws."""
    title = f"<h2>{escape(block.title)}</h2>" if block.title else ""
    if isinstance(block, TableBlock):
        head = "".join(f"<th>{escape(cell)}</th>" for cell in block.columns)
        rows = "".join(
            "<tr>" + "".join(f"<td>{escape(cell)}</td>" for cell in row) + "</tr>"
            for row in block.rows
        )
        return f"{title}<table><tr>{head}</tr>{rows}</table>"
    if isinstance(block, TextBlock):
        return f'{title}<p class="text">{escape(block.text)}</p>'
    lines = block_text(replace(block, title="")).splitlines()
    return f"{title}<ul>{''.join(f'<li>{escape(x[2:])}</li>' for x in lines)}</ul>"


def _note(note: Note, page: Page, lines: Lines) -> str:
    """Write one note, with the lines that prove it behind "Why?"."""
    content = note.content
    due = ""
    if isinstance(content, Task) and content.deadline:
        due = f' <span class="due">{escape(content.deadline)}</span>'
    source = "".join(
        _line(line, page, note.quotes)
        for line in lines
        if any(_is_from(quote, line) for quote in note.quotes)
    )
    why = f"<details><summary>Why?</summary>{source}</details>" if source else ""
    return f"<li>{escape(content.text)}{due}{why}</li>"


def _line(line: Utterance, page: Page, quotes: Iterable[Quote]) -> str:
    """Write one line of the conversation, with the quoted words marked."""
    speaker = line.speaker if line.speaker is Speaker.ME else page.them
    return (
        f'<div class="line"><time>{format_time(line.start)}</time>'
        f"<b>{escape(speaker)}</b><q>{_highlight(line, quotes)}</q></div>"
    )


def _is_from(quote: Quote, line: Utterance) -> bool:
    """Whether a quote was taken from this line."""
    return (quote.at, quote.speaker) == (line.start, line.speaker) and quote.text in line.text


def _highlight(line: Utterance, quotes: Iterable[Quote]) -> str:
    """Mark the quoted words. Quotes that overlap become one mark."""
    text, result, end = line.text, "", 0
    spans = sorted(
        (text.index(quote.text), text.index(quote.text) + len(quote.text))
        for quote in quotes
        if _is_from(quote, line)
    )
    merged: list[tuple[int, int]] = []
    for start, stop in spans:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(stop, merged[-1][1]))
        else:
            merged.append((start, stop))
    for start, stop in merged:
        result += escape(text[end:start]) + _mark(text[start:stop])
        end = stop
    return result + escape(text[end:])


def _mark(text: str) -> str:
    """Highlight a piece of text."""
    return f"<mark>{escape(text)}</mark>"
