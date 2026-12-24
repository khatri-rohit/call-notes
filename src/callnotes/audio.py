"""Capture both sides of a call through WASAPI, the Windows audio system.

"Me" is the microphone. "Them" is a loopback device: a copy of whatever Windows is
playing on a speaker. Each side is a Track with its own file, so they never mix.
"""

import queue
import shutil
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Any, Self

import numpy as np
import pyaudiowpatch as pyaudio
import soxr

from callnotes import wav
from callnotes.models import CallNotesError, Speaker
from callnotes.storage import Call

DEVICE_HELP = "Run: uv run callnotes devices"
METER_HOLD_SECONDS = 0.3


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
        """Convert the untyped dictionary that PyAudio returns."""
        return cls(
            index=info["index"],
            name=info["name"],
            channels=info["maxInputChannels"],
            sample_rate=int(info["defaultSampleRate"]),
            is_loopback=bool(info.get("isLoopbackDevice")),
        )


@contextmanager
def open_audio() -> Iterator[pyaudio.PyAudio]:
    """Connect to the Windows audio system, and always disconnect afterwards."""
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
) -> AudioDevice:
    """Pick by number, else by part of the name, else the Windows default."""
    if index is not None:
        return _device_by_index(audio, index, loopback=False)
    if name:
        return match_name(list_devices(audio), name, loopback=False)
    default = audio.get_host_api_info_by_type(pyaudio.paWASAPI)["defaultInputDevice"]
    if default < 0:
        raise CallNotesError(f"No microphone found. Connect one. {DEVICE_HELP}")
    return AudioDevice.from_info(audio.get_device_info_by_index(default))


def choose_speaker(
    audio: pyaudio.PyAudio, index: int | None = None, name: str = ""
) -> AudioDevice:
    """Pick by number, else by part of the name, else the default speaker's loopback."""
    if index is not None:
        return _device_by_index(audio, index, loopback=True)
    if name:
        return match_name(list_devices(audio), name, loopback=True)
    try:
        return AudioDevice.from_info(audio.get_default_wasapi_loopback())
    except (OSError, LookupError) as e:
        raise CallNotesError(f"No speaker found to record. {DEVICE_HELP}") from e


def _device_by_index(audio: pyaudio.PyAudio, index: int, *, loopback: bool) -> AudioDevice:
    """Look up a device number, refusing a speaker where a microphone is meant."""
    for device in list_devices(audio):
        if device.index == index and device.is_loopback == loopback:
            return device
    kind = "speaker" if loopback else "microphone"
    raise CallNotesError(f"There is no {kind} number {index}. {DEVICE_HELP}")


def match_name(devices: list[AudioDevice], name: str, *, loopback: bool) -> AudioDevice:
    """Find the one device whose name contains this text. Several matches are refused,
    because recording the wrong device would only be noticed after the call."""
    kind = "speaker" if loopback else "microphone"
    found = [d for d in devices if d.is_loopback == loopback and name.lower() in d.name.lower()]
    if len(found) != 1:
        problem = "matches several devices" if found else "is not connected"
        raise CallNotesError(f"The {kind} '{name}' from your settings {problem}. {DEVICE_HELP}")
    return found[0]


def missing_samples(elapsed: float, written: int, incoming: int) -> int:
    """Count the samples of silence needed to catch up with the clock.

    Windows sends nothing at all while a speaker is silent. Without filling those gaps
    the two sides drift apart. Under half a second is normal jitter and is ignored.
    """
    gap = int(elapsed * wav.SAMPLE_RATE) - written - incoming
    return gap if gap > wav.SAMPLE_RATE // 2 else 0


class Track:
    """Records one device to one WAV file.

    Windows delivers audio on its own thread, which must never wait for the disk. That
    thread only fills a queue; a second thread empties it, converts and saves. Only the
    second thread changes the state below, and everyone else only reads it.
    """

    def __init__(self, audio: pyaudio.PyAudio, device: AudioDevice, path: Path) -> None:
        """Open the device and the file, without recording yet."""
        self.device = device
        self.peak = 0.0
        self.error: Exception | None = None
        self._level = 0.0
        self._last_audio_at = 0.0
        self._started_at = 0.0
        self._written = 0
        self._queue: queue.Queue[tuple[float, bytes] | None] = queue.Queue()
        self._resampler = soxr.ResampleStream(
            device.sample_rate, wav.SAMPLE_RATE, 1, dtype="int16"
        )
        self._stream = audio.open(
            format=pyaudio.paInt16,
            channels=device.channels,
            rate=device.sample_rate,
            input=True,
            input_device_index=device.index,
            frames_per_buffer=device.sample_rate // 10,
            stream_callback=self._on_audio,
            start=False,
        )
        self._file = wav.open_writer(path)
        self._writer = threading.Thread(target=self._write_loop)

    @property
    def level(self) -> float:
        """How loud it is right now. Zero once audio stops arriving."""
        is_fresh = time.monotonic() - self._last_audio_at < METER_HOLD_SECONDS
        return self._level if is_fresh else 0.0

    @property
    def was_silent(self) -> bool:
        """Whether the whole recording stayed silent, which suggests a wrong device."""
        return self.peak < wav.SILENCE_LEVEL

    def start(self, started_at: float) -> None:
        """Begin recording. Both tracks get the same start time, so they line up."""
        self._started_at = started_at
        self._writer.start()
        self._stream.start_stream()

    def stop(self) -> None:
        """Stop the device, save everything still queued, and close the file."""
        self._stream.close()
        if self._writer.is_alive():
            self._queue.put(None)
            self._writer.join()
        self._file.close()

    def _on_audio(self, data: bytes, *_: object) -> tuple[None, int]:
        """Take one buffer from Windows. Runs on the audio thread, so it does no work."""
        self._queue.put((time.monotonic(), data))
        return None, pyaudio.paContinue

    def _write_loop(self) -> None:
        """Save queued audio until stop() sends None. Errors are kept for the main thread."""
        try:
            while (item := self._queue.get()) is not None:
                self._save_buffer(*item)
        except Exception as e:
            self.error = e

    def _save_buffer(self, arrived_at: float, data: bytes) -> None:
        """Mix to mono, convert to 16 kHz, and write, filling any silent gap first."""
        frames = np.frombuffer(data, np.int16).reshape(-1, self.device.channels)
        mono = frames.mean(axis=1).astype(np.int16)
        self._level = float(np.sqrt(np.mean(mono.astype(np.float32) ** 2)))
        self._last_audio_at = arrived_at
        self.peak = max(self.peak, self._level)

        samples = self._resampler.resample_chunk(mono)
        gap = missing_samples(arrived_at - self._started_at, self._written, len(samples))
        if gap:
            self._append(np.zeros(gap, np.int16))
        self._append(samples)

    def _append(self, samples: wav.Samples) -> None:
        """Write samples. This also updates the WAV header, so a crash loses nothing."""
        self._file.writeframes(samples.tobytes())
        self._written += len(samples)


class Recorder:
    """Records both sides of a call for as long as its "with" block runs."""

    def __init__(
        self,
        audio: pyaudio.PyAudio,
        microphone: AudioDevice,
        speaker: AudioDevice,
        call: Call,
    ) -> None:
        """Remember what to record. Nothing is opened until the "with" block starts."""
        self.tracks: dict[Speaker, Track] = {}
        self._audio = audio
        self._devices = {Speaker.ME: microphone, Speaker.THEM: speaker}
        self._call = call
        self._started_at = 0.0

    @property
    def elapsed(self) -> float:
        """Seconds since recording started."""
        return time.monotonic() - self._started_at

    def __enter__(self) -> Self:
        """Open both devices, then start them together. Cleans up if either one fails."""
        self._call.folder.mkdir(parents=True)
        try:
            for speaker, device in self._devices.items():
                self.tracks[speaker] = Track(self._audio, device, self._call.audio(speaker))
            self._started_at = time.monotonic()
            for track in self.tracks.values():
                track.start(self._started_at)
        except OSError as e:
            self._stop_all()
            shutil.rmtree(self._call.folder)  # nothing has been recorded yet
            raise CallNotesError(f"Could not open an audio device: {e}. {DEVICE_HELP}") from e
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Stop recording and save both files, whatever ended the block."""
        self._stop_all()

    def _stop_all(self) -> None:
        """Stop every track that was opened."""
        for track in self.tracks.values():
            track.stop()
