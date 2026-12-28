"""Tests for sources that change during a call. All devices are pretended."""

import threading
import time
from collections.abc import Callable
from contextlib import nullcontext
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from callnotes import audio, wav
from callnotes.apps import App
from callnotes.audio import HeardAgain, Recorder, Silent, Switched
from callnotes.choices import Choice, Reason, choose_app, choose_device
from callnotes.models import Speaker
from callnotes.sources import (
    AudioDevice,
    DeviceNames,
    Microphone,
    OneApp,
    Source,
    WholeSpeaker,
    plain_name,
)
from callnotes.storage import Call

ME, THEM = Speaker.ME, Speaker.THEM
HEADSET = Microphone(AudioDevice(1, "Headset", 1, 16_000, False))
LAPTOP = Microphone(AudioDevice(2, "Laptop", 2, 48_000, False))
SPEAKER = WholeSpeaker(AudioDevice(3, "Speakers [Loopback]", 2, 44_100, True))
CLIQ = App("Cliq", 0)


class Devices:
    """Pretends to be the audio devices of a PC. Each sends its own loudness."""

    def __init__(self) -> None:
        """Start with everything connected."""
        self.loudness = {"Headset": 1000, "Laptop": 2000, "Speakers": 3000, "Cliq": 4000}
        self.listed: list[Source] = [HEADSET, LAPTOP, SPEAKER]
        self.connected = {"Headset", "Laptop", "Speakers", "Cliq"}
        self.reloads = 0

    def reload(self, _: Any) -> None:
        """Forget nothing, but count it."""
        self.reloads += 1
        self.listed = [LAPTOP, SPEAKER, HEADSET]

    def find(self, _: Any, name: str, *, speaker: bool) -> Any:
        """Find a listed device."""
        found = [s for s in self.listed if plain_name(s) == name]
        return found[0] if found else None

    def names(self, *, speakers: bool) -> DeviceNames:
        """Say what is connected. Windows moves to another microphone by itself."""
        if speakers:
            return DeviceNames("Speakers", ("Speakers",))
        names = tuple(n for n in ("Headset", "Laptop") if n in self.connected)
        return DeviceNames(names[0] if names else "", names)

    def open(
        self, _: Any, source: Source, on_audio: Callable[[bytes], None], _on_error: Any
    ) -> "Stream":
        """Open a source."""
        return Stream(self, source, on_audio)


class Stream:
    """Sends a steady level in steps of 0.05 seconds, in the format of its device."""

    def __init__(
        self, devices: Devices, source: Source, on_audio: Callable[[bytes], None]
    ) -> None:
        """Prepare, without sending yet."""
        self._devices, self._source, self._on_audio = devices, source, on_audio
        self._closing = threading.Event()
        self._thread = threading.Thread(target=self._run)

    def start(self) -> None:
        """Begin to send."""
        self._thread.start()

    def close(self) -> None:
        """Stop."""
        self._closing.set()
        if self._thread.is_alive():
            self._thread.join()

    def _run(self) -> None:
        """Send until closed, and nothing while unplugged."""
        name, size = plain_name(self._source), self._source.sample_rate // 20
        begin = time.monotonic()
        for number in range(10_000):
            if self._closing.wait(max(0, begin + (number + 1) * 0.05 - time.monotonic())):
                return
            if name in self._devices.connected:
                shape = size * self._source.channels
                self._on_audio(np.full(shape, self._devices.loudness[name], np.int16).tobytes())


def pretend_devices(monkeypatch: pytest.MonkeyPatch) -> Devices:
    """Replace everything that would ask Windows."""
    pretended = Devices()
    monkeypatch.setattr(audio, "open_stream", pretended.open)
    monkeypatch.setattr(audio, "find_device", pretended.find)
    monkeypatch.setattr(audio, "device_names", pretended.names)
    monkeypatch.setattr(audio, "reload_devices", pretended.reload)
    monkeypatch.setattr(audio, "windows_audio", nullcontext)
    monkeypatch.setattr(audio, "CHECK_SECONDS", 0.05)
    return pretended


@pytest.fixture
def devices(monkeypatch: pytest.MonkeyPatch) -> Devices:
    """Pretended devices for one test."""
    return pretend_devices(monkeypatch)


def level_at(call: Call, speaker: Speaker, second: float) -> int:
    """Read how loud a recording is around one moment."""
    samples = wav.read_samples(call.audio(speaker))
    start = int(second * wav.SAMPLE_RATE)
    return int(np.median(samples[start : start + wav.SAMPLE_RATE // 10]))


def test_switching_both_sides_leaves_the_files_in_step(
    tmp_path: Path, devices: Devices
) -> None:
    """Every source has another format, and the headset is not even in the list at first."""
    devices.listed = [LAPTOP, SPEAKER]
    call, events = Call(tmp_path / "x"), list[audio.Event]()
    with Recorder(None, LAPTOP, SPEAKER, call, events.append) as recorder:
        time.sleep(1)
        recorder.switch_device(ME, "Headset")
        recorder.switch_app(CLIQ)
        time.sleep(1)
        assert plain_name(recorder.tracks[THEM].source) == "Cliq"
        recorder.switch_device(THEM, "Speakers")
        time.sleep(1)
        elapsed = recorder.elapsed
    lengths = [len(wav.read_samples(call.audio(s))) / wav.SAMPLE_RATE for s in Speaker]
    assert lengths == pytest.approx([elapsed, elapsed], abs=0.6)
    assert [level_at(call, ME, t) for t in (0.5, 1.6, 2.6)] == [2000, 1000, 1000]
    assert [level_at(call, THEM, t) for t in (0.5, 1.6, 2.6)] == [3000, 4000, 3000]
    assert devices.reloads == 1
    assert [event.name for event in events if isinstance(event, Switched)] == [
        "Headset", "Cliq", "Speakers",
    ]  # fmt: skip


def test_unplugged_microphone_is_replaced(tmp_path: Path, devices: Devices) -> None:
    """The gap becomes silence, and the call goes on with what Windows uses now."""
    call, events = Call(tmp_path / "x"), list[audio.Event]()
    with Recorder(None, HEADSET, OneApp(CLIQ), call, events.append) as recorder:
        time.sleep(0.5)
        devices.connected.remove("Headset")
        time.sleep(2)
        assert recorder.elapsed > 2
    assert events == [Switched(ME, "Laptop", was_unplugged=True)]
    assert [level_at(call, ME, t) for t in (0.2, 1.0, 2.2)] == [1000, 0, 2000]


def test_silent_microphone_is_reported_once(
    tmp_path: Path, devices: Devices, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only while the other side talks: silence on both sides is just a pause."""
    monkeypatch.setattr(audio, "SILENT_SECONDS", 0.3)
    monkeypatch.setattr(audio, "TALKING_SECONDS", 0.2)
    devices.loudness |= {"Headset": 0, "Cliq": 0}
    events = list[audio.Event]()
    with Recorder(None, HEADSET, OneApp(CLIQ), Call(tmp_path / "x"), events.append):
        time.sleep(0.7)
        assert not events
        devices.loudness["Cliq"] = 4000
        time.sleep(0.5)
        assert events == [Silent(ME)]
        devices.loudness["Headset"] = 1000
        time.sleep(0.4)
        assert events == [Silent(ME), HeardAgain(ME)]


def test_a_recording_that_cannot_be_saved_is_reported_once(
    tmp_path: Path, devices: Devices, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A full disk once looked like an unplugged microphone while the timer ran on."""
    call, events = Call(tmp_path / "x"), list[audio.Event]()
    with Recorder(None, HEADSET, OneApp(CLIQ), call, events.append) as recorder:
        recorder.tracks[ME].error = OSError(28, "No space left on device")
        time.sleep(0.3)
    failures = [event for event in events if isinstance(event, audio.Failed)]
    assert len(failures) == 1
    assert failures[0].speaker is ME and "No space left" in failures[0].reason
    assert not any(isinstance(event, Switched) for event in events)


DEVICES = DeviceNames("Laptop", ("Laptop", "Headset Pro"))


@pytest.mark.parametrize(
    ("remembered", "setting", "expected"),
    [
        ("Headset Pro", "laptop", Choice("Headset Pro", Reason.LAST_TIME)),
        ("Unplugged", "laptop", Choice("Laptop", Reason.WINDOWS)),
        ("", "headset", Choice("Laptop", Reason.WINDOWS)),
        (None, "headset", Choice("Headset Pro", Reason.SETTING)),
        (None, "p", Choice("Laptop", Reason.WINDOWS)),
        (None, "", Choice("Laptop", Reason.WINDOWS)),
    ],
)
def test_microphone_choice(remembered: str | None, setting: str, expected: Choice) -> None:
    """The last choice wins, but only while it is connected."""
    assert choose_device(remembered, setting, DEVICES) == expected


@pytest.mark.parametrize(
    ("remembered", "setting", "in_call", "expected"),
    [
        ("Closed app", "cliq", set(), Choice("Closed app", Reason.LAST_TIME)),
        ("", "cliq", set(), Choice("", Reason.EVERYTHING)),
        (None, "zoo", set(), Choice("Zoom", Reason.SETTING)),
        (None, "", set(), Choice("Cliq", Reason.CALL_APP)),
        (None, "", {"Zoom", "brave"}, Choice("Zoom", Reason.CALL_APP)),
    ],
)
def test_app_choice(
    remembered: str | None, setting: str, in_call: set[str], expected: Choice
) -> None:
    """A browser is never chosen by itself, because all its tabs would be recorded."""
    running = [App("brave", 1), App("Cliq", 2), App("Zoom", 3)]
    assert choose_app(remembered, setting, running, in_call) == expected
    assert choose_app(None, "", running[:1], {"brave"}) == Choice("", Reason.EVERYTHING)
