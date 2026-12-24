"""Build the notes page: one HTML file that works offline and needs no server."""

from collections.abc import Iterable
from datetime import datetime
from html import escape
from pathlib import Path
from string import Template

from callnotes.models import ActionItem, CallNotes, Speaker, Utterance
from callnotes.report import format_notes, format_time

TEMPLATE = Path(__file__).with_name("page.html")


def build_page(title: str, notes: CallNotes, lines: Iterable[Utterance]) -> str:
    """Fill the template. The reader's own tasks come first, as they matter most.

    All call text is escaped, so words spoken on a call can never run as code.
    """
    mine = [item for item in notes.action_items if _is_mine(item)]
    others = [item for item in notes.action_items if not _is_mine(item)]
    return Template(TEMPLATE.read_text(encoding="utf-8")).substitute(
        title=escape(title),
        heading=escape(_heading(title)),
        my_tasks=_list(_task(item, show_owner=False) for item in mine),
        other_tasks=_list(_task(item, show_owner=True) for item in others),
        decisions=_list(map(escape, notes.decisions)),
        open_questions=_list(map(escape, notes.open_questions)),
        summary=escape(notes.summary),
        key_points=_list(map(escape, notes.key_points)),
        transcript="".join(map(_transcript_line, lines)),
        plain=escape(format_notes(title, notes)),
    )


def _is_mine(item: ActionItem) -> bool:
    """Whether the reader has to do this task."""
    return item.owner.strip().lower() == Speaker.ME.lower()


def _heading(title: str) -> str:
    """Turn a call's folder name into a readable date, or keep a name that is not one."""
    try:
        started = datetime.strptime(title, "%Y-%m-%d_%H%M%S")
    except ValueError:
        return title
    return f"Call on {started:%A}, {started.day} {started:%B %Y} at {started:%H:%M}"


def _task(item: ActionItem, *, show_owner: bool) -> str:
    """Write one task, with who does it when that is not the reader."""
    owner = f"<b>{escape(item.owner)}:</b> " if show_owner else ""
    due = f' <span class="due">due {escape(item.deadline)}</span>' if item.deadline else ""
    return f"{owner}{escape(item.task)}{due}"


def _list(items: Iterable[str]) -> str:
    """Write a list of ready-made HTML items, or "None" so an empty section is clear."""
    body = "".join(f"<li>{item}</li>" for item in items)
    return f"<ul>{body}</ul>" if body else '<p class="none">None</p>'


def _transcript_line(line: Utterance) -> str:
    """Write one transcript line as time, speaker and text."""
    return (
        f'<div class="line {line.speaker.lower()}"><time>{format_time(line.start)}</time>'
        f"<b>{line.speaker}</b><span>{escape(line.text)}</span></div>"
    )
