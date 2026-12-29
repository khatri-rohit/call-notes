"""Tests for the steps after a recording, without Whisper or a model. All speech is made up."""

import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest

from callnotes import pipeline
from callnotes.config import Settings, load_settings
from callnotes.models import (
    CallNotesError,
    Decision,
    Note,
    NoteId,
    Notes,
    Page,
    PageId,
    Point,
    Question,
    Quote,
    Speaker,
    Task,
    Utterance,
)
from callnotes.page import build_page
from callnotes.report import format_notes, opening, pass_summary
from callnotes.storage import Call, call_info, find_call
from callnotes.store import Store
from callnotes.update import Update

ME, THEM = Speaker.ME, Speaker.THEM
NAME = "2026-01-05_101500"
LINES = [
    Utterance(1.25, THEM, "So the 27th?"),
    Utterance(4.0, ME, "Yes, I <b>will</b> do it."),
]
NOTES: Notes = (
    Note(NoteId("i1"), Task("Send <docs>", THEM)),
    Note(
        NoteId("i2"),
        Task("Write script", ME, "Friday"),
        (Quote(4.0, ME, "I <b>will</b> do it"),),
    ),
    Note(
        NoteId("i3"),
        Decision("Launch on 27 January."),
        (Quote(1.25, THEM, "the 27th"),),
    ),
    Note(NoteId("i4"), Question("Who helps?")),
    Note(NoteId("i5"), Question("Which day?", is_answered=True)),
)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Settings with a temporary data folder."""
    return load_settings(tmp_path, {"CALLNOTES_DATA_DIR": str(tmp_path)})


@pytest.fixture
def call(settings: Settings) -> Call:
    """A call folder with two empty recordings."""
    call = Call(settings.data_dir / "calls" / NAME)
    call.folder.mkdir(parents=True)
    for speaker in Speaker:
        call.audio(speaker).write_bytes(b"")
    return call


def fake_services(monkeypatch: pytest.MonkeyPatch, lines: list[Utterance]) -> list[Notes]:
    """Replace Whisper and the model with fixed answers. Returns the notes that the model
    was given each time."""
    given: list[Notes] = []

    def answer(_settings: Settings, notes: Notes, *_: Any) -> Update:
        """Keep the notes it was given, and add ours."""
        given.append(notes)
        return Update("Website launch", (*notes, *NOTES))

    monkeypatch.setattr(pipeline, "prepare_services", lambda *_: None)
    monkeypatch.setattr(pipeline, "transcribe_call", lambda *_: lines)
    monkeypatch.setattr(pipeline, "update_all", answer)
    monkeypatch.setattr(pipeline, "check_notes", lambda _settings, notes, _lines: notes)
    return given


def write(settings: Settings, call: Call) -> Page:
    """Write the notes of a call in which somebody spoke."""
    page = pipeline.write_notes(settings, call, lambda _: None, "Cliq")
    assert page
    return page


def test_every_file_is_saved_and_then_the_audio_is_deleted(
    settings: Settings, call: Call, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The page must be readable again, and KEEP_AUDIO=no must be respected."""
    fake_services(monkeypatch, LINES)
    page = write(dataclasses.replace(settings, keep_audio=False), call)
    assert page.title == "Website launch" and page.notes == NOTES
    assert page.call and page.call.app == "Cliq"
    store = Store(settings)
    assert store.load(page.id) == page
    assert list(store.load_lines(page.id)) == LINES
    assert {path.name for path in call.folder.iterdir()} == {
        "notes.html", "notes.md", "page.json", "transcript.json", "transcript.txt",
    }  # fmt: skip
    with pytest.raises(CallNotesError, match="audio of .* was deleted"):
        find_call(settings, NAME)


def test_full_pass_waits_while_a_call_is_running(
    settings: Settings, call: Call, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The next call must keep Whisper."""
    fake_services(monkeypatch, LINES)
    waiting = {"left": 2}
    slept: list[float] = []

    def should_wait() -> bool:
        """Wait twice, as a live call would."""
        waiting["left"] -= 1
        return waiting["left"] >= 0

    monkeypatch.setattr("callnotes.pipeline.time.sleep", slept.append)
    page = pipeline.write_notes(settings, call, lambda _: None, "Cliq", should_wait=should_wait)
    assert page and slept


def test_redoing_notes_keeps_what_the_user_touched(
    settings: Settings, call: Call, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Everything else is made again, and the version before stays in history."""
    given = fake_services(monkeypatch, LINES)
    page = write(settings, call)
    mine = Note(NoteId("i9"), Point("My own"), is_mine=True)
    changed = dataclasses.replace(page, title="Mine", title_is_mine=True, notes=(*NOTES, mine))
    Store(settings).save(changed)
    again = write(settings, call)
    assert given == [(), (mine,)]
    assert (again.title, again.revision, again.notes[0]) == ("Mine", 3, mine)
    assert again.call and again.call.is_final
    assert Store(settings).undo(again.id).notes == changed.notes


def test_older_notes_are_not_lost(
    settings: Settings, call: Call, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Text notes and note.json go to history, and an old summary does not stay on the page."""
    fake_services(monkeypatch, LINES)
    call.notes.write_text("old text", encoding="utf-8")
    write(settings, call)
    write(settings, call)
    assert (call.history / "notes.md").read_text(encoding="utf-8") == "old text"

    call.page_data.unlink()
    lists: dict[str, Any] = dict.fromkeys(("key_points", "decisions", "action_items"), [])
    old = {"version": 1, "revision": 7, "summary": "Old", "open_questions": []} | lists
    call.note.write_text(json.dumps(old), encoding="utf-8")
    assert write(settings, call).blocks == ()
    assert "Old" in (call.history / "0007.json").read_text(encoding="utf-8")


def test_audio_is_kept_when_nobody_spoke_or_a_step_fails(
    settings: Settings, call: Call, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without finished notes, the recording is all there is, so it must stay."""
    settings = dataclasses.replace(settings, keep_audio=False)
    fake_services(monkeypatch, [])
    assert pipeline.write_notes(settings, call, lambda _: None) is None

    def fail(*_: Any) -> Update:
        """Stand in for a language model that cannot be reached."""
        raise CallNotesError("offline")

    fake_services(monkeypatch, LINES)
    monkeypatch.setattr(pipeline, "update_all", fail)
    with pytest.raises(CallNotesError, match="offline"):
        pipeline.write_notes(settings, call, lambda _: None)
    assert all(call.audio(speaker).exists() for speaker in Speaker)


def page_with(call: Call, *notes: Note, title: str = "Website launch") -> Page:
    """Build a page of a call."""
    return Page(PageId(NAME), title, call=call_info(call, "Cliq"), notes=notes)


def test_notes_as_text(call: Call) -> None:
    """My tasks come first, and an answered question is no longer listed."""
    assert format_notes(page_with(call, *NOTES)) == (
        "# Website launch\n\n"
        "Call on Monday, 5 January 2026 at 10:15 in Cliq\n\n"
        "Launch on 27 January. Your next step is to write script by Friday. "
        "1 question is still open.\n\n"
        "## For me\n- Write script (Friday)\n\n"
        "## For them\n- Send <docs>\n\n"
        "## Decided\n- Launch on 27 January.\n\n"
        "## Still open\n- Who helps?\n"
    )
    assert format_notes(page_with(call, title="")).startswith("# Call on Monday, 5 January")


@pytest.mark.parametrize(
    ("task", "sentence"),
    [
        (
            Task("Call Asha", ME, "before Friday"),
            "Your next step is to call Asha before Friday.",
        ),
        (Task("QA the page.", ME), "Your next step is to QA the page."),
        (Task("Call Asha", ME, done=True), "You have nothing left to do."),
        (Task("Call Asha", THEM), "You have nothing left to do."),
    ],
)
def test_opening_sentence_reads_well(call: Call, task: Task, sentence: str) -> None:
    """It moves on when a task is done, and never says "by before"."""
    page = page_with(call, Note(NoteId("i1"), task))
    assert "".join(text for text, _ in opening(page)) == sentence


def test_page_marks_the_words_behind_each_note(call: Call) -> None:
    """Spoken or generated text must show up as text, never run as part of the page."""
    attack = "</textarea><script>alert(1)</script>"
    html = build_page(page_with(call, *NOTES, title=attack), LINES)
    assert html.count("So <mark>the 27th</mark>?") == 2  # behind Why? and in the conversation
    assert "Yes, <mark>I &lt;b&gt;will&lt;/b&gt; do it</mark>." in html
    assert html.count("Why?") == 2 and "Send &lt;docs&gt;" in html
    assert "<script>alert" not in html


def test_full_pass_keeps_the_live_ids() -> None:
    """The list must not jump because every note got a new name."""
    live = Note(
        NoteId("i1"),
        Decision("Launch on 27 January."),
        (Quote(1.25, THEM, "the 27th"),),
    )
    made = Note(
        NoteId("i9"),
        Decision("Launch on 27 January."),
        (Quote(1.25, THEM, "the 27th"),),
    )
    merged = pipeline._merge((live,), (made,), LINES)
    assert merged[0].id == NoteId("i1")
    assert pass_summary((live,), merged) == ""


def test_overlapping_and_unknown_quotes_do_not_break_a_line(call: Call) -> None:
    """Two notes can share words. A quote from an older transcript marks nothing."""
    quotes = (
        Quote(1.25, THEM, "So the"),
        Quote(1.25, THEM, "the 27th"),
        Quote(9, ME, "So"),
    )
    html = build_page(page_with(call, Note(NoteId("i1"), Point("p"), quotes)), LINES)
    assert "<mark>So the 27th</mark>?" in html


def test_a_silent_call_is_not_tried_again_at_every_start(
    settings: Settings, call: Call, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its page exists since the start of the call, and the full pass has nothing to add."""
    fake_services(monkeypatch, [])
    store = Store(settings)
    info = dataclasses.replace(call_info(call), is_final=False)
    store.save(Page(PageId(NAME), call=info))
    assert store.needing_pass() == (NAME,)
    assert pipeline.write_notes(settings, call, lambda _: None) is None
    assert store.needing_pass() == ()


def test_undo_never_goes_back_to_the_empty_page_of_a_call(
    settings: Settings, call: Call, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nobody ever saw it, so undoing to it would look like losing the notes."""
    fake_services(monkeypatch, LINES)
    store = Store(settings)
    info = dataclasses.replace(call_info(call), is_final=False)
    store.save(Page(PageId(NAME), call=info))
    assert pipeline.write_notes(settings, call, lambda _: None)
    assert not store.can_undo(PageId(NAME))


def test_summary_of_the_pass_names_what_is_gone() -> None:
    """A list that went from 39 to 13 notes once said only "corrected 12"."""
    live = tuple(Note(NoteId(f"i{n}"), Point(f"{n}")) for n in range(4))
    after = (live[0], Note(NoteId("i1"), Point("new words")), Note(NoteId("i9"), Point("x")))
    assert pass_summary(live, after) == (
        "The full recording added 1 note, corrected 1 and joined or left out 2."
    )
    assert pass_summary(live, live[:3]) == "The full recording joined or left out 1."


def test_the_pass_survives_a_failed_second_look(
    settings: Settings, call: Call, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The notes are there already, so they are kept as they are."""
    fake_services(monkeypatch, LINES)

    def fail(*_: Any) -> Notes:
        """The model is gone."""
        raise CallNotesError("offline")

    monkeypatch.setattr(pipeline, "check_notes", fail)
    page = pipeline.write_notes(settings, call, lambda _: None)
    assert page and page.notes
