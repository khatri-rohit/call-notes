"""Tests for what the window asks and gets, without a window, devices or a model."""

import json
import re
import shutil
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any, get_args

import pytest
import requests

from callnotes import audio, choices, live, log, pipeline, report, typescript, wav, window
from callnotes.apps import App
from callnotes.choices import apps_to_offer
from callnotes.config import Settings, load_settings
from callnotes.contract import Data, Event, ImprovedEvent
from callnotes.desktop import CallWatcher
from callnotes.improver import Improver
from callnotes.models import (
    BlockId,
    CallInfo,
    Change,
    Decision,
    Mode,
    Note,
    NoteId,
    Page,
    PageId,
    Point,
    Quote,
    Speaker,
    Task,
    TextBlock,
    Utterance,
    call_status,
    requote,
)
from callnotes.offer import Area, place
from callnotes.session import Idle, InCall, Picked, Speech, add_spoken, describe
from callnotes.sources import DeviceNames
from callnotes.store import Store
from callnotes.view import day, unheard
from callnotes.window import MAX_EVENTS, UI, Api, Events

ME, THEM = Speaker.ME, Speaker.THEM
NAME = PageId("2026-01-05_101500")
LINES = [Utterance(1.0, ME, "I will send the pricing text by Tuesday.")]
QUOTE = Quote(1.0, ME, "send the pricing text by Tuesday")
SEND = Note(NoteId("i1"), Task("Send text", ME, "Tuesday"), (QUOTE,))


def _wait_until(is_done: Callable[[], bool]) -> None:
    """Give another thread up to two seconds."""
    deadline = time.monotonic() + 2
    while not is_done() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert is_done()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Settings with a temporary data folder that holds one finished call."""
    settings = load_settings(tmp_path, {"CALLNOTES_DATA_DIR": str(tmp_path)})
    store = Store(settings)
    notes = (SEND, Note(NoteId("i2"), Decision("Launch <b>")))
    store.save(Page(NAME, "Launch", call=CallInfo("Cliq", None, 60), notes=notes))
    store.save_lines(NAME, LINES)
    store.add_change(NAME, Change(3, "Now using Laptop."))
    return settings


@pytest.fixture
def events() -> list[Data]:
    """What was sent to the window."""
    return []


@pytest.fixture
def api(settings: Settings, events: list[Data]) -> Api:
    """What the window can call."""
    return Api(settings, events.append)


def test_page_reaches_the_window_complete(api: Api) -> None:
    """Everything must be plain data, since it travels as JSON."""
    page = json.loads(json.dumps(api.open(NAME)))["page"]
    assert page["state"] == "page" and page["headings"][0] == "For me"
    assert [note["group"] for note in page["notes"]] == ["For me", "Decided"]
    assert page["notes"][0]["quotes"][0]["at"] == page["lines"][0]["start"]
    assert page["changes"][0]["text"] == "Now using Laptop."
    assert page["opening"][0] == ["Launch <b>", True]
    listed = json.loads(json.dumps(api.pages("launch pricing")))["pages"]
    assert [item["heading"] for item in listed] == ["Launch"]


def test_changes_are_saved_with_their_text_files_and_can_be_undone(
    api: Api, settings: Settings
) -> None:
    """notes.md must never show something else than the page."""
    assert api.tick(NAME, "i1", True)["page"]["notes"][0]["content"]["done"]
    markdown = Store(settings).folder(NAME).notes
    assert "Send text (Tuesday, done)" in markdown.read_text(encoding="utf-8")
    assert api.rename_other(NAME, "Asha")["page"]["headings"][1] == "For Asha"
    assert api.undo(NAME)["page"]["them"] == "Them"
    assert not api.undo(NAME)["page"]["notes"][0]["content"]["done"]
    assert "error" in api.undo(NAME)
    assert "done" not in markdown.read_text(encoding="utf-8")


def test_problem_is_an_answer_and_not_a_crash(api: Api) -> None:
    """The window shows it. Requests about pages outside the data folder are refused."""
    for answer in (
        api.open("missing"),
        api.open("../calls"),
        api.improve(NAME),
        api.end_call(),
    ):
        assert answer["error"]
    assert api.call_state() == {"call": None}


def test_request_is_impossible_during_a_call(api: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    """InCall has no way to ask, so nothing that is said in a call can become a command."""
    assert not hasattr(InCall, "ask") and not hasattr(InCall, "listen")
    monkeypatch.setattr(api, "_state", object.__new__(InCall))
    assert "after the call" in api.ask(NAME, "draw it")["error"]
    assert "after the call" in api.listen()["error"]


def test_answer_of_a_request_does_not_undo_what_happened_meanwhile(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The user can tick a task while the model is thinking."""
    from callnotes import session

    def slow(_: Settings, page: Page, *_rest: Any) -> TextBlock:
        """Change the page before answering."""
        Store(settings).change(page.id, lambda p: replace(p, title="Changed"))
        return TextBlock(BlockId("b1"), "answer")

    monkeypatch.setattr(session, "ask", slow)
    page = Idle(settings).ask(NAME, "x", None)
    assert page is not None
    assert page.title == "Changed" and len(page.blocks) == 1


def test_every_event_and_kind_is_known_to_the_window(
    api: Api, events: list[Data], settings: Settings
) -> None:
    """Python and the web page must agree on their words."""
    page = Store(settings).load(NAME)
    for event in (
        live.NewLine(LINES[0]),
        live.Hearing(ME, "I will"),
        live.NewNotes((), page),
        live.Status(call_status(speech_ready=True, speech_ok=True, notes_ok=True)),
        live.Trouble("x"),
        audio.Silent(ME),
        audio.HeardAgain(ME),
        audio.Switched(ME, "Laptop", True),
        pipeline.Stage.STARTING_SERVICES,
    ):
        api._on_call_event(event)
    json.dumps(events)
    assert events[2]["new"] == ["i1", "i2"]
    script = "".join(path.read_text(encoding="utf-8") for path in UI.glob("*.js"))
    for event_type in get_args(Event):
        assert f'case "{event_type.type}"' in script, event_type
    called = re.findall(
        r"""api\(['"](\w+)['"]|change\(['"](\w+)['"]|pywebview\.api\.(\w+)\(""", script
    )
    for name in {name for names in called for name in names if name}:
        assert callable(getattr(Api, name, None)), name


def test_types_for_the_window_are_up_to_date() -> None:
    """React is checked against this file, so it must say what Python really sends."""
    assert typescript.DESTINATION.read_text(encoding="utf-8") == typescript.write_types()


def test_spoken_request_waits_for_enter() -> None:
    """Stopping the microphone only fills the line. Nothing there may send it."""
    page = (UI / "page.js").read_text(encoding="utf-8")
    heard = page.partition("async function heard()")[2].partition("\n}")[0]
    assert 'api("heard"' in heard
    assert not re.search(r"\bask\(|sendLine\(|api\(\s*[\"']ask", heard)


def test_window_loads_nothing_from_the_internet() -> None:
    """The fonts are part of the app."""
    for path in (*UI.glob("*.html"), *UI.glob("*.css"), *UI.glob("*.js")):
        assert not re.search(r"https?://", path.read_text(encoding="utf-8")), path
    css = (UI / "style.css").read_text(encoding="utf-8")
    fonts = re.findall(r'url\("(.+?)"\)', css)
    assert len(fonts) == 2 and all((UI / font).exists() for font in fonts)


def test_each_call_is_offered_once() -> None:
    """Only the chosen app counts, and a recorded call needs no offer."""
    watcher = CallWatcher()
    steps: list[tuple[set[str], bool, str | None]] = [
        ({"chrome"}, False, None),
        ({"chrome", "Cliq"}, False, "Cliq"),
        ({"Cliq"}, False, None),
        (set(), False, None),
        ({"Cliq"}, True, None),
        ({"Cliq"}, False, None),
    ]
    for using, is_recording, expected in steps:
        offered = using & {"Cliq"}
        assert watcher.new_call(using, offered, is_recording=is_recording) == expected


def test_choosing_the_app_of_a_running_call_makes_no_offer() -> None:
    """The user is in the window at that moment, with Start in front of them."""
    watcher = CallWatcher()
    assert watcher.new_call({"Zoom"}, set(), is_recording=False) is None
    assert watcher.new_call({"Zoom"}, {"Zoom"}, is_recording=False) is None


@pytest.mark.parametrize(
    ("remembered", "setting", "expected"),
    [
        ("Cliq", "", {"Cliq"}),
        ("Cliq", "zoom", {"Cliq"}),  # the last choice wins over the setting
        ("chrome", "", {"chrome"}),  # chosen, although it is no call app
        ("Slack", "", set()),  # another app than the ones in a call
        (None, "zoom.exe", {"Zoom"}),
        (None, "", {"Cliq", "Zoom"}),  # nothing was ever chosen
        ("", "zoom", {"Cliq", "Zoom"}),  # every sound was chosen
    ],
)
def test_only_the_chosen_app_is_offered(
    remembered: str | None, setting: str, expected: set[str]
) -> None:
    """Other apps can use the microphone without a question about notes."""
    assert apps_to_offer(remembered, setting, {"Cliq", "Zoom", "chrome"}) == expected


def test_offer_is_at_the_top_centre_of_any_screen() -> None:
    """Also on a second screen to the left, and when Windows draws everything larger."""
    assert place(Area(0, 0, 2560, 1392), 1) == Area(1060, 24, 440, 132)
    assert place(Area(-1920, 0, 1920, 1040), 1.5) == Area(-1290, 36, 660, 198)


def test_day_is_short_and_clear() -> None:
    """The year appears only when it is another one."""
    today = date(2026, 1, 5)
    names = [
        "2026-01-05_1",
        "2026-01-04_101500-page",
        "2026-01-02_101500",
        "2025-12-24_101500",
    ]
    shown = [day(name, today) for name in names]
    assert shown == ["", "Yesterday", "Friday", "24 Dec 2025"]


def test_full_pass_keeps_touched_notes_without_repeating_them() -> None:
    """The user ticked a task during the call. The full pass finds it again in other words,
    in a transcript with other times and small changes."""
    mine = replace(SEND, is_mine=True)
    lines = [Utterance(0.6, ME, "Yes, I will send the pricing texts by Tuesday then.")]
    found = requote(QUOTE, lines)
    assert found == Quote(0.6, ME, "send the pricing texts by Tuesday")
    again = Note(
        NoteId("i1"),
        Task("Send the pricing", ME),
        (Quote(0.6, ME, "I will send the pricing texts by Tuesday"),),
    )
    other = Note(NoteId("i2"), Point("New"))
    merged = pipeline._merge((mine, Note(NoteId("i5"), Point("old"))), (again, other), lines)
    assert [(n.id, n.content.text) for n in merged] == [
        ("i1", "Send text"),
        ("i2", "New"),
    ]
    assert merged[0].quotes == (found,)
    assert requote(QUOTE, [Utterance(40, ME, LINES[0].text)]) is None
    assert requote(QUOTE, [Utterance(1, THEM, LINES[0].text)]) is None
    assert requote(QUOTE, [Utterance(1, ME, "Something else was said here.")]) is None


def test_silent_side_is_said_plainly() -> None:
    """A silent recording once looked like a call in which nothing important was said."""
    page = Page(NAME, call=CallInfo("Cursor", None, 40))
    few = [Utterance(0, THEM, "Yeah,"), Utterance(2, ME, "Yes, that is a long story.")]
    assert unheard(page, few).startswith("Almost nothing was heard from Cursor.")
    assert "microphone" in unheard(page, []) and "Nothing was heard from Cursor" in unheard(
        page, []
    )
    both = [*few, Utterance(5, THEM, "This is what we built so far.")]
    assert unheard(page, both) == ""
    # Listening to a talk without saying a word is fine when there are notes.
    assert unheard(replace(page, notes=(SEND,)), both[2:]) == ""
    assert unheard(Page(NAME), []) == ""


def test_app_is_remembered_without_live_notes(
    api: Api, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Otherwise nobody can tell later which app was silent."""
    given: list[str] = []

    def write(_settings: Settings, _call: Any, _on_event: Any, app: str, **_kw: Any) -> None:
        """Note the app instead of making notes."""
        given.append(app)

    monkeypatch.setattr(pipeline, "write_notes", write)
    api._improver.run(NAME, "Cursor", settings)
    assert given == ["Cursor"]


def test_recording_events_are_short_sentences() -> None:
    """They replace the caption, so they must say what to do or what happened."""
    say: Callable[[audio.Event], str] = describe
    assert say(audio.Switched(ME, "Laptop", True)) == "Unplugged. Now using Laptop."
    assert say(audio.Switched(THEM, "Cliq", False)) == "Now recording Cliq."
    assert say(audio.Silent(ME)).endswith("Is it muted?")
    assert report.headings(Mode.WORK, "Asha")[1] == "For Asha"


def test_bad_argument_from_the_window_is_an_answer(api: Api) -> None:
    """The window gets a sentence, not a crash, when it sends something else."""
    assert "error" in api.open(123)
    assert "error" in api.tick(NAME, "i1", "yes")
    assert "error" in api.move_node(NAME, "b1", "n1", float("nan"), 0.0)
    assert "error" in api.choose(3, "Cliq")


def test_events_do_not_pile_up_or_stop_after_a_failure() -> None:
    """A window that is closing must not stop the next events; a stalled one keeps no more."""
    events = Events()
    for number in range(MAX_EVENTS + 5):
        events.send({"type": "line", "number": number})
    seen: list[int] = []
    attempts = 0

    def run_script(script: str) -> None:
        """Fail once, as a closing window does, and then record what arrives."""
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise RuntimeError("window is closing")
        seen.append(json.loads(script[len("receive(") : -1])["number"])

    events.deliver(run_script)
    deadline = time.monotonic() + 2
    while len(seen) < MAX_EVENTS - 1 and time.monotonic() < deadline:
        time.sleep(0.01)
    # The oldest five went when the window stopped reading, and the one that failed is lost.
    assert seen == list(range(6, MAX_EVENTS + 5))


def test_full_pass_runs_once_at_a_time(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two clicks on Improve must not run two passes on the same page."""
    folder = Store(settings).folder(NAME)
    for speaker in Speaker:
        with wav.open_writer(folder.audio(speaker)) as writer:
            writer.writeframes(b"\0" * 320)
    started, release = threading.Event(), threading.Event()
    calls: list[str] = []

    def write(_settings: Settings, _call: Any, _on_event: Any, app: str, **_kw: Any) -> None:
        """Wait until the test lets the pass finish."""
        calls.append(app)
        started.set()
        release.wait(2)

    monkeypatch.setattr(pipeline, "write_notes", write)
    emitted: list[Event] = []
    improver = Improver(settings, emitted.append, lambda _page: None)
    improver.queue(NAME)
    assert started.wait(2) and improver.is_running(NAME)
    improver.queue(NAME)
    release.set()
    improver.close()
    assert calls == [""]
    assert isinstance(emitted[0], ImprovedEvent) and emitted[0].id == NAME
    assert not improver.is_running(NAME)


def test_full_pass_hides_the_inner_error(api: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    """A path or address in the exception must not reach the window."""

    def fail(*_args: Any, **_kw: Any) -> None:
        """Fail with an internal detail."""
        raise RuntimeError("C:/secret/path")

    monkeypatch.setattr(pipeline, "write_notes", fail)
    sent: list[Event] = []
    improver = Improver(api._settings, sent.append, lambda _page: None)
    improver.run(NAME, "Cursor", api._settings)
    assert isinstance(sent[0], ImprovedEvent)
    assert sent[0].problem == "The notes could not be improved. Your recording is safe."


def test_log_holds_problems_and_nothing_of_the_call(settings: Settings, tmp_path: Path) -> None:
    """Support asks for this file, so it must name the error and never the words spoken."""
    logger = log.start(tmp_path / "logs")
    log.problem(logger, "Looking for a call", OSError("device gone"))
    log.problem(logger, "Sending an event to the window", RuntimeError("window closed"))
    logger.info("Started, data in %s", settings.data_dir)
    text = (tmp_path / "logs" / "call-notes.log").read_text(encoding="utf-8")
    assert "Looking for a call: OSError: device gone" in text
    assert "Sending an event to the window: RuntimeError: window closed" in text
    assert "Started, data in" in text
    assert LINES[0].text not in text and SEND.content.text not in text


def test_search_returns_the_spoken_sentence(api: Api) -> None:
    """Not only the page that it is on."""
    found = api.search("pricing")
    assert found["hits"][0]["text"] == LINES[0].text


def test_open_tasks_come_from_the_pages(api: Api) -> None:
    """Ticking one uses the same function as the page."""
    Store(api._settings).save(
        Page(
            PageId("2026-12-20_101500"),
            "Later",
            notes=(Note(NoteId("i1"), Task("Send text", ME, "Wed")),),
        )
    )
    tasks = api.open_tasks()
    assert tasks["mine"][0]["text"] == "Send text"
    ticked = api.tick(tasks["mine"][0]["page"], tasks["mine"][0]["note"], True)
    assert "error" not in ticked
    assert api.open_tasks()["mine"] == []


def test_home_lists_are_moved_and_pinned_in_their_own_mode(api: Api) -> None:
    """The other mode has its own order, and a search keeps its own."""
    for number in ("01", "02"):
        page = Page(
            PageId(f"2026-12-{number}_101500"),
            f"Page {number}",
            notes=(Note(NoteId("i1"), Task(f"Task {number}", ME)),),
        )
        api._store.save(page)

    def tasks() -> list[str]:
        """The tasks from top to bottom, with a star for a pin."""
        shown = api.open_tasks(True)["mine"]
        return [task["text"] + ("*" if task["is_pinned"] else "") for task in shown]

    before = tasks()
    assert before[:2] == ["Task 02", "Task 01"]
    key = api.open_tasks(True)["mine"][1]["key"]
    assert api.pin_at_home("mine", key, True) == {"list": "mine"}
    assert tasks()[0] == "Task 01*"
    assert api.undo_at_home() == {}
    assert tasks() == before
    oldest = api.pages()["pages"][-1]["id"]
    api.pin_at_home("pages", oldest, True)
    assert api.pages()["pages"][0]["id"] == oldest
    assert [page["heading"] for page in api.pages("page")["pages"]] == ["Page 02", "Page 01"]
    for wrong in (("nowhere", key, True), ("mine", "gone", True), ("mine", key, "yes")):
        assert "error" in api.pin_at_home(*wrong)
    api.switch_mode("personal")
    assert "error" in api.undo_at_home()


def test_stopped_request_changes_nothing(
    api: Api, events: list[Data], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its answer must neither appear now nor be found on the page later."""
    from callnotes import session

    started, released = threading.Event(), threading.Event()

    def slow(*_args: Any) -> TextBlock:
        """Wait until Stop has run."""
        started.set()
        released.wait(2)
        return TextBlock(BlockId("b1"), "a table")

    monkeypatch.setattr(session, "ask", slow)
    before = api._store.load(NAME)
    assert api.ask(NAME, "a table") == {}
    assert started.wait(1)
    assert api.stop_ask() == {}
    released.set()
    time.sleep(0.3)
    assert not any(event.get("type") == "asked" for event in events)
    assert api._store.load(NAME) == before


def test_settings_page_hides_the_key(api: Api) -> None:
    """The window can show whether a key is stored, never the key itself."""
    view = api.settings_page()
    assert view["has_api_key"] is False
    assert "hush" not in json.dumps(view)


def test_scripts_of_the_window_do_not_replace_each_other() -> None:
    """They share one global scope. A second function of the same name wins without an error,
    which once drew "undefined" instead of three settings."""
    names = [
        name
        for script in UI.glob("*.js")
        for name in re.findall(
            r"^(?:async )?(?:function|const|let) (\w+)",
            script.read_text(encoding="utf-8"),
            re.MULTILINE,
        )
    ]
    assert len(names) > 50
    assert {name for name in names if names.count(name) > 1} == set()


@pytest.mark.parametrize(
    ("before", "said", "together"),
    [
        ("", "Make a table.", "Make a table."),
        ("Make a table.", "With three plans.", "Make a table with three plans."),
        ("Make a table with...", "three plans.", "Make a table with three plans."),
        ("Make a table of", "The three plans.", "Make a table of The three plans."),
        ("Make a table.", "Priya is the owner.", "Make a table. Priya is the owner."),
        ("Ek table banao.", "Aur usme price dikhao.", "Ek table banao aur usme price dikhao."),
        ("Is it ready?", "And who tests it?", "Is it ready? And who tests it?"),
        ("typed by hand ", "  and spoken.", "typed by hand and spoken."),
    ],
)
def test_speech_goes_on_where_the_line_ends(before: str, said: str, together: str) -> None:
    """A request takes a few breaths, and a name keeps its capital letter."""
    assert add_spoken(before, said) == together


def test_each_time_you_speak_adds_to_the_line(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When nothing was heard the answer is blank, so the window keeps what it has."""
    words = ["Make a table.", "With three plans.", "", "And mark the cheapest."]

    class Said(Speech):
        """A microphone that heard the next words."""

        def __init__(self) -> None:
            """Open nothing."""

        def finish(self) -> str:
            """Return what was said."""
            return words.pop(0)

    line = ""
    answers = []
    for _ in range(4):
        monkeypatch.setattr(api, "_speech", Said())
        answers.append(api.heard(line)["text"])
        line = answers[-1] or line
    assert answers[2] == ""
    assert line == "Make a table with three plans and mark the cheapest."
    assert "error" in api.heard(5)


def test_a_slow_list_of_models_does_not_look_like_no_answer(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ollama answers at once, but listing many models took it 2 seconds."""

    def get(url: str, **_: Any) -> None:
        """Be too slow for the list, as with many models."""
        if url.endswith("/api/tags"):
            raise requests.Timeout

    monkeypatch.setattr(requests, "get", get)
    assert window._notes_ready(settings)


def test_react_does_not_escape_text_that_it_escapes_itself() -> None:
    """ "Q&A" was shown as "Q&amp;A", and correcting such a note would have saved that."""
    source = Path(__file__).parents[1] / "web" / "src"
    components = list(source.rglob("*.tsx"))
    assert components
    for path in components:
        assert not re.search(r"\besc\(", path.read_text(encoding="utf-8")), path.name


def test_settings_saved_during_a_call_are_used_after_it(
    api: Api, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The page shows them at once, and the running call keeps its own."""
    later = replace(settings, your_name="Priya")
    monkeypatch.setattr(window, "save_profile", lambda *_, **_kw: None)
    monkeypatch.setattr(window, "load_settings", lambda: later)
    monkeypatch.setattr(api, "is_in_call", lambda: True)
    answer = api.save_settings({"YOUR_NAME": "Priya"})
    assert answer["applied"] == "next" and answer["settings"]["your_name"] == "Priya"
    assert api._settings.your_name == ""
    call = object.__new__(InCall)
    monkeypatch.setattr(api, "_end_call", lambda: call)
    monkeypatch.setattr(InCall, "page", NAME)
    monkeypatch.setattr(call, "picked", Picked("Cliq", "", ""), raising=False)
    assert api._finish_call()
    assert api._settings.your_name == "Priya"


def test_modes_never_show_each_others_pages(api: Api, settings: Settings) -> None:
    """Search, lists and tasks each read the pages in their own way."""
    assert api.current_mode() == {"mode": "work"}
    assert api.switch_mode("personal") == {"mode": "personal"}
    assert api.pages()["pages"] == [] and api.search("pricing")["hits"] == []
    assert api.open_tasks()["mine"] == [] and "error" in api.open(NAME)
    assert api.add_topic("  Rust   ownership ") == {}
    assert api.open_tasks()["mine"][0]["text"] == "Rust ownership"
    api.switch_mode("work")
    assert [page["heading"] for page in api.pages()["pages"]] == ["Launch"]
    assert api.search("ownership")["hits"] == []
    assert [task["text"] for task in api.open_tasks(True)["mine"]] == ["Send text"]
    assert not (settings.data_dir / "personal" / "calls").exists()


def test_mode_and_its_choices_are_remembered(api: Api, settings: Settings) -> None:
    """The app for a lesson is another one than the app for a call."""
    choices.save(settings, choices.Remembered("Cliq"))
    api.switch_mode("personal")
    assert choices.load(api._settings) == choices.Remembered()
    choices.save(api._settings, choices.Remembered("chrome"))
    assert choices.load(settings).app == "Cliq"
    assert choices.load_mode(settings) is Mode.PERSONAL
    (settings.data_dir / choices.MODE_FILE).write_text("nonsense", encoding="utf-8")
    assert choices.load_mode(settings) is Mode.WORK
    assert "error" in api.switch_mode("nonsense")


def test_mode_cannot_change_while_recording(api: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    """The rest of the call would be looked for in the wrong place."""
    monkeypatch.setattr(api, "_state", object.__new__(InCall))
    assert "End the recording" in api.switch_mode("personal")["error"]
    assert api.mode is Mode.WORK


def test_saving_settings_keeps_the_mode(
    api: Api, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Settings are read again from files that do not know the mode."""
    monkeypatch.setattr(window, "save_profile", lambda *_, **_kw: None)
    monkeypatch.setattr(window, "load_settings", lambda: replace(settings, your_name="Priya"))
    api.switch_mode("personal")
    api.save_settings({"YOUR_NAME": "Priya"})
    assert api._settings.your_name == "Priya" and api.mode is Mode.PERSONAL


def test_topic_gets_a_page_that_takes_notes(api: Api) -> None:
    """Two topics added in the same second must both be kept."""
    api.switch_mode("personal")
    api.add_topic("Closures")
    api.add_topic("Generators")
    assert "error" in api.add_topic("  ")
    tasks = api.open_tasks()["mine"]
    assert {task["heading"] for task in tasks} == {"Closures", "Generators"}
    page = api.open(tasks[0]["page"])["page"]
    assert page["mode"] == "personal" and page["opening"] == []
    page = api.add_note(page["id"], "Yield: pauses a function")["page"]
    page = api.add_task(page["id"], "Read about send")["page"]
    assert [note["group"] for note in page["notes"]] == ["To learn", "Key ideas", "To learn"]
    assert page["opening"][0][0] == "1 key idea. "


def test_answer_reaches_its_page_after_switching(
    api: Api, events: list[Data], settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The words of a request are never lost, but the other mode does not show them."""
    from callnotes import session

    def slow(*_: Any) -> TextBlock:
        """Go to the other mode before answering."""
        api.switch_mode("personal")
        return TextBlock(BlockId("b1"), "answer")

    monkeypatch.setattr(session, "ask", slow)
    assert api.ask(NAME, "x") == {}
    _wait_until(lambda: not api._requests)
    assert not any(event["type"] == "asked" for event in events)
    assert len(Store(settings).load(NAME).blocks) == 1


def test_calls_of_both_modes_are_finished_after_a_restart(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The window opens in one of them, and the other must not wait for that."""
    done: list[tuple[Mode, str]] = []
    unfinished = Page(PageId("2026-01-06_090000"), call=CallInfo("", None, 1, is_final=False))
    for mode in Mode:
        store = Store(replace(settings, mode=mode))
        store.save(unfinished)
        for speaker in Speaker:
            with wav.open_writer(store.folder(unfinished.id).audio(speaker)) as writer:
                writer.writeframes(b"\0" * 320)

    def write(used: Settings, call: Any, *_: Any, **_kw: Any) -> None:
        """Remember which recording was used."""
        done.append((used.mode, call.folder.parent.parent.name))

    monkeypatch.setattr(pipeline, "write_notes", write)
    improver = Improver(settings, lambda _event: None, lambda _page: None)
    improver.resume()
    improver.close()
    assert (Mode.PERSONAL, "personal") in done
    assert len(done) == 2


def test_open_call_app_is_not_suggested_for_a_lesson(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Recording it would miss the video. What was chosen for lessons still counts."""
    monkeypatch.setattr("callnotes.apps.list_apps", lambda: [App("Cliq", 1)])
    monkeypatch.setattr("callnotes.apps.apps_using_microphone", lambda: {"Cliq"})
    monkeypatch.setattr("callnotes.sources.device_names", lambda **_: DeviceNames("", ()))
    monkeypatch.setattr(window, "_ready_line", lambda *_: ("Ready.", False))
    assert api.start_page()["app"] == "Cliq"
    api.switch_mode("personal")
    assert api.start_page()["app"] == ""
    assert api.choose("app", "chrome")["app"] == "chrome"
    api.switch_mode("work")
    assert api.start_page()["app"] == "Cliq"


def files_of(folder: Path) -> dict[str, bytes]:
    """Read every file of a page, by its place in the folder."""
    return {
        str(path.relative_to(folder)): path.read_bytes()
        for path in folder.rglob("*")
        if path.is_file()
    }


def test_moved_page_takes_everything_along_and_back(api: Api, settings: Settings) -> None:
    """The recording, the conversation and what can be undone belong to it."""
    api.tick(NAME, "i1", True)
    home = settings.data_dir / "calls" / NAME
    (home / "me.wav").write_bytes(b"sound")
    before = files_of(home)
    assert api.move_page(NAME, "personal") == {}
    assert "error" in api.open(NAME) and not home.exists()
    api.switch_mode("personal")
    page = api.open(NAME)["page"]
    assert [note["group"] for note in page["notes"]] == ["To learn", "Decided"]
    assert page["can_undo"] and page["lines"]
    assert api.pages()["pages"][0]["about"].startswith("Launch <b>.")
    assert api.move_page(NAME, "work") == {}
    assert files_of(home) == before


def test_copy_and_original_live_and_die_apart(
    api: Api, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Deleting or changing one must never touch the other."""
    monkeypatch.setattr("callnotes.store.recycle", shutil.rmtree)
    assert api.copy_page(NAME, "personal") == api.copy_page(NAME, "personal") == {}
    api.switch_mode("personal")
    first, second = (page["id"] for page in api.pages()["pages"])
    assert len({NAME, first, second}) == 3  # events name a page, so names are never shared
    api.tick(first, "i1", True)
    assert api.delete(second) == {}
    api.switch_mode("work")
    assert not api.open(NAME)["page"]["notes"][0]["content"]["done"]
    assert api.delete(NAME) == {}
    api.switch_mode("personal")
    copied = api.open(first)["page"]
    assert copied["notes"][0]["content"]["done"] and copied["lines"]
    assert Store(api._settings).folder(PageId(first)).started is not None


def test_moving_never_replaces_a_page(api: Api, settings: Settings) -> None:
    """One with the same name can come back from the recycle bin."""
    personal = Store(replace(settings, mode=Mode.PERSONAL))
    personal.save(Page(NAME, "Another", call=CallInfo("", None, 1)))
    assert api.move_page(NAME, "personal") == {}
    assert {info.page.title for info in personal.list() if info.page} == {"Launch", "Another"}


def test_page_in_use_stays_where_it_is(api: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    """Something is still writing to it, and would not find it any more."""
    assert "error" in api.move_page(NAME, "work")
    assert "error" in api.move_page("missing", "personal")
    monkeypatch.setitem(api._requests, NAME, object.__new__(window._Request))
    assert "Wait for the answer" in api.move_page(NAME, "personal")["error"]
    monkeypatch.setattr(api._improver, "is_running", lambda _page: True)
    for answer in (api.move_page(NAME, "personal"), api.copy_page(NAME, "personal")):
        assert "Wait until the notes" in answer["error"]
    monkeypatch.setattr(api._improver, "is_running", lambda _page: False)
    monkeypatch.setattr(api, "_state", object.__new__(InCall))
    monkeypatch.setattr(InCall, "page", NAME)
    assert "End the call" in api.move_page(NAME, "personal")["error"]
    assert Store(api._settings).has_page(NAME)


def test_copy_that_fails_leaves_nothing_behind(
    api: Api, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Such as when the disk is full in the middle of a recording."""

    def fail(_source: Path, target: Path) -> None:
        """Write a part, and stop."""
        target.mkdir(parents=True)
        raise OSError("disk full")

    monkeypatch.setattr("callnotes.store.shutil.copytree", fail)
    assert "error" in api.copy_page(NAME, "personal")
    assert not files_of(settings.data_dir / "personal")
    assert not list((settings.data_dir / "personal").iterdir())
    assert Store(settings).has_page(NAME)


def test_several_pages_are_asked_at_the_same_time(
    api: Api, events: list[Data], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each answer goes to its own page, and stopping one leaves the other."""
    from callnotes import session

    other, stopped = PageId("2026-01-06_090000-page"), PageId("2026-01-07_090000-page")
    for name in (other, stopped):
        api._store.save(Page(name, name))
    together, release = threading.Barrier(4), threading.Event()

    def slow(_: Settings, page: Page, *_rest: Any) -> TextBlock:
        """Answer only once all three are asked."""
        together.wait(2)
        release.wait(2)
        return TextBlock(BlockId("b1"), f"about {page.id}")

    monkeypatch.setattr(session, "ask", slow)
    for name in (NAME, other, stopped):
        assert api.ask(name, "summarize") == {}
    together.wait(2)
    assert {item["id"] for item in api.work()["work"]} == {NAME, other, stopped}
    assert api.stop_ask(stopped) == {}
    release.set()
    _wait_until(lambda: not api._requests)
    _wait_until(lambda: sum(event["type"] == "asked" for event in events) == 2)
    for name in (NAME, other):
        block = api._store.load(name).blocks[0]
        assert isinstance(block, TextBlock) and block.text == f"about {name}"
    assert api._store.load(stopped).blocks == ()
    assert events[-1] == {"type": "work", "work": []}


def test_first_request_names_a_page_without_a_title(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One Undo takes back both. A title that is there stays, and so does one that the user
    writes while the model thinks."""
    from callnotes import session

    def name_it(_: Settings, page: Page) -> str:
        """Give a title, while the user renames one of the pages."""
        if page.id == busy:
            api.rename(busy, "Mine")
        return "Joins"

    monkeypatch.setattr(session, "ask", lambda *_: TextBlock(BlockId("b1"), "x"))
    monkeypatch.setattr(session, "suggest_title", name_it)
    blank, busy = PageId("2026-01-06_090000-page"), PageId("2026-01-07_090000-page")
    for page in (blank, busy):
        api._store.save(Page(page))
    for page in (blank, busy, NAME):
        api.ask(page, "explain joins")
    _wait_until(lambda: not api._requests)
    titles = [api._store.load(page).title for page in (blank, busy, NAME)]
    assert titles == ["Joins", "Mine", "Launch"]
    assert not api._store.load(blank).title_is_mine  # the full pass may still find a better one
    undone = api.undo(blank)["page"]
    assert (undone["title"], undone["blocks"]) == ("", [])


def test_running_request_says_which_part_it_changes(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The window locks that part. Work has no requests about notes."""
    from callnotes import session

    release = threading.Event()

    def slow(*_: Any) -> TextBlock:
        """Answer when told to."""
        release.wait(2)
        return TextBlock(BlockId("b1"), "x")

    def part() -> tuple[Any, list[str]]:
        """Return the block and the headings in work."""
        (running,) = api.work()["work"]
        return running["block"], list(running["groups"])

    monkeypatch.setattr(session, "ask", slow)
    api.ask(NAME, "update key ideas")
    assert part() == (None, [])
    api.ask(NAME, "update key ideas", "b1")
    assert part() == ("b1", [])
    api.stop_ask(NAME)
    assert api.move_page(NAME, "personal") == {}
    api.switch_mode("personal")
    api.ask(NAME, "update key ideas")
    assert part() == (None, ["Key ideas"])
    release.set()
    _wait_until(lambda: not api._requests)


def test_question_about_several_pages_makes_a_page_with_proof(
    api: Api, events: list[Data], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only words that are really there count as a source, and no page is changed."""
    from callnotes import llm

    reply = {
        "text": "You send the text by Tuesday.",
        "sources": [
            {"number": 1, "quote": "Send the pricing text by Tuesday"},
            {"number": 1, "quote": "the price is a million"},
            {"number": 9, "quote": "pricing"},
        ],
    }
    monkeypatch.setattr(llm, "ask", lambda *_a, **_k: json.dumps(reply))
    before = api._store.load(NAME)
    name = api.ask_all("What about the pricing?")["id"]
    _wait_until(lambda: any(event["type"] == "asked" for event in events))
    asked = next(event for event in events if event["type"] == "asked")
    assert asked["id"] == name and asked["is_question"]
    text, table = asked["page"]["blocks"]
    assert text["text"] == "You send the text by Tuesday."
    assert [row[1:] for row in table["rows"]] == [["Send the pricing text by Tuesday", NAME]]
    assert asked["page"]["title"] == "What about the pricing?"
    assert api._store.load(NAME) == before


def test_answer_without_proof_says_so(api: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    """The user must see that it could be invented."""
    from callnotes import ask, llm

    reply = {"text": "Yes.", "sources": [{"number": 1, "quote": "invented words"}]}
    monkeypatch.setattr(llm, "ask", lambda *_a, **_k: json.dumps(reply))
    page = api._store.load(NAME)
    (block,) = ask.answer(api._settings, [(page, LINES)], "Is it?")
    assert isinstance(block, TextBlock) and ask.UNPROVEN in block.text


def test_failed_question_leaves_no_page(
    api: Api, events: list[Data], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The words come back to the line, so an empty page would only be in the way."""
    from callnotes import llm

    monkeypatch.setattr(llm, "ask", lambda *_a, **_k: "no JSON")
    count = len(api._store.list())
    assert "id" in api.ask_all("What now?", [NAME])
    _wait_until(lambda: any(event["type"] == "ask_failed" for event in events))
    assert len(api._store.list()) == count
    assert "error" in api.ask_all(" ")
    assert "error" in api.ask_all("What?", ["missing"])


def test_note_moves_to_another_heading_and_back(api: Api) -> None:
    """A moved task becomes a decision, undo gives its deadline back, and redo moves again."""
    page = api.move_note(NAME, "i1", "Decided")["page"]
    note = next(note for note in page["notes"] if note["id"] == "i1")
    assert (note["group"], note["content"]["kind"]) == ("Decided", "decision")
    assert api._store.load(NAME).notes[-1].is_mine
    page = api.undo(NAME)["page"]
    note = next(note for note in page["notes"] if note["id"] == "i1")
    assert note["content"]["deadline"] == "Tuesday"
    assert page["can_redo"]
    page = api.redo(NAME)["page"]
    assert not page["can_redo"] and page["can_undo"]
    assert "error" in api.move_note(NAME, "i1", "No such heading")
    assert "error" in api.move_note(NAME, "i99", "Decided")


def test_sections_keep_their_order_in_one_mode(api: Api, settings: Settings) -> None:
    """The order counts for every page, also with another name, and not for Personal."""
    page = api.move_section(NAME, "Decided", "For me")["page"]
    assert page["headings"][:2] == ["Decided", "For me"]
    api.rename_other(NAME, "Asha")
    page = api.move_section(NAME, "For Asha", None)["page"]
    assert page["headings"][0] == "Decided" and page["headings"][-1] == "For Asha"
    personal = replace(settings, mode=Mode.PERSONAL)
    assert choices.order_sections(personal, ["a", "b"]) == ["a", "b"]
    (settings.data_dir / choices.SECTIONS_FILE).write_text("[0, 0, 7]", encoding="utf-8")
    assert api.open(NAME)["page"]["headings"][0] == "For me"


def test_line_stays_where_it_was_put(api: Api, settings: Settings) -> None:
    """At first it is at the bottom, and a wrong place changes nothing."""
    assert api.notch_place() == {"place": "bottom"}
    assert api.move_notch("top-right") == {"place": "top-right"}
    assert "error" in api.move_notch("somewhere")
    assert choices.load_place(settings) is choices.Place.TOP_RIGHT
