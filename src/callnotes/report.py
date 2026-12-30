"""Format times, transcripts and pages as text."""

from collections.abc import Iterable
from dataclasses import replace
from typing import assert_never

from callnotes.models import (
    Block,
    CallNotesError,
    ChartBlock,
    Content,
    Decision,
    DiagramBlock,
    Lines,
    Mode,
    Note,
    Notes,
    Page,
    Point,
    Question,
    Speaker,
    TableBlock,
    Task,
    TextBlock,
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
    """Name a page: by its title, else by when the call was or its first titled block, else by
    its folder."""
    block = next((block.title for block in page.blocks if block.title), "")
    return page.title or when(page) or block or page.id


def when(page: Page) -> str:
    """Say when a call was and in which app, or "" if that is not known."""
    if not page.call or not page.call.started:
        return ""
    started = page.call.started
    app = f" in {page.call.app}" if page.call.app else ""
    kind = "Call" if page.mode is Mode.WORK else "Lesson"
    return f"{kind} on {started:%A}, {started.day} {started:%B %Y} at {started:%H:%M}{app}"


def headings(mode: Mode, them: str) -> list[str]:
    """List the headings of a page, in their order. The window puts the first two, which are
    about what to do, on the left."""
    other = them.lower() if them == Speaker.THEM else them
    if mode is Mode.PERSONAL:  # the last two only appear on a page that came from Work
        return ["To learn", "Still unclear", "Key ideas", f"For {other}", "Decided"]
    return ["For me", f"For {other}", "Decided", "Still open", "Good to know"]


def heading_of(content: Content, mode: Mode, them: str) -> str:
    """Say under which heading a note belongs. An answered question has none on the page."""
    if mode is Mode.PERSONAL:
        return _learning_heading(content, them)
    mine, theirs, decided, still_open, point = headings(mode, them)
    match content:
        case Task(owner=owner):
            return mine if owner is Speaker.ME else theirs
        case Decision():
            return decided
        case Question(is_answered=is_answered):
            return "Answered" if is_answered else still_open
        case Point():
            return point
        case _:
            assert_never(content)


def fit_heading(content: Content, name: str, mode: Mode, them: str) -> Content:
    """Return a note as it belongs under another heading: a point under "Decided" becomes a
    decision. Only a task has a deadline, so that is lost when it becomes something else."""
    task = content if isinstance(content, Task) else Task(content.text, Speaker.ME)
    kinds: tuple[Content, ...] = (
        content,
        replace(task, owner=Speaker.ME),
        replace(task, owner=Speaker.THEM),
        Decision(content.text),
        Question(content.text),
        Point(content.text),
    )
    for kind in kinds:
        if heading_of(kind, mode, them) == name:
            return kind
    raise CallNotesError("This heading is not on the page.")


def _learning_heading(content: Content, them: str) -> str:
    """Say under which heading a note about something learned belongs."""
    to_learn, unclear, idea, theirs, decided = headings(Mode.PERSONAL, them)
    match content:
        case Task(owner=owner):
            return to_learn if owner is Speaker.ME else theirs
        case Question(is_answered=is_answered):
            return "Answered" if is_answered else unclear
        case Point():
            return idea
        case Decision():
            return decided
        case _:
            assert_never(content)


def grouped_notes(page: Page) -> list[tuple[str, list[Note]]]:
    """Sort the notes under their headings, your own tasks first. Empty groups and
    answered questions are left out."""
    groups: dict[str, list[Note]] = {name: [] for name in headings(page.mode, page.them)}
    for note in page.notes:
        name = heading_of(note.content, page.mode, page.them)
        if name in groups:
            groups[name].append(note)
    return [(name, notes) for name, notes in groups.items() if notes]


def pass_summary(before: Notes, after: Notes) -> str:
    """Say what the full recording changed, or blank if nothing did."""
    known = {note.id: note.content for note in before}
    added = sum(1 for note in after if note.id not in known)
    corrected = sum(1 for note in after if note.id in known and known[note.id] != note.content)
    left_out = len(known.keys() - {note.id for note in after})
    parts = []
    if added:
        parts.append(f"added {added} note" + ("s" if added != 1 else ""))
    if corrected:
        parts.append(f"corrected {corrected}")
    if left_out:
        parts.append(f"joined or left out {left_out}")
    if len(parts) > 2:
        parts = [f"{parts[0]}, {parts[1]}", parts[2]]
    return f"The full recording {' and '.join(parts)}." if parts else ""


def format_changes(before: Notes, page: Page) -> list[str]:
    """Write one line for each note of the page that is new or different."""
    known = {note.id: note.content for note in before}
    lines = []
    for note in page.notes:
        content = note.content
        if known.get(note.id) == content:
            continue
        line = f"{heading_of(content, page.mode, page.them)}: {_format_note(note)}"
        if isinstance(content, Task) and content.earlier_deadline:
            line += f", was {content.earlier_deadline}"
        lines.append(line)
    return lines


def opening(page: Page) -> list[tuple[str, bool]]:
    """Say the result of a page in one or two sentences, without the model.

    Returns pieces of text, each with whether the highlighter marks it.
    """
    contents = [note.content for note in page.notes]
    if not contents:
        return []
    # Only a page that came from Work has decisions, and those are still its result.
    if page.mode is Mode.PERSONAL and not any(isinstance(c, Decision) for c in contents):
        return _learning_opening(contents)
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


def _learning_opening(contents: list[Content]) -> list[tuple[str, bool]]:
    """Say what was learned and what comes next. A page that only holds a topic to learn says
    that already."""
    ideas = sum(isinstance(c, Point) for c in contents)
    unclear = sum(isinstance(c, Question) and not c.is_answered for c in contents)
    if not ideas and not unclear:
        return []
    pieces: list[tuple[str, bool]] = []
    if ideas:
        pieces.append(("1 key idea. " if ideas == 1 else f"{ideas} key ideas. ", False))
    task = next(
        (c for c in contents if isinstance(c, Task) and c.owner is Speaker.ME and not c.done),
        None,
    )
    if task:
        pieces += [("Next: ", False), (_lower_first(task.text.rstrip(".")), True), (".", False)]
    if unclear:
        things = "1 thing is" if unclear == 1 else f"{unclear} things are"
        pieces.append((f" {things} still unclear.", False))
    return pieces


def format_notes(page: Page) -> str:
    """Write a page as Markdown, without the transcript."""
    parts = [f"# {heading(page)}"]
    if page.title and when(page):
        parts.append(when(page))
    parts.append("".join(text for text, _ in opening(page)))
    for name, notes in grouped_notes(page):
        parts.append(f"## {name}\n" + "\n".join(f"- {_format_note(note)}" for note in notes))
    parts += [block_text(block) for block in page.blocks]
    return "\n\n".join(part for part in parts if part) + "\n"


def block_text(block: Block) -> str:
    """Write a block as Markdown."""
    title = f"## {block.title}\n" if block.title else ""
    match block:
        case TextBlock(text=text):
            return title + text
        case TableBlock(columns=columns, rows=rows):
            table = [columns, ("---",) * len(columns), *rows]
            cells = ([cell.replace("|", "\\|") for cell in row] for row in table)
            return title + "\n".join(f"| {' | '.join(row)} |" for row in cells)
        case DiagramBlock(nodes=nodes, edges=edges):
            labels = {node.id: node.label for node in nodes}
            joined = {end for edge in edges for end in (edge.source, edge.target)}
            arrows = [
                f"- {labels[e.source]} -> {labels[e.target]}"
                + (f" ({e.label})" if e.label else "")
                for e in edges
            ]
            alone = [f"- {node.label}" for node in nodes if node.id not in joined]
            return title + "\n".join(arrows + alone)
        case ChartBlock(points=points, unit=unit):
            values = (f"- {p.label}: {p.value:g} {unit}".rstrip() for p in points)
            return title + "\n".join(values)
        case _:
            assert_never(block)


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
