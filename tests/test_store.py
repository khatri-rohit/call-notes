"""Tests for saving and finding pages. All folders and speech are made up."""

import dataclasses
import json
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from callnotes import store as store_module
from callnotes import wav
from callnotes.codec import OLD_SUMMARY
from callnotes.config import load_settings
from callnotes.models import (
    BlockId,
    CallInfo,
    CallNotesError,
    Decision,
    Mode,
    Note,
    NoteId,
    Page,
    PageId,
    Point,
    Question,
    Quote,
    Speaker,
    Task,
    TextBlock,
    Utterance,
)
from callnotes.storage import Call
from callnotes.store import Kind, Store

NAME = PageId("2026-01-05_101500")
QUOTE = Quote(1.25, Speaker.THEM, "the 27th")
PAGE = Page(
    id=NAME,
    title="Website launch",
    title_is_mine=True,
    them="Asha",
    call=CallInfo("Cliq", datetime(2026, 1, 5, 10, 15), 61.5),
    notes=(
        Note(
            NoteId("i1"),
            Task("Send text", Speaker.ME, "Wed", "Tue", True),
            (QUOTE, QUOTE),
        ),
        Note(NoteId("i2"), Decision("Launch on 27 January"), (QUOTE,), is_mine=True),
        Note(NoteId("i3"), Question("Who writes help pages?", is_answered=True)),
        Note(NoteId("i4"), Point("Testing takes a week")),
    ),
    blocks=(TextBlock(BlockId("b1"), "\u0920\u0940\u0915"),),
)
OLD_NOTE = {
    "version": 1,
    "id": NAME,
    "revision": 3,
    "summary": "We talked.",
    "key_points": ["k"],
    "decisions": ["d"],
    "action_items": [{"owner": "Me", "task": "t", "deadline": "Friday"}],
    "open_questions": ["q"],
}


@pytest.fixture
def store(tmp_path: Path) -> Store:
    """An empty store in a temporary folder."""
    return Store(load_settings(tmp_path, {"CALLNOTES_DATA_DIR": str(tmp_path)}))


def old_call(store: Store, name: str, files: dict[str, str]) -> Call:
    """Create a call folder as an earlier version of the app left it."""
    call = store.folder(PageId(name))
    call.folder.mkdir(parents=True)
    for file, text in files.items():
        (call.folder / file).write_text(text, encoding="utf-8")
    return call


def titled(page: Page, title: str) -> Page:
    """Change the title, as an example of any change."""
    return dataclasses.replace(page, title=title)


def test_page_comes_back_as_it_was_saved(store: Store) -> None:
    """Every kind of note, quote and block must survive."""
    saved = store.save(PAGE)
    assert saved == dataclasses.replace(PAGE, revision=1)
    assert store.load(NAME) == saved
    idea = Page(PageId("idea"), title="An idea")
    assert store.load(store.save(idea).id).call is None
    assert store.folder(idea.id).folder.parent.name == "pages"


def test_newer_change_is_not_overwritten(store: Store) -> None:
    """The window and the command line can have the same page open."""
    opened = store.save(PAGE)
    store.save(titled(opened, "from the window"))
    with pytest.raises(CallNotesError, match="changed somewhere else"):
        store.save(titled(opened, "from the command line"))
    with pytest.raises(CallNotesError, match="changed somewhere else"):
        store.save(PAGE)
    assert store.load(NAME).title == "from the window"


def test_undo_goes_back_step_by_step(store: Store) -> None:
    """Undo, change, undo must give the right version each time."""
    one = store.save(titled(PAGE, "one"))
    two = store.save(titled(one, "two"))
    store.save(titled(two, "three"))
    back = store.undo(NAME)
    assert back.title == "two" and back == store.load(NAME)
    with pytest.raises(CallNotesError, match="changed somewhere else"):
        store.save(titled(dataclasses.replace(two, revision=3), "stale"))
    store.save(titled(back, "four"))
    assert [store.undo(NAME).title, store.undo(NAME).title] == ["two", "one"]
    with pytest.raises(CallNotesError, match="nothing to undo"):
        store.undo(NAME)


def test_note_from_phase_1_opens_and_is_kept_when_changed(store: Store) -> None:
    """Its text must not get lost, although it has no quotes."""
    call = old_call(store, NAME, {"note.json": json.dumps(OLD_NOTE)})
    with wav.open_writer(call.audio(Speaker.ME)) as writer:
        writer.writeframes(bytes(2 * wav.SAMPLE_RATE * 3))
    page = store.load(NAME)
    assert [note.content for note in page.notes] == [
        Task("t", Speaker.ME, "Friday"), Decision("d"), Question("q"), Point("k"),
    ]  # fmt: skip
    assert not any(note.quotes for note in page.notes)
    assert page.blocks == (TextBlock(OLD_SUMMARY, "We talked."),)
    assert page.call == CallInfo("", datetime(2026, 1, 5, 10, 15), 3.0)

    assert store.save(titled(page, "new")).revision == 4
    assert not call.note.exists()
    assert json.loads((call.history / "0003.json").read_text(encoding="utf-8")) == OLD_NOTE
    assert store.undo(NAME).notes == page.notes


def test_every_kind_of_existing_recording_is_listed(store: Store) -> None:
    """Newest first. An interrupted recording shows up, an empty folder does not."""
    text = "# Call notes\n\nWe agreed.\n\n## Transcript\n```\n[00:01] Me: hi\n```\n"
    old_call(store, "2026-01-01_000000", {"me.wav": ""})
    old_call(store, "2026-01-02_000000", {"notes.md": text, "me.wav": "", "them.wav": ""})
    old_call(store, "2026-01-03_000000", {"note.json": json.dumps(OLD_NOTE)})
    old_call(store, "2026-01-04_000000", {"page.json": "{broken"})
    old_call(store, "2026-01-06_000000", {})
    store.save(PAGE)
    kinds = [Kind.PAGE, Kind.DAMAGED, Kind.PAGE, Kind.TEXT, Kind.UNFINISHED]
    assert [info.kind for info in store.list()] == kinds
    assert store.load_text(PageId("2026-01-02_000000")) == "# Call notes\n\nWe agreed."
    with pytest.raises(CallNotesError, match="no page yet"):
        store.load(PageId("2026-01-02_000000"))


@pytest.mark.parametrize("change", [{"version": 9}, {"notes": 5}, {"notes": [{"id": "x"}]}])
def test_unreadable_page_is_one_clear_error(store: Store, change: dict[str, Any]) -> None:
    """A file from a newer version, or a broken one, must name the file."""
    store.save(PAGE)
    path = store.folder(NAME).page_data
    data = json.loads(path.read_text(encoding="utf-8")) | change
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(CallNotesError, match="Cannot read .*page.json"):
        store.load(NAME)


def test_search_looks_in_titles_notes_and_conversations(store: Store) -> None:
    """Every word must be there, in any place and in any letter case."""
    store.save(PAGE)
    old_call(
        store,
        "2026-01-02_000000",
        {"notes.md": "Budget", "transcript.txt": "Me: March"},
    )
    for search, name in (
        ("WEBSITE launch", NAME),
        ("help testing", NAME),
        ("asha", NAME),
        ("budget march", "2026-01-02_000000"),
    ):
        assert [info.id for info in store.list(search)] == [name]
        assert store.find(search).id == name
    assert not store.list("website budget")


def test_search_ignores_the_names_of_json_fields(store: Store) -> None:
    """Searching start or speaker must not list every call that has a transcript."""
    store.save(PAGE)
    store.save_lines(NAME, (Utterance(1.0, Speaker.ME, "we agreed on Wednesday"),))
    assert store.list("start") == []
    assert store.list("speaker") == []
    assert [info.id for info in store.list("wednesday")] == [NAME]
    hits = store.hits("wednesday")
    assert hits[0].text == "we agreed on Wednesday" and hits[0].at == 1.0


def test_open_tasks_are_read_from_the_pages(store: Store) -> None:
    """There is no second list that can disagree."""
    store.save(PAGE)
    tasks = store.open_tasks()
    assert [task.text for task in tasks] == []  # the only task is already done
    open_page = dataclasses.replace(
        PAGE,
        id=PageId("2026-01-06_101500"),
        notes=(Note(NoteId("i1"), Task("Send text", Speaker.ME, "Wed")),),
        revision=0,
    )
    store.save(open_page)
    found = store.open_tasks()
    assert found[0].text == "Send text" and found[0].page == open_page.id
    assert found[0].owner is Speaker.ME


def test_find_never_guesses(store: Store) -> None:
    """No name means the newest page with notes. An unclear one lists the choices."""
    with pytest.raises(CallNotesError, match="no notes yet"):
        store.find()
    store.save(PAGE)
    store.save(dataclasses.replace(PAGE, id=PageId("2026-01-04_000000")))
    old_call(store, "2026-01-09_000000", {"me.wav": ""})
    assert store.find().id == NAME
    assert store.find("2026-01-04_000000").id == "2026-01-04_000000"
    with pytest.raises(CallNotesError, match="Several pages(.|\n)*2026-01-04"):
        store.find("launch")
    with pytest.raises(CallNotesError, match="No page"):
        store.find("nothing")


def test_lines_keep_their_exact_times(store: Store) -> None:
    """Quotes are found again by these times."""
    store.save(PAGE)
    assert store.load_lines(NAME) == ()
    lines = (Utterance(1.25, Speaker.THEM, "hello"), Utterance(3.5, Speaker.ME, "hi"))
    store.save_lines(NAME, lines)
    assert store.load_lines(NAME) == lines


def test_delete_uses_the_recycle_bin(store: Store, monkeypatch: pytest.MonkeyPatch) -> None:
    """Only this page's own folder may go, never one outside the data folder."""
    deleted: list[Path] = []
    monkeypatch.setattr(store_module, "recycle", deleted.append)
    store.save(PAGE)
    store.delete(NAME)
    assert deleted == [store.folder(NAME).folder]
    for wrong in ("", ".", "..", "../calls", "a/b", "C:/Windows", "C:", "missing"):
        with pytest.raises(CallNotesError):
            store.delete(PageId(wrong))
    assert len(deleted) == 1


def test_saved_page_does_not_say_its_mode(tmp_path: Path) -> None:
    """The folder decides it, so a page and its place can never disagree."""
    settings = load_settings(tmp_path, {"CALLNOTES_DATA_DIR": str(tmp_path)})
    personal = Store(replace(settings, mode=Mode.PERSONAL))
    saved = personal.save(Page(PageId("idea"), "An idea"))
    assert saved.mode is Mode.PERSONAL and personal.load(saved.id) == saved
    path = tmp_path / "personal" / "pages" / "idea" / "page.json"
    assert "mode" not in json.loads(path.read_text(encoding="utf-8"))
    assert Store(settings).list() == []


def test_redo_goes_forward_until_something_else_changes(tmp_path: Path) -> None:
    """Every undone step comes back in order, and a new change ends that."""
    store = Store(load_settings(tmp_path, {"CALLNOTES_DATA_DIR": str(tmp_path)}))
    name = PageId("2026-01-05_101500-page")
    store.save(Page(name, "one"))
    for title in ("two", "three", "four"):
        store.change(name, lambda page, title=title: replace(page, title=title))  # type: ignore[misc]
    assert [store.undo(name).title for _ in range(3)] == ["three", "two", "one"]
    assert not store.can_undo(name)
    assert [store.redo(name).title for _ in range(2)] == ["two", "three"]
    assert store.undo(name).title == "two"
    assert store.redo(name).title == "three"
    store.change(name, lambda page: replace(page, title="other"))
    assert not store.can_redo(name)
    with pytest.raises(CallNotesError, match="nothing to redo"):
        store.redo(name)
    assert store.undo(name).title == "three"


def test_closest_pages_share_rare_words(tmp_path: Path) -> None:
    """A word on every page says nothing about which one is meant."""
    store = Store(load_settings(tmp_path, {"CALLNOTES_DATA_DIR": str(tmp_path)}))
    for day, words in ((5, "launch pricing"), (6, "launch hiring"), (7, "launch party")):
        note = Note(NoteId("i1"), Point(words))
        store.save(Page(PageId(f"2026-01-0{day}_101500-page"), words, notes=(note,)))
    found = store.closest("What about the pricing of the launch?", 2)
    assert [page.title for page in found] == ["launch pricing", "launch party"]
