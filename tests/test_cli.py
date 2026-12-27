"""Tests for the commands that find and show notes. All notes are made up."""

import sys
from pathlib import Path

import pytest

from callnotes import cli, clipboard, services
from callnotes.config import load_settings
from callnotes.models import CallInfo, Decision, Note, NoteId, Page, PageId
from callnotes.store import Store


@pytest.fixture
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Store:
    """A temporary data folder with one page, one older call and one interrupted call."""
    monkeypatch.setenv("CALLNOTES_DATA_DIR", str(tmp_path))
    store = Store(load_settings())
    notes = (Note(NoteId("i1"), Decision("Launch on 27 January")),)
    call = CallInfo("Cliq", None, 5)
    store.save(Page(PageId("2026-01-05_101500"), "Website launch", call=call, notes=notes))
    for name, file in (("2026-01-04_101500", "notes.md"), ("2026-01-06_101500", "me.wav")):
        folder = store.folder(PageId(name)).folder
        folder.mkdir()
        (folder / file).write_text("Budget is fine", encoding="utf-8")
    return store


def run(monkeypatch: pytest.MonkeyPatch, *command: str) -> None:
    """Run one command, as if it was typed."""
    monkeypatch.setattr(sys, "argv", ["callnotes", *command])
    cli.main()


def test_list_shows_every_kind(
    store: Store, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The newest comes first, and words narrow it down."""
    run(monkeypatch, "list")
    assert capsys.readouterr().out.splitlines() == [
        "2026-01-06_101500   (not finished: a recording without notes)",
        "2026-01-05_101500   Website launch",
        "2026-01-04_101500   (older notes, text only)",
    ]
    run(monkeypatch, "list", "27", "january")
    assert capsys.readouterr().out == "2026-01-05_101500   Website launch\n"
    run(monkeypatch, "list", "nothing")
    assert capsys.readouterr().out == "Nothing found.\n"


def test_show_opens_pages_and_older_notes(
    store: Store, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Without a name it is the latest one with notes. An unfinished one says what to do."""
    run(monkeypatch, "show")
    assert "## Decided\n- Launch on 27 January" in capsys.readouterr().out
    run(monkeypatch, "show", "budget", "fine")
    assert "Budget is fine" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="callnotes process 2026-01-06_101500"):
        run(monkeypatch, "show", "2026-01-06_101500")


def test_show_can_copy(
    store: Store, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The notes go to the clipboard and not to the screen."""
    copied: list[str] = []
    monkeypatch.setattr(clipboard, "copy", copied.append)
    run(monkeypatch, "show", "website", "--copy")
    assert copied[0].startswith("# Website launch")
    assert capsys.readouterr().out == "Copied the notes of 2026-01-05_101500.\n"


@pytest.mark.parametrize(("answer", "is_kept"), [("no", True), ("yes", False)])
def test_clean_pages_asks_and_keeps_calls(
    store: Store, monkeypatch: pytest.MonkeyPatch, answer: str, is_kept: bool
) -> None:
    """Only pages without a call may go. Docker is not needed for that."""

    def refuse(_: object) -> None:
        """Fail if Docker is used."""
        raise AssertionError

    monkeypatch.setattr(services, "stop_speech_server", refuse)
    monkeypatch.setattr("builtins.input", lambda _: answer)
    store.save(Page(PageId("idea"), "An idea"))
    run(monkeypatch, "clean", "pages")
    assert store.has_page(PageId("idea")) is is_kept
    assert store.has_page(PageId("2026-01-05_101500"))
