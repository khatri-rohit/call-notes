"""Describe pages and choices in the types that the window shows.

Everything the window displays comes from here, so its code only has to draw.
"""

from collections.abc import Callable, Sequence
from datetime import date, datetime
from typing import Literal

from callnotes import report
from callnotes.apps import App
from callnotes.choices import Choice
from callnotes.contract import (
    AnyPage,
    Hit,
    ListedPage,
    ListedTask,
    NotesPage,
    NoteView,
    OpenTasks,
    OtherPage,
)
from callnotes.home import Arrangement, Home, HomeList, sort, task_key
from callnotes.models import Found, Lines, OpenTask, Page, Speaker
from callnotes.storage import NAME_FORMAT, STAMP_LENGTH, Call, seconds_saved
from callnotes.store import Kind, PageInfo, Store

_OTHER_STATES: dict[Kind, Literal["text", "unfinished", "damaged"]] = {
    Kind.TEXT: "text",
    Kind.UNFINISHED: "unfinished",
    Kind.DAMAGED: "damaged",
}
FEW_WORDS = 5  # fewer in a whole call mean that this side was not really recorded


def page_view(
    store: Store,
    info: PageInfo,
    *,
    is_live: bool = False,
    is_improving: bool = False,
    order: Callable[[Sequence[str]], Sequence[str]] = list,
) -> AnyPage:
    """Describe one page, of any kind, with its conversation. order() sorts its headings."""
    has_audio = has_sound(store.folder(info.id))
    if info.page is None:
        return OtherPage(
            state=_OTHER_STATES[info.kind],
            id=info.id,
            heading=day_and_time(info.id),
            text=store.load_text(info.id) if info.kind is Kind.TEXT else "",
            has_audio=has_audio,
            is_improving=is_improving,
        )
    page, call = info.page, info.page.call
    lines = store.load_lines(page.id)
    return NotesPage(
        id=page.id,
        mode=page.mode,
        heading=report.heading(page),
        title=page.title,
        when=day_and_time(page.id),
        length=report.format_time(call.seconds) if call and call.seconds else "",
        them=page.them,
        app=call.app if call else "",
        is_call=call is not None,
        is_live=is_live,
        is_improving=is_improving,
        has_audio=has_audio,
        can_undo=store.can_undo(page.id),
        can_redo=store.can_redo(page.id),
        unheard="" if is_live else unheard(page, lines),
        headings=order(report.headings(page.mode, page.them)),
        opening=report.opening(page),
        notes=[
            NoteView(
                note.id,
                report.heading_of(note.content, page.mode, page.them),
                note.content,
                note.quotes,
            )
            for note in page.notes
        ],
        blocks=page.blocks,
        lines=lines,
        changes=store.load_changes(page.id),
    )


def has_sound(folder: Call) -> bool:
    """Whether notes can be made from this recording. Files without any sound do not count."""
    files = [folder.audio(speaker) for speaker in Speaker]
    return all(file.exists() for file in files) and any(map(seconds_saved, files))


def unheard(page: Page, lines: Lines) -> str:
    """Say so when a side of a call was silent, which usually means the wrong app or device.
    Without notes, that also explains why there are none."""
    if not page.call:
        return ""
    count = dict.fromkeys(Speaker, 0)
    for line in lines:
        count[line.speaker] += len(line.text.split())
    amount = {side: "Almost nothing" if words else "Nothing" for side, words in count.items()}
    sentences = []
    if count[Speaker.THEM] < FEW_WORDS:
        name = page.call.app or "the other side"
        sentences.append(
            f"{amount[Speaker.THEM]} was heard from {name}. Was that where you heard the call?"
        )
    if count[Speaker.ME] < FEW_WORDS and not page.notes:
        sentences.append(f"{amount[Speaker.ME]} was heard from your microphone.")
    return " ".join(sentences)


TASK_DAYS = 14  # older open tasks hide behind "Show older"


def tasks_view(tasks: Sequence[OpenTask], today: date, home: Home, *, older: bool) -> OpenTasks:
    """Describe open tasks for the start page, in the user's order. A pinned one never hides."""

    def is_old(task: OpenTask) -> bool:
        """Whether a task is from long ago."""
        made = _made(task.page)
        return made is not None and (today - made.date()).days >= TASK_DAYS

    shown: dict[HomeList, list[ListedTask]] = {}
    hidden = 0
    for name, owner in ((HomeList.MINE, Speaker.ME), (HomeList.THEIRS, Speaker.THEM)):
        own = [task for task in tasks if task.owner is owner]
        shown[name] = []
        for task, is_pinned in sort(own, task_key, home[name]):
            if is_old(task) and not older and not is_pinned:
                hidden += 1
                continue
            shown[name].append(
                ListedTask(
                    task_key(task),
                    task.page,
                    task.note,
                    task.text,
                    task.deadline,
                    task.heading,
                    day(task.page, today),
                    is_pinned,
                )
            )
    return OpenTasks(shown[HomeList.MINE], shown[HomeList.THEIRS], hidden)


def hits_view(hits: Sequence[Found], today: date) -> list[Hit]:
    """Describe search matches for the start page."""
    return [Hit(hit.page, hit.text, day(hit.page, today)) for hit in hits]


def list_view(
    pages: Sequence[PageInfo], today: date, saved: Arrangement | None = None
) -> list[ListedPage]:
    """Describe the list of earlier pages, in the user's order if it is given."""
    return [
        ListedPage(info.id, day(info.id, today), _short_heading(info), about(info), is_pinned)
        for info, is_pinned in sort(pages, lambda info: info.id, saved or Arrangement())
    ]


def app_hint(app: Choice, running: Sequence[App], *, is_muted: bool) -> tuple[str, bool]:
    """Say the one thing to know about what is chosen, and whether it is a problem."""
    open_app = next((a for a in running if a.name == app.name), None)
    if is_muted:
        return "Your microphone is muted in Windows.", True
    if not app.name:
        return (
            "Everything on that speaker is recorded. Choose the one you hear the call through.",
            False,
        )
    if open_app is None:
        return f"{app.name} is closed. Start anyway, and it joins when you open it.", True
    if open_app.is_browser:
        return "The sound of every open tab is recorded.", True
    return app.reason.value, False


def _short_heading(info: PageInfo) -> str:
    """Name a page in the list. A call without a title is named by its date and time."""
    if info.page and (info.page.title or not info.page.call):
        name = report.heading(info.page)
        return name if name != info.id else "Untitled"
    return day_and_time(info.id)


def day(name: str, today: date) -> str:
    """Say when a page was made, in the shortest clear way."""
    made = _made(name)
    if made is None:
        return ""
    age = (today - made.date()).days
    if age == 0:
        return "Today"
    if age == 1:
        return "Yesterday"
    if 1 < age < 7:
        return f"{made:%A}"
    year = "" if made.year == today.year else f" {made.year}"
    return f"{made.day} {made:%b}{year}"


def day_and_time(name: str) -> str:
    """Say exactly when a page was made, or return its name."""
    made = _made(name)
    return f"{made:%A}, {made.day} {made:%B} {made.year}, {made:%H:%M}" if made else name


def _made(name: str) -> datetime | None:
    """Read the date in a page's name."""
    try:
        return datetime.strptime(name[:STAMP_LENGTH], NAME_FORMAT)
    except ValueError:
        return None


def about(info: PageInfo) -> str:
    """Say in one line what a page holds."""
    match info.kind:
        case Kind.PAGE:
            page = info.page or Page(info.id)
            said = "".join(text for text, _ in report.opening(page))
            blocks = ", ".join(block.title for block in page.blocks if block.title)
            return said or blocks or ("No notes yet" if page.call and not page.notes else "")
        case Kind.TEXT:
            return "Older notes, text only"
        case Kind.UNFINISHED:
            return "Not finished: a recording without notes"
        case Kind.DAMAGED:
            return "This page cannot be read"
