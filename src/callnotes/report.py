"""Format times, transcripts and pages as text."""

from collections.abc import Iterable

from callnotes.models import (
    Decision,
    Lines,
    Note,
    Page,
    Point,
    Question,
    Speaker,
    Task,
    Utterance,
)

# Deadlines that already say when, so "by" in front of them would be wrong.
TIME_WORDS = ("after", "as", "at", "before", "by", "during", "in", "on", "within")


def format_time(seconds: float) -> str:
    """Format seconds as mm:ss, or h:mm:ss from one hour on."""
    minutes, secs = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{secs:02}" if hours else f"{minutes:02}:{secs:02}"


def format_transcript(lines: Iterable[Utterance]) -> str:
    """Write one "[time] speaker: text" line per utterance."""
    return "".join(f"[{format_time(u.start)}] {u.speaker}: {u.text}\n" for u in lines)


def heading(page: Page) -> str:
    """Name a page: by its title, else by when the call was, else by its folder."""
    return page.title or when(page) or page.id


def when(page: Page) -> str:
    """Say when a call was and in which app, or "" if that is not known."""
    if not page.call or not page.call.started:
        return ""
    started = page.call.started
    app = f" in {page.call.app}" if page.call.app else ""
    return f"Call on {started:%A}, {started.day} {started:%B %Y} at {started:%H:%M}{app}"


def grouped_notes(page: Page) -> list[tuple[str, list[Note]]]:
    """Sort the notes under their headings, your own tasks first. Empty groups and
    answered questions are left out."""
    groups: dict[str, list[Note]] = {
        "For me": [],
        f"For {page.them.lower() if page.them == Speaker.THEM else page.them}": [],
        "Decided": [],
        "Still open": [],
        "Good to know": [],
    }
    mine, theirs, decided, still_open, points = groups.values()
    for note in page.notes:
        match note.content:
            case Task(owner=owner):
                (mine if owner is Speaker.ME else theirs).append(note)
            case Decision():
                decided.append(note)
            case Question(is_answered=is_answered):
                if not is_answered:
                    still_open.append(note)
            case Point():
                points.append(note)
    return [(name, notes) for name, notes in groups.items() if notes]


def opening(page: Page) -> list[tuple[str, bool]]:
    """Say the result of a page in one or two sentences, without the model.

    Returns pieces of text, each with whether the highlighter marks it.
    """
    contents = [note.content for note in page.notes]
    if not contents:
        return []
    pieces: list[tuple[str, bool]] = []
    decision = next((c for c in contents if isinstance(c, Decision)), None)
    if decision:
        pieces += [(decision.text.rstrip("."), True), (". ", False)]
    task = next(
        (c for c in contents if isinstance(c, Task) and c.owner is Speaker.ME and not c.done),
        None,
    )
    if task:
        pieces.append((f"Your next step is to {_lower_first(task.text.rstrip('.'))}", False))
        if task.deadline:
            has_time_word = task.deadline.lower().startswith(tuple(f"{w} " for w in TIME_WORDS))
            pieces += [(" " if has_time_word else " by ", False), (task.deadline, True)]
        pieces.append((".", False))
    else:
        pieces.append(("You have nothing left to do.", False))
    count = sum(isinstance(c, Question) and not c.is_answered for c in contents)
    if count:
        questions = "1 question is" if count == 1 else f"{count} questions are"
        pieces.append((f" {questions} still open.", False))
    return pieces


def format_notes(page: Page) -> str:
    """Write a page as Markdown, without the transcript."""
    parts = [f"# {heading(page)}"]
    if page.title and when(page):
        parts.append(when(page))
    parts.append("".join(text for text, _ in opening(page)))
    parts += [block.text for block in page.blocks]
    for name, notes in grouped_notes(page):
        parts.append(f"## {name}\n" + "\n".join(f"- {_format_note(note)}" for note in notes))
    return "\n\n".join(part for part in parts if part) + "\n"


def format_report(page: Page, lines: Lines) -> str:
    """Write the contents of notes.md: the page and the transcript."""
    return f"{format_notes(page)}\n## Transcript\n```\n{format_transcript(lines)}```\n"


def _format_note(note: Note) -> str:
    """Write one note, with the deadline of a task and whether it is done."""
    content = note.content
    if not isinstance(content, Task):
        return content.text
    extra = [content.deadline] if content.deadline else []
    extra += ["done"] if content.done else []
    return f"{content.text} ({', '.join(extra)})" if extra else content.text


def _lower_first(text: str) -> str:
    """Start with a small letter, unless the first word is an abbreviation."""
    return text[:1].lower() + text[1:] if text[1:2].islower() else text
