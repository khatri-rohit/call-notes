"""Tests for requests and for changes by hand, with fixed replies instead of a model."""

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
import requests

from callnotes import ask, edit, llm
from callnotes.config import Settings, load_settings
from callnotes.models import (
    Block,
    BlockId,
    CallNotesError,
    ChartBlock,
    ChartPoint,
    DiagramBlock,
    Edge,
    Mode,
    Node,
    NodeKind,
    Note,
    NoteEdits,
    NoteId,
    Page,
    PageId,
    Point,
    Question,
    Speaker,
    TableBlock,
    Task,
    TextBlock,
    Utterance,
)
from callnotes.report import block_text

B1 = BlockId("b1")
FLOW = DiagramBlock(
    B1,
    "Signup",
    (
        Node("n1", "Visit", NodeKind.START, 5.0, 6.0),
        Node("n2", "Confirmed?", NodeKind.DECISION),
        Node("n3", "Log in"),
    ),
    (Edge("n1", "n2"), Edge("n2", "n3", "Yes")),
)
TABLE = TableBlock(B1, "Plans", ("Plan", "Price"), (("Free", "$0"), ("Pro", "$12")))
CHART = ChartBlock(
    B1, "Signups", True, "", (ChartPoint("May", 1.5), ChartPoint("June", 2, True))
)
MESSAGE = TextBlock(B1, "Hi", "Message", is_message=True)
PAGE = Page(PageId("p"), blocks=(FLOW, TextBlock(BlockId("b7"), "words")))


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """The defaults."""
    return load_settings(tmp_path, {})


def replies(monkeypatch: pytest.MonkeyPatch, *answers: Any) -> list[str]:
    """Let the model give these answers in turn. Returns what it was sent."""
    waiting, sent = list(answers), list[str]()

    def answer(_: Settings, _prompt: str, text: str, _schema: Any, **_kw: Any) -> str:
        """Give the next answer."""
        sent.append(text)
        reply = waiting.pop(0)
        return reply if isinstance(reply, str) else json.dumps(reply)

    monkeypatch.setattr(llm, "ask", answer)
    return sent


@pytest.mark.parametrize("block", [FLOW, TABLE, CHART, MESSAGE, TextBlock(B1, "a", "T")])
def test_block_survives_the_way_to_the_model_and_back(block: Block) -> None:
    """A change must not lose anything. Places of boxes are kept by the app itself."""
    back = ask.read_block(B1, json.loads(json.dumps(ask.block_to_data(block))))
    assert ask._keep_places(block, back) == block


@pytest.mark.parametrize(
    "bad",
    [
        "no",
        {"type": "picture"},
        {"type": "text", "text": " "},
        {"type": "table", "columns": ["a", "b"], "rows": [["1"]]},
        {"type": "chart", "points": []},
        {"type": "chart", "points": [{"label": "a", "value": "many"}]},
        {"type": "flow", "nodes": [], "edges": []},
        {
            "type": "flow",
            "nodes": [{"id": "a", "label": "A", "kind": "step"}],
            "edges": [{"from": "a", "to": "b"}],
        },
    ],
)
def test_wrong_reply_is_asked_again_and_then_the_words_are_kept(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, bad: Any
) -> None:
    """Spoken words must never be lost, and a chosen block must stay as it was."""
    sent = replies(monkeypatch, bad, bad, bad, bad)
    kept = ask.ask(settings, PAGE, [], " draw it ")
    assert kept == TextBlock(BlockId("b8"), "draw it") and len(sent) == 2
    with pytest.raises(CallNotesError, match="Nothing was changed"):
        ask.ask(settings, PAGE, [], "draw it", B1)


def test_message_must_come_back_as_text(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The model once answered with a table."""
    table = {"type": "table", "title": "", "columns": ["a"], "rows": []}
    replies(monkeypatch, table, {"block": {"type": "message", "text": "Hi"}})
    block = ask.ask(settings, PAGE, [], "Write a message to them")
    assert isinstance(block, TextBlock) and block.is_message


def test_changed_block_keeps_its_id_kind_and_places(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The app chose the block, so the model cannot turn it into something else."""
    data = ask.block_to_data(FLOW)
    data["nodes"][2]["label"] = "Sign in"
    replies(monkeypatch, {"type": "text", "text": "x"}, data)
    new = ask.ask(settings, PAGE, [], "rename log in", B1)
    assert isinstance(new, DiagramBlock) and new.id == B1
    assert (new.nodes[0].moved_x, new.nodes[2].label) == (5.0, "Sign in")


def test_very_long_call_is_shortened_to_its_notes(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The request must still fit."""
    long = [Utterance(i, Speaker.ME, "word " * 100) for i in range(200)]
    sent = replies(monkeypatch, {"type": "text", "text": "x"})
    ask.ask(settings, PAGE, long, "sum up")
    assert len(sent[0]) < 5_000


def test_removing_a_box_joins_its_neighbours() -> None:
    """The path must stay whole. Removing the last box removes the diagram."""
    page = edit.remove_node(PAGE, B1, "n2")
    block = page.blocks[0]
    assert isinstance(block, DiagramBlock)
    assert block.edges == (Edge("n1", "n3", "Yes"),)
    for node in ("n1", "n3"):
        page = edit.remove_node(page, B1, node)
    assert [b.id for b in page.blocks] == ["b7"]


def test_touched_notes_become_mine_and_others_do_not() -> None:
    """Only a real change counts, so that a click alone does not lock a note."""
    notes = (Note(NoteId("i1"), Task("Send it", Speaker.ME, "Friday", "Monday")),)
    page = Page(PageId("p"), notes=(*notes, Note(NoteId("i2"), Point("x"))))
    assert edit.rewrite(page, NoteId("i1"), " Send  it ") == page
    changed = edit.set_deadline(edit.tick(page, NoteId("i1"), True), NoteId("i1"), "Sunday")
    first, second = changed.notes
    assert first.is_mine and not second.is_mine
    assert first.content == Task("Send it", Speaker.ME, "Sunday", "", done=True)
    assert len(edit.rewrite(page, NoteId("i2"), "").notes) == 1
    assert edit.add_note(page, "new").notes[-1] == Note(NoteId("i3"), Point("new"), (), True)


def test_a_mark_keeps_the_spoken_line() -> None:
    """No model is needed, so the note is there at once."""
    line = Utterance(4.0, Speaker.ME, "the old plan ends in March")
    page = edit.mark_line(PAGE, line)
    note = page.notes[-1]
    assert note.is_mine and note.content.text == line.text
    assert note.quotes[0].text == line.text


def test_a_note_typed_while_the_model_thinks_does_not_drop_its_note() -> None:
    """Both keep a place. The model's colliding id is rewritten."""
    now = (Note(NoteId("i1"), Point("mine"), is_mine=True),)
    made = (
        Note(NoteId("i1"), Point("from the model")),
        Note(NoteId("i2"), Point("other")),
    )
    joined = edit.take_model_notes(now, (), made)
    assert [n.id for n in joined] == ["i3", "i2", "i1"]
    assert joined[-1].content.text == "mine" and joined[-1].is_mine


def test_notes_the_model_left_alone_keep_their_ids() -> None:
    """A new id would draw every note again, and a tick would miss its note."""
    sent = (Note(NoteId("i1"), Point("one")), Note(NoteId("i2"), Point("two")))
    assert edit.take_model_notes(sent, sent, sent) == sent
    new = Note(NoteId("i3"), Point("three"))
    assert edit.take_model_notes(sent, sent, (*sent, new)) == (*sent, new)


def test_an_edit_while_the_model_thinks_wins_without_a_copy() -> None:
    """The model still answers with the note as it was sent."""
    sent = (Note(NoteId("i1"), Point("one")),)
    now = (Note(NoteId("i1"), Point("edited"), is_mine=True),)
    assert edit.take_model_notes(now, sent, sent) == now


def test_new_block_gets_a_free_id() -> None:
    """Two requests can run into each other, so the id is chosen when it is saved."""
    page = edit.put_block(PAGE, TABLE, is_new=True)
    assert [block.id for block in page.blocks] == ["b1", "b7", "b8"]


def test_blocks_as_text() -> None:
    """A copied diagram must still make sense in a chat."""
    assert block_text(FLOW) == "## Signup\n- Visit -> Confirmed?\n- Confirmed? -> Log in (Yes)"
    assert "| Free | $0 |" in block_text(TABLE)
    assert "- June: 2" in block_text(CHART)


def test_a_note_removed_while_the_model_thinks_stays_removed() -> None:
    """The model still answers with it, because it was sent."""
    sent = (Note(NoteId("i1"), Point("one")), Note(NoteId("i2"), Point("two")))
    assert edit.take_model_notes(sent[1:], sent, sent) == sent[1:]


def test_long_call_fits_into_a_local_model(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ollama would cut off the start of the call without an error."""
    long = [Utterance(i, Speaker.ME, "word " * 100) for i in range(60)]
    sent = replies(monkeypatch, *[{"type": "text", "text": "x"}] * 2)
    ask.ask(settings, PAGE, long, "sum up")
    ask.ask(replace(settings, summary_model="big-cloud"), PAGE, long, "sum up")
    assert len(sent[0]) < 5_000 < 30_000 < len(sent[1])


LEARNED = Page(
    PageId("p"),
    mode=Mode.PERSONAL,
    notes=(
        Note(NoteId("i1"), Point("Cache: keeps results")),
        Note(NoteId("i2"), Task("Try an index", Speaker.ME, "Friday")),
        Note(NoteId("i3"), Question("Why is it slow?")),
    ),
)


@pytest.mark.parametrize(
    ("request_", "is_about_notes"),
    [
        ("Add this into learning: how joins work", True),
        ("update key ideas, a cache can be stale", True),
        ("Add a note about table joins to learning", True),
        ("make the key ideas simpler", True),
        ("mark the first one as learned", True),
        ("Make a table of my key ideas", False),
        ("Make a study plan to learn SQL basics in one week", False),
        ("draw a flow chart of the key ideas", False),
        ("write me a summary of the key points", False),
        ("Explain the key ideas", False),
        ("My idea is to update the website", False),
        ("In my key ideas, correct the one about caches", True),
        ("Lunch is on Thursday", False),
    ],
)
def test_the_words_of_a_request_say_whether_notes_change(
    request_: str, is_about_notes: bool
) -> None:
    """The app decides this, not the model. Naming a list is not enough to change it."""
    assert ask.is_about_notes(request_) is is_about_notes


def test_request_changes_the_notes_it_names(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What is wrong in a reply is left out, and a note keeps what the model did not change."""
    reply = {
        "add": [
            {"kind": "task", "text": " Learn  joins "},
            {"kind": "point", "text": "cache: KEEPS results"},
            "no note",
        ],
        "change": [
            {"id": "i2", "text": "Try two indexes", "done": True},
            {"id": "i3", "kind": "point", "text": "Index: avoids reading every row"},
            {"id": "i9", "text": "not there"},
        ],
        "remove": ["i1", "i8"],
    }
    sent = replies(monkeypatch, "no", reply)
    personal = replace(settings, mode=Mode.PERSONAL)
    edits = ask.ask(personal, LEARNED, [], "update my key ideas")
    assert isinstance(edits, NoteEdits) and '"id": "i3"' in sent[0]
    page = edit.edit_notes(LEARNED, edits)
    assert [(note.id, note.content) for note in page.notes] == [
        ("i2", Task("Try two indexes", Speaker.ME, "Friday", done=True)),
        ("i3", Point("Index: avoids reading every row")),
        ("i4", Task("Learn joins", Speaker.ME)),
    ]
    assert all(note.is_mine for note in page.notes)  # so "Improve again" keeps them


def test_notes_only_change_in_personal_mode_and_with_a_good_reply(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Work stays as it was. Without a change the words go back to the line."""
    nothing: dict[str, list[Any]] = {"add": [], "change": [], "remove": []}
    replies(monkeypatch, {"type": "text", "text": "x"}, nothing, "no")
    assert isinstance(ask.ask(settings, LEARNED, [], "add this to learning"), TextBlock)
    with pytest.raises(CallNotesError, match="No note was changed"):
        ask.ask(replace(settings, mode=Mode.PERSONAL), LEARNED, [], "add this to learning")


def test_what_the_user_did_while_the_model_thinks_wins_over_a_request() -> None:
    """A changed note stays as it is, and a removed one does not come back."""
    first, second, third = LEARNED.notes
    edits = NoteEdits(changed=((first, Point("new")), (second, Point("new"))), removed=(third,))
    now = edit.rewrite(edit.remove_note(LEARNED, second.id), first.id, "mine")
    assert [note.content for note in edit.edit_notes(now, edits).notes] == [Point("mine")]
    with pytest.raises(CallNotesError, match="changed meanwhile"):
        edit.edit_notes(edit.remove_note(now, third.id), edits)


@pytest.mark.parametrize(
    ("request_", "names"),
    [
        ("add this into learning", ["To learn"]),
        ("update key ideas", ["Key ideas"]),
        ("move the unclear one to key ideas", ["Still unclear", "Key ideas"]),
        ("make my points shorter", ["To learn", "Still unclear", "Key ideas"]),
        ("make a table of my key ideas", []),
    ],
)
def test_the_window_learns_which_lists_a_request_can_change(
    request_: str, names: list[str]
) -> None:
    """Only those are locked, so the rest of the page can still be changed."""
    assert ask.lists_in_work(request_) == names


@pytest.mark.parametrize(
    ("reply", "title"),
    [
        ({"title": ' "SQL  joins basics." '}, "SQL joins basics"),
        ({"title": "Untitled"}, "Signup"),
        ({"title": None}, "Signup"),
        ("no", "Signup"),
        ("[1]", "Signup"),
    ],
)
def test_title_comes_from_the_page_or_its_first_block(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, reply: Any, title: str
) -> None:
    """A bad reply must not cost the answer that it belongs to."""
    sent = replies(monkeypatch, reply)
    assert ask.suggest_title(settings, PAGE) == title
    assert "Confirmed?" in sent[0]


def test_no_title_when_the_model_is_away(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The next request tries again."""

    def fail(*_: Any, **_kw: Any) -> str:
        """Be away."""
        raise requests.ConnectionError

    monkeypatch.setattr(llm, "ask", fail)
    assert ask.suggest_title(settings, LEARNED) == ""
