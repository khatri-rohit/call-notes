"""What the user can do to a page without the model. Each function returns a changed page.

A note that the user touched is theirs, so the model may not change it any more.
"""

from collections.abc import Callable, Iterable
from dataclasses import replace

from callnotes.models import (
    Block,
    BlockId,
    CallNotesError,
    Content,
    DiagramBlock,
    Edge,
    Node,
    Note,
    NoteEdits,
    NoteId,
    Notes,
    Page,
    Point,
    Quote,
    Speaker,
    Task,
    TextBlock,
    Utterance,
)


def rename(page: Page, title: str) -> Page:
    """Give the page another title. A blank one lets the app choose again."""
    title = title.strip()
    return replace(page, title=title or page.title, title_is_mine=bool(title))


def rename_other(page: Page, name: str) -> Page:
    """Name the other person, everywhere on the page."""
    return replace(page, them=name.strip() or Speaker.THEM.value)


def tick(page: Page, note: NoteId, done: bool) -> Page:
    """Mark a task as done, or not."""

    def change(content: Content) -> Content:
        """Only a task can be done."""
        return replace(content, done=done) if isinstance(content, Task) else content

    return _change_note(page, note, change)


def rewrite(page: Page, note: NoteId, text: str) -> Page:
    """Correct what a note says. A blank text removes the note."""
    text = " ".join(text.split())
    if not text:
        return remove_note(page, note)
    return _change_note(page, note, lambda content: replace(content, text=text))


def set_deadline(page: Page, note: NoteId, deadline: str) -> Page:
    """Correct the deadline of a task."""

    def change(content: Content) -> Content:
        """Only a task has one. The user's correction is no change of plan."""
        if not isinstance(content, Task):
            return content
        return replace(content, deadline=deadline.strip(), earlier_deadline="")

    return _change_note(page, note, change)


def add_note(page: Page, text: str) -> Page:
    """Add a note that the user typed during a call."""
    new = Note(next_note_id(n.id for n in page.notes), Point(text.strip()), is_mine=True)
    return replace(page, notes=(*page.notes, new))


def add_task(page: Page, text: str) -> Page:
    """Add something to do, or to learn, that the user typed."""
    task = Task(text.strip(), Speaker.ME)
    new = Note(next_note_id(n.id for n in page.notes), task, is_mine=True)
    return replace(page, notes=(*page.notes, new))


def edit_notes(page: Page, edits: NoteEdits) -> Page:
    """Carry out what the user asked for. These notes are the user's from then on. A note that
    was changed or removed while the model was thinking stays as it is now."""
    now = {note.id: note for note in page.notes}
    for old, content in edits.changed:
        note = now.get(old.id)
        if note and note.content == old.content:
            now[old.id] = replace(note, content=content, is_mine=True)
    for old in edits.removed:
        note = now.get(old.id)
        if note and note.content == old.content:
            del now[old.id]
    used = [note.id for note in page.notes]
    for content in edits.added:
        new = Note(next_note_id(used), content, is_mine=True)
        used.append(new.id)
        now[new.id] = new
    notes = tuple(now.values())
    if notes == page.notes:
        raise CallNotesError("These notes changed meanwhile. Ask again.")
    return replace(page, notes=notes)


def mark_line(page: Page, line: Utterance) -> Page:
    """Keep this spoken line as a note of the user's. No model is needed."""
    quote = Quote(line.start, line.speaker, line.text)
    new = Note(next_note_id(n.id for n in page.notes), Point(line.text), (quote,), True)
    return replace(page, notes=(*page.notes, new))


def take_model_notes(now: Notes, sent: Notes, made: Notes) -> Notes:
    """Join what the model made of the sent notes with the page as it is now.

    A sent note keeps its id, and what the user did to it meanwhile wins. A new note whose id
    the user's own new note took meanwhile gets a free one, so neither is lost. A sent note
    that the user removed meanwhile stays removed.
    """
    mine = {note.id: note for note in now if note.is_mine}
    known = {note.id for note in sent}
    there = {note.id for note in now}
    taken = [note.id for note in (*now, *made)]
    kept: list[Note] = []
    for note in made:
        if note.id in known:
            if note.id in there:
                kept.append(mine.pop(note.id, note))
        elif note.id in mine:
            new_id = next_note_id(taken)
            taken.append(new_id)
            kept.append(replace(note, id=new_id))
        else:
            kept.append(note)
    return (*kept, *mine.values())


def next_note_id(used: Iterable[NoteId]) -> NoteId:
    """Return a note id that none of these notes has."""
    return NoteId(f"i{_next_number(used, 'i')}")


def remove_note(page: Page, note: NoteId) -> Page:
    """Take a note off the page."""
    return replace(page, notes=tuple(n for n in page.notes if n.id != note))


def move_note(
    page: Page, note: NoteId, before: NoteId | None, change: Callable[[Content], Content]
) -> Page:
    """Put a note before another one, or at the end, and let change() fit it to its new
    heading. The note is the user's from then on, so the full pass keeps its place."""
    moved = next((n for n in page.notes if n.id == note), None)
    if moved is None:
        raise CallNotesError("This note is no longer on the page.")
    if before == note:
        return page
    placed = replace(moved, content=change(moved.content), is_mine=True)
    others = [n for n in page.notes if n.id != note]
    at = next((i for i, n in enumerate(others) if n.id == before), len(others))
    return replace(page, notes=(*others[:at], placed, *others[at:]))


def move_block(page: Page, block: BlockId, before: BlockId | None) -> Page:
    """Put a block before another one, or at the end."""
    moved = find_block(page, block)
    if before == block:
        return page
    others = [b for b in page.blocks if b.id != block]
    at = next((i for i, b in enumerate(others) if b.id == before), len(others))
    return replace(page, blocks=(*others[:at], moved, *others[at:]))


def new_block_id(page: Page) -> BlockId:
    """Return an id that no block of this page has."""
    return BlockId(f"b{_next_number((b.id for b in page.blocks), 'b')}")


def add_block(page: Page, block: Block) -> Page:
    """Put a block at the end of the page."""
    return replace(page, blocks=(*page.blocks, block))


def find_block(page: Page, block: BlockId) -> Block:
    """Return a block, or fail if it is gone."""
    for candidate in page.blocks:
        if candidate.id == block:
            return candidate
    raise CallNotesError("This part is no longer on the page.")


def replace_block(page: Page, block: Block) -> Page:
    """Put a changed block where the old one was."""
    find_block(page, block.id)
    return replace(page, blocks=tuple(block if b.id == block.id else b for b in page.blocks))


def put_block(page: Page, block: Block, *, is_new: bool) -> Page:
    """Add a new block, with an id of its own, or put a changed one in its place."""
    if is_new:
        return add_block(page, replace(block, id=new_block_id(page)))
    return replace_block(page, block)


def remove_block(page: Page, block: BlockId) -> Page:
    """Take a block off the page."""
    return replace(page, blocks=tuple(b for b in page.blocks if b.id != block))


def write_text(page: Page, block: BlockId, text: str) -> Page:
    """Correct a block of text."""
    old = find_block(page, block)
    if not isinstance(old, TextBlock):
        raise CallNotesError("Only text can be written directly.")
    return replace_block(page, replace(old, text=text.strip()))


def rename_node(page: Page, block: BlockId, node: str, label: str) -> Page:
    """Write something else in a box."""
    label = " ".join(label.split())
    return _change_node(page, block, node, lambda n: replace(n, label=label or n.label))


def move_node(page: Page, block: BlockId, node: str, x: float, y: float) -> Page:
    """Remember how far a box was dragged from its place."""
    return _change_node(page, block, node, lambda n: replace(n, moved_x=x, moved_y=y))


def remove_node(page: Page, block: BlockId, node: str) -> Page:
    """Remove a box and join what came before it to what came after it."""
    old = _diagram(page, block)
    into = [e for e in old.edges if e.target == node and e.source != node]
    out = [e for e in old.edges if e.source == node and e.target != node]
    edges = [e for e in old.edges if node not in (e.source, e.target)]
    for before in into:
        for after in out:
            ends = (before.source, after.target)
            if ends[0] != ends[1] and ends not in [(e.source, e.target) for e in edges]:
                edges.append(Edge(*ends, before.label or after.label))
    nodes = tuple(n for n in old.nodes if n.id != node)
    if not nodes:
        return remove_block(page, block)
    return replace_block(page, replace(old, nodes=nodes, edges=tuple(edges)))


def _next_number(used: Iterable[str], prefix: str) -> int:
    """Return the number after the highest one used with this prefix."""
    numbers = (
        int(name[len(prefix) :])
        for name in used
        if name.startswith(prefix) and name[len(prefix) :].isdecimal()
    )
    return max(numbers, default=0) + 1


def _change_note(page: Page, note: NoteId, change: Callable[[Content], Content]) -> Page:
    """Change one note and make it the user's. It stays the same if nothing changes."""
    notes = []
    for old in page.notes:
        content = change(old.content) if old.id == note else old.content
        is_changed = content != old.content
        notes.append(replace(old, content=content, is_mine=True) if is_changed else old)
    return replace(page, notes=tuple(notes))


def _diagram(page: Page, block: BlockId) -> DiagramBlock:
    """Return a block that must be a diagram."""
    found = find_block(page, block)
    if not isinstance(found, DiagramBlock):
        raise CallNotesError("This part is not a diagram.")
    return found


def _change_node(page: Page, block: BlockId, node: str, change: Callable[[Node], Node]) -> Page:
    """Change one box of a diagram."""
    old = _diagram(page, block)
    nodes = tuple(change(n) if n.id == node else n for n in old.nodes)
    return replace_block(page, replace(old, nodes=nodes))
