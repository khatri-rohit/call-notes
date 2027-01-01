"""Tests for the order and the pins of the lists on the home page."""

from datetime import date
from itertools import product
from pathlib import Path

import pytest

from callnotes import home
from callnotes.config import Settings, load_settings
from callnotes.home import Arrangement, HomeList
from callnotes.models import CallNotesError, NoteId, OpenTask, PageId, Speaker
from callnotes.view import tasks_view

SHOWN = Arrangement(("p1", "p2"), ("a", "b", "c"))


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Settings with an empty data folder."""
    return load_settings(tmp_path, {"CALLNOTES_DATA_DIR": str(tmp_path / "data")})


def test_no_move_ever_crosses_the_line_between_pins_and_the_rest() -> None:
    """Every move there is: the pins stay the same pins, and nothing is lost."""
    keys = (*SHOWN.pinned, *SHOWN.rest)
    for key, before in product(keys, (*keys, None, "gone")):
        moved = home.move(SHOWN, key, before)
        assert sorted(moved.pinned) == ["p1", "p2"], (key, before)
        assert sorted(moved.rest) == ["a", "b", "c"], (key, before)


def test_a_move_puts_a_row_where_it_was_dropped_or_at_the_line() -> None:
    """Above a pin means right below the pins, and a pin that goes down stays the last pin."""
    assert home.move(SHOWN, "c", "b").rest == ("a", "c", "b")
    assert home.move(SHOWN, "a", None).rest == ("b", "c", "a")
    assert home.move(SHOWN, "c", "p1").rest == ("c", "a", "b")
    assert home.move(SHOWN, "p1", "b").pinned == ("p2", "p1")
    assert home.move(SHOWN, "p2", "p1").pinned == ("p2", "p1")
    with pytest.raises(CallNotesError, match="no longer in the list"):
        home.move(SHOWN, "gone", "a")


def test_a_pin_joins_the_others_and_comes_back_right_below_them() -> None:
    """Doing it twice changes nothing."""
    pinned = home.pin(SHOWN, "b", True)
    assert pinned == Arrangement(("p1", "p2", "b"), ("a", "c"))
    assert home.pin(pinned, "b", True) == pinned
    assert home.pin(pinned, "p1", False) == Arrangement(("p2", "b"), ("p1", "a", "c"))


def test_new_things_are_seen_below_the_pins_and_gone_ones_leave() -> None:
    """The order of the others stays."""
    keys = ["new", "c", "p2", "a", "newer"]
    assert home.arrange(keys, SHOWN) == Arrangement(("p2",), ("new", "newer", "a", "c"))


def test_order_is_kept_for_each_list_and_undo_takes_back_one_step(settings: Settings) -> None:
    """A second undo brings the change back."""
    keys = ["a", "b", "c"]
    with pytest.raises(CallNotesError, match="nothing to undo"):
        home.undo(settings)
    home.change(settings, HomeList.MINE, keys, lambda shown: home.pin(shown, "c", True))
    home.change(settings, HomeList.PAGES, keys, lambda shown: home.move(shown, "a", None))
    saved = home.load(settings)
    assert saved[HomeList.MINE] == Arrangement(("c",), ("a", "b"))
    assert saved[HomeList.PAGES] == Arrangement((), ("b", "c", "a"))
    assert saved[HomeList.THEIRS] == Arrangement()
    home.undo(settings)
    assert home.load(settings)[HomeList.PAGES] == Arrangement()
    assert home.load(settings)[HomeList.MINE].pinned == ("c",)
    home.undo(settings)
    assert home.load(settings) == saved


@pytest.mark.parametrize(
    "text", ["", "[]", '{"now": 1}', '{"now": {"mine": []}, "before": {}}']
)
def test_damaged_file_means_that_nothing_was_arranged(settings: Settings, text: str) -> None:
    """The lists must still open."""
    settings.mode_dir.mkdir(parents=True)
    (settings.mode_dir / home.FILE).write_text(text, encoding="utf-8")
    assert home.load(settings)[HomeList.MINE] == Arrangement()


def test_old_tasks_hide_unless_they_are_pinned() -> None:
    """A pin says that it still matters."""
    old, new = (
        OpenTask(PageId(name), NoteId("i1"), name, "", "", Speaker.ME)
        for name in ("2026-01-01_100000", "2026-12-31_100000")
    )
    arranged = {name: Arrangement() for name in HomeList}
    today = date(2027, 1, 2)
    view = tasks_view([new, old], today, arranged, older=False)
    assert ([task.page for task in view.mine], view.older) == ([new.page], 1)
    arranged[HomeList.MINE] = Arrangement((home.task_key(old),))
    view = tasks_view([new, old], today, arranged, older=False)
    assert [task.is_pinned for task in view.mine] == [True, False] and view.older == 0
