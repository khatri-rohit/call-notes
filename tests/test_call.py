"""Tests for a whole call, from Start to the saved recording. All devices are pretended, so
only the seam to Windows is replaced and everything between it and the window is real.
"""

import logging
import time
from collections.abc import Callable, Iterator
from contextlib import nullcontext
from pathlib import Path
from typing import Any

import pytest
from test_audio import HEADSET, Devices, pretend_devices

from callnotes import apps, cli, live, pipeline, session, sources, storage, wav
from callnotes.config import Settings, load_settings
from callnotes.models import CallNotesError, PageId, Speaker
from callnotes.session import Idle, Picked
from callnotes.store import Store
from callnotes.view import Data
from callnotes.window import Api

CLIQ = Picked("Cliq", "", "Headset")


@pytest.fixture
def devices(monkeypatch: pytest.MonkeyPatch) -> Devices:
    """Pretended devices, also where a call looks for them, and no Whisper or model."""
    pretended = pretend_devices(monkeypatch)
    monkeypatch.setattr(sources, "open_audio", lambda: nullcontext(None))
    monkeypatch.setattr(sources, "find_device", pretended.find)
    monkeypatch.setattr(session, "find_app", lambda name: apps.App(name, 0))
    monkeypatch.setattr(pipeline, "prepare_speech", lambda *_: None)
    monkeypatch.setattr(pipeline, "write_notes", lambda *_args, **_kw: None)
    monkeypatch.setattr(live, "transcribe_piece", lambda *_args, **_kw: [])
    return pretended


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Settings with a temporary data folder."""
    return load_settings(tmp_path, {"CALLNOTES_DATA_DIR": str(tmp_path)})


@pytest.fixture
def events() -> list[Data]:
    """What was sent to the window."""
    return []


@pytest.fixture
def api(
    settings: Settings,
    events: list[Data],
    devices: Devices,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[Api]:
    """What the window and the small dialog can call."""
    made = Api(settings, events.append)
    monkeypatch.setattr(made, "_picked", lambda: CLIQ)
    monkeypatch.setattr(made, "_describe_start", lambda: {"app": "Cliq"})
    yield made
    made.close()


def seconds(settings: Settings, page: str, speaker: Speaker) -> float:
    """How much of one side was saved."""
    return storage.seconds_saved(Store(settings).folder(PageId(page)).audio(speaker))


def wait_for(condition: Callable[[], bool]) -> None:
    """Wait until something happened on another thread."""
    end = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < end, "it did not happen"
        time.sleep(0.01)


@pytest.mark.parametrize("with_notes", [True, False])
def test_a_call_is_recorded_until_it_ends(
    settings: Settings, devices: Devices, with_notes: bool
) -> None:
    """A lost line once closed the recording at once, and left two empty files."""
    call = Idle(settings).start(CLIQ, lambda _: None, with_notes=with_notes)
    time.sleep(1.1)  # the next call needs another second as its name
    call.stop()
    for speaker in Speaker:
        assert seconds(settings, call.page, speaker) > 0.3
    Idle(settings).start(CLIQ, lambda _: None, with_notes=with_notes).stop()


def test_every_start_and_end_is_announced(
    api: Api, events: list[Data], settings: Settings
) -> None:
    """The window shows the running call because it is told, whoever started it."""
    api.start_call("Cliq")  # as the small dialog does
    assert {"type": "call", "problem": ""} in events
    page = api.call_state()["page"]
    assert api.call_state()["call"]["app"] == "Cliq" and page["is_live"]
    time.sleep(0.3)
    events.clear()
    assert "error" not in api.end_call()
    assert {"type": "call", "problem": ""} in events
    assert api.call_state() == {"call": None}
    assert seconds(settings, page["id"], Speaker.ME) > 0.1


def test_starting_twice_keeps_the_one_recording(
    api: Api, events: list[Data], settings: Settings
) -> None:
    """Start and the small dialog can both be pressed. The window then shows the call."""
    api.start_call()
    page = api.call_state()["page"]["id"]
    events.clear()
    assert "error" not in api.start_call("Zoom")
    assert {"type": "call", "problem": ""} in events
    state = api.call_state()
    assert state["page"]["id"] == page and state["call"]["app"] == "Cliq"
    assert len(list((settings.data_dir / storage.CALLS).iterdir())) == 1


@pytest.mark.parametrize(
    "error", [CallNotesError("No sound."), RuntimeError("secret words")]
)
def test_a_failed_start_leaves_nothing_behind(
    api: Api,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    error: Exception,
) -> None:
    """The next start must work. An unknown error is logged without its text, which could
    hold words of a call."""

    def fail(*_: Any) -> None:
        """Fail after the recording was opened."""
        raise error

    with monkeypatch.context() as broken, caplog.at_level(logging.INFO, "callnotes"):
        broken.setattr(live, "Live", fail)
        assert api.start_call()["error"]
    assert not api.is_in_call()
    assert "secret words" not in caplog.text
    assert ("RuntimeError" in caplog.text) == isinstance(error, RuntimeError)
    assert "error" not in api.start_call()
    assert api.is_in_call()


def test_a_broken_recording_ends_the_call_with_its_reason(
    api: Api, events: list[Data]
) -> None:
    """The window leaves the live view and says why."""
    api.start_call()
    state = api._state
    assert isinstance(state, session.InCall)
    state.tracks[Speaker.ME].error = OSError("disk full")
    wait_for(
        lambda: any(e["type"] == "call" and "disk full" in e["problem"] for e in events)
    )
    assert not api.is_in_call()


def test_log_says_how_much_was_saved(
    api: Api, caplog: pytest.LogCaptureFixture
) -> None:
    """An empty recording must show at the first look."""
    with caplog.at_level(logging.INFO, "callnotes"):
        api.start_call()
        time.sleep(0.3)
        api.end_call()
    assert "Call started" in caplog.text
    assert "Call ended" in caplog.text and "Me 0." in caplog.text


def test_command_line_records_a_whole_call(
    settings: Settings, devices: Devices, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It starts a call in the same way as the window."""
    monkeypatch.setattr(sources, "choose_microphone", lambda *_: HEADSET)
    monkeypatch.setattr(apps, "find_app", lambda name: apps.App(name, 0))
    monkeypatch.setattr(cli, "_wait_for_enter", lambda _: None)
    monkeypatch.setattr(cli, "_write_notes", lambda *_: None)
    for live_option in ([], ["--live"]):
        args = cli.build_parser().parse_args(
            ["record", "--app", "Cliq", "--seconds", "1.1", *live_option]
        )
        cli.record(args, settings)
    calls = list((settings.data_dir / storage.CALLS).iterdir())
    assert len(calls) == 2
    assert all(
        seconds(settings, call.name, side) > 0.5 for call in calls for side in Speaker
    )


def test_empty_recording_says_so(settings: Settings, devices: Devices) -> None:
    """Two files without sound looked like a recording that only lacked its notes."""
    folder = settings.data_dir / storage.CALLS / "2026-01-05_101500"
    folder.mkdir(parents=True)
    for speaker in Speaker:
        wav.open_writer(folder / f"{speaker.lower()}.wav").close()
    page = Api(settings, lambda _: None).open(folder.name)["page"]
    assert page["state"] == "unfinished" and not page["has_audio"]
