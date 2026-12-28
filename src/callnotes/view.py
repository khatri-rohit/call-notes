"""Describe pages and choices in the plain data that the window shows.

Everything the window displays comes from here, so its code only has to draw.
"""

from collections.abc import Sequence
from dataclasses import asdict
from datetime import date, datetime
from typing import Any

from callnotes import report
from callnotes.apps import App
from callnotes.choices import Choice
from callnotes.codec import page_to_data
from callnotes.models import Found, Lines, OpenTask, Page, Speaker, Task
from callnotes.sources import DeviceNames
from callnotes.storage import NAME_FORMAT, STAMP_LENGTH, Call, seconds_saved
from callnotes.store import Kind, PageInfo, Store

Data = dict[str, Any]
FEW_WORDS = 5  # fewer in a whole call mean that this side was not really recorded


def page_view(store: Store, info: PageInfo, *, is_live: bool = False) -> Data:
    """Describe one page, of any kind, with its conversation."""
    folder = store.folder(info.id)
    view: Data = {
        "id": info.id,
        "state": info.kind.name.lower(),
        "heading": day_and_time(info.id),
        "when": "",
        "text": "",
        "has_audio": has_sound(folder),
        "is_live": is_live,
        "can_undo": store.can_undo(info.id),
    }
    if info.kind is Kind.TEXT:
        view["text"] = store.load_text(info.id)
    if info.page is None:
        return view
    page = info.page
    data = page_to_data(page)
    seconds = page.call.seconds if page.call else 0
    lines = store.load_lines(page.id)
    return view | {
        "heading": report.heading(page),
        "title": page.title,
        "when": day_and_time(page.id),
        "length": report.format_time(seconds) if seconds else "",
        "them": page.them,
        "app": page.call.app if page.call else "",
        "is_call": page.call is not None,
        "headings": report.headings(page.them),
        "opening": report.opening(page),
        "notes": [
            note
            | {
                "group": report.heading_of(content.content, page.them),
                "is_task": isinstance(content.content, Task),
            }
            for note, content in zip(data["notes"], page.notes, strict=True)
        ],
        "blocks": data["blocks"],
        "lines": [asdict(line) for line in lines],
        "unheard": "" if is_live else unheard(page, lines),
        "changes": [asdict(change) for change in store.load_changes(page.id)],
    }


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
    amount = {
        side: "Almost nothing" if words else "Nothing" for side, words in count.items()
    }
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


def tasks_view(tasks: Sequence[OpenTask], today: date, *, older: bool = False) -> Data:
    """Describe open tasks for the start page, yours first."""
    mine: list[Data] = []
    theirs: list[Data] = []
    hidden = 0
    for task in tasks:
        made = _made(task.page)
        age = (today - made.date()).days if made else 0
        if age >= TASK_DAYS and not older:
            hidden += 1
            continue
        item = {
            "page": task.page,
            "note": task.note,
            "text": task.text,
            "deadline": task.deadline,
            "heading": task.heading,
            "day": day(task.page, today),
        }
        (mine if task.owner is Speaker.ME else theirs).append(item)
    return {"mine": mine, "theirs": theirs, "older": hidden}


def hits_view(hits: Sequence[Found], today: date) -> list[Data]:
    """Describe search matches for the start page."""
    return [
        {
            "page": hit.page,
            "text": hit.text,
            "at": hit.at,
            "day": day(hit.page, today),
        }
        for hit in hits
    ]


def list_view(pages: Sequence[PageInfo], today: date) -> list[Data]:
    """Describe the list of earlier pages."""
    return [
        {
            "id": info.id,
            "state": info.kind.name.lower(),
            "day": day(info.id, today),
            "heading": _short_heading(info),
            "about": about(info),
        }
        for info in pages
    ]


def start_view(
    app: Choice,
    speaker: Choice,
    microphone: Choice,
    running: Sequence[App],
    speakers: DeviceNames,
    microphones: DeviceNames,
    is_muted: bool,
) -> Data:
    """Describe the sentence on the start page, and the one thing to know about it."""
    open_app = next((a for a in running if a.name == app.name), None)
    names = dict.fromkeys(
        [*([app.name] if app.name else []), *(a.name for a in running)]
    )
    if is_muted:
        hint, is_problem = "Your microphone is muted in Windows.", True
    elif app.name and not open_app:
        hint = f"{app.name} is closed. Start anyway, and it joins when you open it."
        is_problem = True
    elif open_app and open_app.is_browser:
        hint, is_problem = "The sound of every open tab is recorded.", True
    elif not app.name:
        hint = "Everything on that speaker is recorded. Choose the one you hear the call through."
        is_problem = False
    else:
        hint, is_problem = app.reason.value, False
    return {
        "app": app.name,
        "speaker": speaker.name,
        "microphone": microphone.name,
        "apps": list(names),
        "speakers": list(speakers.names),
        "microphones": list(microphones.names),
        "default_speaker": speakers.default,
        "default_microphone": microphones.default,
        "hint": hint,
        "is_problem": is_problem,
    }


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
    return (
        f"{made:%A}, {made.day} {made:%B} {made.year}, {made:%H:%M}" if made else name
    )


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
            return said or blocks or ("No notes yet" if page.call else "")
        case Kind.TEXT:
            return "Older notes, text only"
        case Kind.UNFINISHED:
            return "Not finished: a recording without notes"
        case Kind.DAMAGED:
            return "This page cannot be read"
