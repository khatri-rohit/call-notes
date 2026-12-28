"""Turn a page into JSON data and back. store.py saves and loads pages with this.

The format is only changed by a new version number, so old pages stay readable.
"""

from dataclasses import asdict
from datetime import datetime
from typing import Any

from callnotes.models import (
    Block,
    BlockId,
    CallInfo,
    ChartBlock,
    ChartPoint,
    Content,
    Decision,
    DiagramBlock,
    Edge,
    Node,
    NodeKind,
    Note,
    NoteId,
    Page,
    PageId,
    Point,
    Question,
    Quote,
    Speaker,
    TableBlock,
    Task,
    TextBlock,
    make_task,
)
from callnotes.storage import Call, call_info

FORMAT_VERSION = 2  # version 1 was note.json, before there were pages
OLD_SUMMARY = BlockId("summary")  # the summary of a note.json


def page_to_data(page: Page) -> dict[str, Any]:
    """Write a page as JSON data. page_from_data reads it back."""
    data = asdict(page)
    if page.call and page.call.started:
        data["call"]["started"] = page.call.started.isoformat()
    for item, note in zip(data["notes"], page.notes, strict=True):
        item["content"] = {"kind": note.content.kind} | item["content"]
    data["blocks"] = [{"kind": b.kind} | asdict(b) for b in page.blocks]
    return {"version": FORMAT_VERSION} | data


def page_from_data(folder: Call, data: dict[str, Any]) -> Page:
    """Read a page in either format, which the version number says."""
    match data["version"]:
        case 1:
            return _page_from_note(folder, data)
        case 2:
            return _page_from_data(folder, data)
        case newer:
            raise ValueError(f"version {newer} is newer than this app")


def _page_from_data(folder: Call, data: dict[str, Any]) -> Page:
    """Read what page_to_data wrote."""
    call = data["call"]
    started = call and call["started"]
    return Page(
        id=PageId(folder.name),
        title=data["title"],
        title_is_mine=data["title_is_mine"],
        them=data["them"],
        call=(
            CallInfo(
                call["app"],
                datetime.fromisoformat(started) if started else None,
                call["seconds"],
                call.get("is_final", True),
            )
            if call
            else None
        ),
        notes=tuple(_note(item) for item in data["notes"]),
        blocks=tuple(_block(item) for item in data["blocks"]),
        revision=int(data["revision"]),
    )


def _note(item: dict[str, Any]) -> Note:
    """Read one note."""
    quotes = (Quote(q["at"], Speaker(q["speaker"]), q["text"]) for q in item["quotes"])
    return Note(
        NoteId(item["id"]), _content(item["content"]), tuple(quotes), item["is_mine"]
    )


def _content(item: dict[str, Any]) -> Content:
    """Read what a note says."""
    match item["kind"]:
        case Task.kind:
            return Task(
                item["text"],
                Speaker(item["owner"]),
                item["deadline"],
                item["earlier_deadline"],
                item["done"],
            )
        case Decision.kind:
            return Decision(item["text"])
        case Question.kind:
            return Question(item["text"], item["is_answered"])
        case Point.kind:
            return Point(item["text"])
        case unknown:
            raise ValueError(f"unknown kind of note {unknown}")


def _block(item: dict[str, Any]) -> Block:
    """Read one block."""
    name = BlockId(item["id"])
    match item["kind"]:
        case TextBlock.kind:
            return TextBlock(
                name, item["text"], item.get("title", ""), item.get("is_message", False)
            )
        case TableBlock.kind:
            rows = tuple(tuple(row) for row in item["rows"])
            return TableBlock(name, item["title"], tuple(item["columns"]), rows)
        case DiagramBlock.kind:
            nodes = (
                Node(**node | {"kind": NodeKind(node["kind"])})
                for node in item["nodes"]
            )
            edges = (Edge(**edge) for edge in item["edges"])
            return DiagramBlock(name, item["title"], tuple(nodes), tuple(edges))
        case ChartBlock.kind:
            points = tuple(ChartPoint(**point) for point in item["points"])
            return ChartBlock(
                name, item["title"], item["is_line"], item["unit"], points
            )
        case unknown:
            raise ValueError(f"unknown kind of block {unknown}")


def _page_from_note(folder: Call, data: dict[str, Any]) -> Page:
    """Read note.json from before pages. Its summary becomes a block of text."""
    contents: list[Content] = [
        *(
            make_task(item["owner"], item["task"], item["deadline"])
            for item in data["action_items"]
        ),
        *map(Decision, data["decisions"]),
        *map(Question, data["open_questions"]),
        *map(Point, data["key_points"]),
    ]
    summary = data["summary"]
    return Page(
        id=PageId(folder.name),
        call=call_info(folder),
        notes=tuple(
            Note(NoteId(f"i{n}"), content) for n, content in enumerate(contents, 1)
        ),
        blocks=(TextBlock(OLD_SUMMARY, summary),) if summary else (),
        revision=int(data["revision"]),
    )
