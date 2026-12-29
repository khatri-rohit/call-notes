"""Tests for making notes, with fixed replies instead of a model. All speech is made up."""

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
import requests

from callnotes import llm, update
from callnotes.config import Settings, load_settings
from callnotes.models import (
    CallNotesError,
    Decision,
    Mode,
    Note,
    NoteId,
    Notes,
    Point,
    Question,
    Quote,
    Speaker,
    Task,
    Utterance,
)
from callnotes.update import (
    PART_CHARS,
    PART_LINES,
    apply_reply,
    build_prompt,
    build_request,
    split_lines,
    update_all,
)

ME, THEM = Speaker.ME, Speaker.THEM
LINES = [
    Utterance(0.0, ME, "I will send the pricing text by Tuesday."),
    Utterance(6.5, THEM, "Who writes the help pages?"),
    Utterance(12.0, ME, "Sorry, Wednesday is better for me."),
    Utterance(18.0, THEM, "Ravi can write them."),
]
PRICING = Note(
    NoteId("i1"),
    Task("Send the pricing text", ME, "Tuesday"),
    (Quote(0.0, ME, "send the pricing text by Tuesday"),),
)
HELP = Note(NoteId("i2"), Question("Who writes the help pages?"))
NOTES: Notes = (PRICING, HELP)


def item(**fields: Any) -> dict[str, Any]:
    """Build an item of a reply, as the prompt asks for it."""
    blank = {
        "kind": "point",
        "text": "",
        "owner": "",
        "deadline": "",
        "done": False,
        "line": 1,
        "quote": "",
    }
    return blank | fields


def reply(**lists: Any) -> str:
    """Build a reply of the model."""
    return json.dumps({"title": "", "new": [], "changed": [], "answered": []} | lists)


def test_new_notes_get_their_exact_words() -> None:
    """A code fence, odd capitals and a line number as text must not matter."""
    found = item(
        kind="Task",
        text="Write help pages",
        owner="them",
        line="[4]",
        quote="ravi can write them",
    )
    result = apply_reply(
        NOTES, LINES, f"Sure:\n```json\n{reply(title='Help', new=[found])}\n```"
    )
    assert result.title == "Help"
    assert result.notes == (
        *NOTES,
        Note(
            NoteId("i3"),
            Task("Write help pages", THEM),
            (Quote(18.0, THEM, "Ravi can write them"),),
        ),
    )


@pytest.mark.parametrize(
    ("line", "quote"),
    [(4, "Ravi will write them"), (3, "Ravi can write them"), (9, "x"), (0, "x")],
)
def test_note_with_a_wrong_quote_is_kept_but_marks_nothing(line: int, quote: str) -> None:
    """Changed words, or the wrong line, must never be shown as something that was said."""
    found = item(text="Ravi helps", line=line, quote=quote)
    note = apply_reply((), LINES, reply(new=[found])).notes[0]
    assert note.content == Point("Ravi helps") and not note.quotes


def test_changed_deadline_keeps_the_earlier_one_and_both_quotes() -> None:
    """Why? shows both moments. Fields that the model left out stay as they were."""
    change = {
        "id": "i1",
        "deadline": "Wednesday",
        "line": 3,
        "quote": "Wednesday is better",
    }
    task, _ = apply_reply(NOTES, LINES, reply(changed=[change])).notes
    assert task.content == Task("Send the pricing text", ME, "Wednesday", "Tuesday")
    assert [quote.at for quote in task.quotes] == [0.0, 12.0]


def test_finished_task_is_ticked_and_stays_so() -> None:
    """It can be finished in the same lines or in later ones. A correction does not undo it."""
    new = item(kind="task", text="Ask Ravi", owner="Me", done=True)
    finished = {"id": "i1", "done": True, "line": 3, "quote": "Wednesday is better"}
    first, _, third = apply_reply(NOTES, LINES, reply(new=[new], changed=[finished])).notes
    assert first.content == Task("Send the pricing text", ME, "Tuesday", done=True)
    assert len(first.quotes) == 2 and third.content == Task("Ask Ravi", ME, done=True)
    correction = {"id": "i1", "deadline": "Friday", "done": False}
    again = apply_reply((first,), LINES, reply(changed=[correction])).notes[0]
    assert again.content == Task("Send the pricing text", ME, "Friday", "Tuesday", done=True)


def test_change_that_changes_nothing_adds_no_quote() -> None:
    """Confirming a plan is no second moment."""
    same = item(id="i1", kind="task", text="Send the pricing text", owner="Me", line=3)
    same |= {"deadline": "Tuesday", "quote": "Wednesday is better for me"}
    assert apply_reply(NOTES, LINES, reply(changed=[same])).notes == NOTES


def test_answered_question_is_no_longer_open() -> None:
    """The answer's words are added to it."""
    answer = {"id": "i2", "line": 4, "quote": "Ravi can write them."}
    note = apply_reply(NOTES, LINES, reply(answered=[answer])).notes[1]
    assert note.content == Question("Who writes the help pages?", is_answered=True)
    assert note.quotes == (Quote(18.0, THEM, "Ravi can write them"),)


def test_unknown_ids_and_useless_items_are_ignored() -> None:
    """The model sometimes changes an id that does not exist."""
    result = apply_reply(
        NOTES,
        LINES,
        reply(
            changed=[item(id="i9", text="x"), {"text": "no id"}, None],
            answered=[{"id": "i9"}, {"id": "i1"}],
            new=[
                "text",
                item(text="  "),
                item(kind="question", text="who writes the help pages"),
            ],
        ),
    )
    assert result.notes == NOTES


def test_locked_note_stays_as_the_user_left_it() -> None:
    """The app refuses the change itself, so this does not depend on the model."""
    mine = Note(NoteId("i7"), Question("Who writes help?"), is_mine=True)
    result = apply_reply(
        (mine,),
        LINES,
        reply(
            changed=[item(id="i7", text="Changed")],
            answered=[{"id": "i7", "line": 4, "quote": "Ravi"}],
            new=[item(kind="question", text="Who writes help?"), item(text="Other")],
        ),
    )
    assert result.notes == (mine, Note(NoteId("i8"), Point("Other")))


@pytest.mark.parametrize(
    "bad", ["sorry, no", "{broken}", "{}", '{"title": "x"}', '{"new": "x"}']
)
def test_unusable_reply_is_refused(bad: str) -> None:
    """It must become a clear error, never notes that look complete."""
    with pytest.raises(CallNotesError):
        apply_reply(NOTES, LINES, bad)


def test_request_numbers_every_line_and_marks_locked_notes() -> None:
    """The numbers must lead back to the right line, also for the earlier ones."""
    notes = (PRICING, Note(NoteId("i3"), Decision("Launch"), is_mine=True))
    assert json.loads(build_request(notes, LINES[:1], LINES[1:2])) == {
        "notes": [
            {
                "id": "i1",
                "kind": "task",
                "text": "Send the pricing text",
                "owner": "Me",
                "deadline": "Tuesday",
                "done": False,
            },
            {"id": "i3", "kind": "decision", "text": "Launch", "locked": True},
        ],
        "earlier_lines": ["[1] Me: I will send the pricing text by Tuesday."],
        "new_lines": ["[2] Them: Who writes the help pages?"],
    }


def test_prompt_uses_name_and_language(tmp_path: Path) -> None:
    """Without a name, the prompt must not mention one."""
    changed = {"CALLNOTES_YOUR_NAME": "Sam", "CALLNOTES_SUMMARY_LANGUAGE": "Hindi"}
    prompt = build_prompt(load_settings(tmp_path, changed))
    assert "is called Sam" in prompt and "in Hindi" in prompt
    plain = build_prompt(load_settings(tmp_path, {}))
    assert "is called" not in plain and "mishears" not in plain
    terms = {"CALLNOTES_VOCABULARY": "Priya, Kubernetes"}
    assert "Priya, Kubernetes" in build_prompt(load_settings(tmp_path, terms))


def test_long_call_is_split_without_losing_lines() -> None:
    """Many short lines and a few very long ones must both fit."""
    short = [Utterance(i, ME, "yes") for i in range(PART_LINES * 2 + 1)]
    assert [end - start for start, end in split_lines(short)] == [
        PART_LINES,
        PART_LINES,
        1,
    ]
    long = [Utterance(i, ME, "x" * (PART_CHARS // 2)) for i in range(5)]
    assert list(split_lines(long)) == [(0, 2), (2, 4), (4, 5)]
    assert not list(split_lines([]))


def test_parts_build_on_each_other(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Each part must see the notes of the one before, and a few of its lines."""
    lines = [Utterance(i, ME, f"line {i}") for i in range(PART_LINES + 2)]
    requests: list[dict[str, Any]] = []

    def answer(_: Settings, _prompt: str, text: str, _schema: Any, **_kw: Any) -> str:
        """Note the last line of each part."""
        requests.append(json.loads(text))
        number, _, words = requests[-1]["new_lines"][-1].partition(" Me: ")
        title = f"Part {len(requests)}"
        return reply(title=title, new=[item(text=words, line=number, quote=words)])

    monkeypatch.setattr(llm, "ask", answer)
    seen: list[tuple[int, int]] = []
    result = update_all(
        load_settings(tmp_path, {}),
        (),
        lines,
        lambda number, total: seen.append((number, total)),
    )
    assert seen == [(1, 2), (2, 2)] and result.title == "Part 2"
    assert len(requests[1]["earlier_lines"]) == update.EARLIER_LINES
    assert [note["id"] for note in requests[1]["notes"]] == ["i1"]
    assert [note.quotes[0].at for note in result.notes] == [
        PART_LINES - 1,
        PART_LINES + 1,
    ]


def test_reply_that_does_not_fit_is_asked_for_in_halves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A call in which very much was agreed must still get its notes."""

    def answer(_: Settings, _prompt: str, text: str, _schema: Any, **_kw: Any) -> str:
        """Fit only one line's note into a reply."""
        new = json.loads(text)["new_lines"]
        if len(new) > 1:
            raise llm.ReplyTooLong("too long")
        number, _, words = new[0].partition(": ")
        return reply(new=[item(text=words, line=number.split("]")[0], quote=words)])

    monkeypatch.setattr(llm, "ask", answer)
    notes = update.update(load_settings(tmp_path, {}), (), [], LINES).notes
    assert [note.quotes[0].at for note in notes] == [line.start for line in LINES]


def test_a_reply_in_the_wrong_form_does_not_cost_the_whole_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same question can give the same bad answer, so it is asked in two halves."""
    asked: list[int] = []

    def answer(_: Any, _prompt: str, text: str, *_rest: Any, **_kw: Any) -> str:
        """Fail once, in the second part of the call."""
        asked.append(len(json.loads(text)["new_lines"]))
        return "Sorry." if len(asked) == 2 else reply()

    monkeypatch.setattr(llm, "ask", answer)
    lines = [Utterance(n, ME, f"line {n}") for n in range(PART_LINES + 10)]
    update_all(load_settings(tmp_path, {}), (), lines, lambda *_: None)
    assert asked == [PART_LINES, 10, 5, 5]


def test_a_model_that_never_answers_well_is_an_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Asking in ever smaller parts must end."""
    monkeypatch.setattr(llm, "ask", lambda *_, **_kw: "Sorry.")
    with pytest.raises(CallNotesError, match="valid JSON"):
        update_all(load_settings(tmp_path, {}), (), LINES, lambda *_: None)


def test_a_provider_that_is_busy_for_a_moment_does_not_cost_the_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Otherwise the whole call would be transcribed again."""
    monkeypatch.setattr(update, "RETRY_SECONDS", 0)
    problems: list[Exception] = [llm.ModelBusy("503"), requests.ConnectionError()]

    def answer(*_: Any, **_kw: Any) -> str:
        """Fail twice, then answer."""
        if problems:
            raise problems.pop()
        return reply(new=[item(text="Saved")])

    monkeypatch.setattr(llm, "ask", answer)
    result = update_all(load_settings(tmp_path, {}), (), LINES, lambda *_: None)
    assert [note.content.text for note in result.notes] == ["Saved"]


def test_lesson_has_no_decisions_or_tasks_of_others(tmp_path: Path) -> None:
    """A model can still send them. Their text is kept, in the kinds that a lesson has."""
    new = [
        item(kind="decision", text="Index: a sorted copy"),
        item(kind="task", text="Read the chapter", owner="Teacher"),
    ]
    idea, task = apply_reply((), LINES, reply(new=new), Mode.PERSONAL).notes
    assert idea.content == Point("Index: a sorted copy")
    assert task.content == Task("Read the chapter", ME)
    learning = replace(load_settings(tmp_path, {}), mode=Mode.PERSONAL)
    assert "study notes" in build_prompt(learning)
