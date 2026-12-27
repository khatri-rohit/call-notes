"""What can be recorded: a microphone, a whole speaker, or one app.

"Me" is always a microphone. "Them" is a loopback device, which is a copy of whatever
Windows plays on one speaker, or the sound of a single app.
"""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from functools import partial
from typing import Any, Protocol, Self, assert_never

import pyaudiowpatch as pyaudio

from callnotes import apps, loopback
from callnotes.models import CallNotesError

DEVICE_HELP = "Run: uv run callnotes devices"


@dataclass(frozen=True)
class AudioDevice:
    """A microphone, or the loopback copy of a speaker."""

    index: int
    name: str
    channels: int
    sample_rate: int
    is_loopback: bool

    @classmethod
    def from_info(cls, info: dict[str, Any]) -> Self:
        """Build a device from the dictionary that PyAudio returns."""
        return cls(
            index=info["index"],
            name=info["name"],
            channels=info["maxInputChannels"],
            sample_rate=int(info["defaultSampleRate"]),
            is_loopback=bool(info.get("isLoopbackDevice")),
        )


@dataclass(frozen=True)
class _DeviceSource:
    """A source that is a Windows audio device."""

    device: AudioDevice

    @property
    def name(self) -> str:
        """The name Windows gives the device."""
        return self.device.name

    @property
    def channels(self) -> int:
        """How many channels the device sends."""
        return self.device.channels

    @property
    def sample_rate(self) -> int:
        """How many samples per second the device sends."""
        return self.device.sample_rate


class Microphone(_DeviceSource):
    """A microphone."""


class WholeSpeaker(_DeviceSource):
    """Everything that is played on one speaker."""


@dataclass(frozen=True)
class OneApp:
    """The sound of one app and nothing else."""

    app: apps.App
    channels = loopback.CHANNELS
    sample_rate = loopback.SAMPLE_RATE

    @property
    def name(self) -> str:
        """The app's name."""
        return f"{self.app.name} (only this app)"


TheirSource = WholeSpeaker | OneApp  # so "Them" can never be a microphone
Source = Microphone | TheirSource


class Stream(Protocol):
    """An opened source."""

    def start(self) -> None:
        """Begin recording."""

    def close(self) -> None:
        """Stop, after the last audio was handed over."""


class _DeviceStream:
    """An opened Windows audio device."""

    def __init__(
        self, audio: pyaudio.PyAudio, device: AudioDevice, on_audio: Callable[[bytes], None]
    ) -> None:
        """Open the device without recording yet."""
        self._on_audio = on_audio
        self._stream = audio.open(
            format=pyaudio.paInt16,
            channels=device.channels,
            rate=device.sample_rate,
            input=True,
            input_device_index=device.index,
            frames_per_buffer=device.sample_rate // 10,
            stream_callback=self._receive,
            start=False,
        )

    def start(self) -> None:
        """Begin recording."""
        self._stream.start_stream()

    def close(self) -> None:
        """Stop and release the device."""
        self._stream.close()

    def _receive(self, data: bytes, *_: object) -> tuple[None, int]:
        """Pass on one buffer from Windows, and ask for the next."""
        self._on_audio(data)
        return None, pyaudio.paContinue


def open_stream(
    audio: pyaudio.PyAudio,
    source: Source,
    on_audio: Callable[[bytes], None],
    on_error: Callable[[Exception], None],
) -> Stream:
    """Open any source. Audio and errors arrive on another thread, as 16-bit samples."""
    match source:
        case Microphone(device) | WholeSpeaker(device):
            return _DeviceStream(audio, device, on_audio)
        case OneApp(app):
            find_process = partial(apps.process_to_record, app)
            return loopback.AppStream(find_process, on_audio, on_error)
        case _:
            assert_never(source)


@contextmanager
def open_audio() -> Iterator[pyaudio.PyAudio]:
    """Connect to the Windows audio system, and disconnect when the block ends."""
    audio = pyaudio.PyAudio()
    try:
        yield audio
    finally:
        audio.terminate()


def list_devices(audio: pyaudio.PyAudio) -> list[AudioDevice]:
    """List every WASAPI device that can be recorded, both microphones and speakers."""
    wasapi = audio.get_host_api_info_by_type(pyaudio.paWASAPI)["index"]
    infos = (audio.get_device_info_by_index(i) for i in range(audio.get_device_count()))
    return [
        AudioDevice.from_info(info)
        for info in infos
        if info["hostApi"] == wasapi and info["maxInputChannels"] > 0
    ]


def choose_microphone(
    audio: pyaudio.PyAudio, index: int | None = None, name: str = ""
) -> Microphone:
    """Pick by number, else by part of the name, else the Windows default."""
    if index is not None:
        return Microphone(_device_by_index(audio, index, loopback=False))
    if name:
        return Microphone(match_name(list_devices(audio), name, loopback=False))
    default = audio.get_host_api_info_by_type(pyaudio.paWASAPI)["defaultInputDevice"]
    if default < 0:
        raise CallNotesError(f"No microphone found. Connect one. {DEVICE_HELP}")
    return Microphone(AudioDevice.from_info(audio.get_device_info_by_index(default)))


def choose_speaker(
    audio: pyaudio.PyAudio, index: int | None = None, name: str = ""
) -> WholeSpeaker:
    """Pick by number, else by part of the name, else the default speaker's loopback."""
    if index is not None:
        return WholeSpeaker(_device_by_index(audio, index, loopback=True))
    if name:
        return WholeSpeaker(match_name(list_devices(audio), name, loopback=True))
    try:
        return WholeSpeaker(AudioDevice.from_info(audio.get_default_wasapi_loopback()))
    except (OSError, LookupError) as e:
        raise CallNotesError(f"No speaker found to record. {DEVICE_HELP}") from e


def _device_by_index(audio: pyaudio.PyAudio, index: int, *, loopback: bool) -> AudioDevice:
    """Find a microphone or speaker by the number that "devices" shows."""
    for device in list_devices(audio):
        if device.index == index and device.is_loopback == loopback:
            return device
    kind = "speaker" if loopback else "microphone"
    raise CallNotesError(f"There is no {kind} number {index}. {DEVICE_HELP}")


def match_name(devices: list[AudioDevice], name: str, *, loopback: bool) -> AudioDevice:
    """Find the one device whose name contains this text, or fail if it is unclear."""
    kind = "speaker" if loopback else "microphone"
    found = [d for d in devices if d.is_loopback == loopback and name.lower() in d.name.lower()]
    if len(found) != 1:
        problem = "matches several devices" if found else "is not connected"
        raise CallNotesError(f"The {kind} '{name}' from your settings {problem}. {DEVICE_HELP}")
    return found[0]
