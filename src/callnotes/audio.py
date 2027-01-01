"""Record both sides of a call to disk, in step with each other.

Each side is a Track with its own file. What a Track listens to is a source. This only writes
files. Whatever wants the sound during a call reads them, so nothing can slow a recording down.
"""

import queue
import shutil
import threading
import time
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Self

import numpy as np
import pyaudiowpatch as pyaudio
import soxr
from comtypes import COMError

from callnotes import wav
from callnotes.apps import App, windows_audio
from callnotes.models import CallNotesError, Speaker
from callnotes.sources import (
    DEVICE_HELP,
    Microphone,
    OneApp,
    Source,
    Stream,
    TheirSource,
    device_names,
    find_device,
    open_stream,
    plain_name,
    reload_devices,
)
from callnotes.storage import Call

METER_HOLD_SECONDS = 0.3
CHECK_SECONDS = 0.5
UNPLUGGED_SECONDS = 1.0  # a microphone always sends something, even silence
SILENT_SECONDS = 20.0  # without a sound while the other side talks
TALKING_SECONDS = 5.0  # heard this recently, so the other side is talking


@dataclass(frozen=True)
class Switched:
    """One side is now recorded from something else."""

    speaker: Speaker
    name: str
    was_unplugged: bool


@dataclass(frozen=True)
class Silent:
    """One side makes no sound, although the other one talks."""

    speaker: Speaker


@dataclass(frozen=True)
class HeardAgain:
    """A silent side makes sound again."""

    speaker: Speaker


@dataclass(frozen=True)
class Failed:
    """A recording could not be saved any more. What was saved before is kept."""

    speaker: Speaker
    reason: str


Event = Switched | Silent | HeardAgain | Failed


def missing_samples(elapsed: float, written: int, incoming: int) -> int:
    """Count the samples of silence needed to catch up with the clock.

    Windows sends nothing while a speaker is silent, so gaps must be filled to keep both
    sides in step. Gaps under half a second are normal timing jitter.
    """
    gap = int(elapsed * wav.SAMPLE_RATE) - written - incoming
    return gap if gap > wav.SAMPLE_RATE // 2 else 0


class _Input:
    """What a Track listens to now. Each has its own format, so its own conversion."""

    def __init__(self, source: Source) -> None:
        """Prepare to convert this source's audio."""
        self.source = source
        self.resampler = soxr.ResampleStream(
            source.sample_rate, wav.SAMPLE_RATE, 1, dtype="int16"
        )


class Track:
    """Records one side to one WAV file. The source can change, the file stays the same.

    Windows delivers audio on its own thread, which only fills a queue. A second thread
    empties the queue, converts the audio and saves it, so slow disks cause no gaps.
    """

    def __init__(self, audio: pyaudio.PyAudio, source: Source, path: Path) -> None:
        """Open the source and the file, without recording yet."""
        self.peak = 0.0
        self.error: Exception | None = None
        self.last_audio_at = 0.0  # when anything arrived, even silence
        self.last_heard_at = 0.0  # when something loud enough arrived
        self._level = 0.0
        self._started_at = 0.0
        self._written = 0
        self._queue: queue.Queue[tuple[float, bytes, _Input] | None] = queue.Queue()
        self._input = _Input(source)
        self._stream: Stream | None = self._open(audio, self._input)
        self._file = wav.open_writer(path)
        self._writer = threading.Thread(target=self._write_loop)

    @property
    def source(self) -> Source:
        """What is recorded now."""
        return self._input.source

    @property
    def level(self) -> float:
        """How loud it is right now. Zero once audio stops arriving."""
        is_fresh = time.monotonic() - self.last_audio_at < METER_HOLD_SECONDS
        return self._level if is_fresh else 0.0

    @property
    def was_silent(self) -> bool:
        """Whether nothing was heard, which usually means the wrong device."""
        return self.peak < wav.SILENCE_LEVEL

    def start(self, started_at: float) -> None:
        """Begin recording. Both tracks get the same start time, so they line up."""
        self._started_at = self.last_audio_at = self.last_heard_at = started_at
        self._writer.start()
        if self._stream:
            self._stream.start()

    def switch(self, audio: pyaudio.PyAudio, source: Source) -> None:
        """Go on with another source, in the same file. If it cannot be opened, the old one
        stays. The gap, if any, becomes silence."""
        new = _Input(source)
        stream = self._open(audio, new)
        self._input = new  # from here on, what the old one still sends is left out
        self.last_audio_at = self.last_heard_at = time.monotonic()
        self.error = None
        stream.start()
        self.disconnect()
        self._stream = stream

    def disconnect(self) -> None:
        """Close the source but not the file, so that switch() can go on."""
        if self._stream:
            with suppress(OSError):  # an unplugged device can refuse even this
                self._stream.close()
            self._stream = None

    def stop(self) -> None:
        """Stop the source, save everything still queued, and close the file."""
        self.disconnect()
        if self._writer.is_alive():
            self._queue.put(None)
            self._writer.join()
        self._file.close()

    def _open(self, audio: pyaudio.PyAudio, new: _Input) -> Stream:
        """Open a source, whose audio is used only while it is the current one."""

        def receive(data: bytes) -> None:
            """Queue one buffer for the writer thread."""
            if self._input is new:
                self._queue.put((time.monotonic(), data, new))

        return open_stream(audio, new.source, receive, self._on_error)

    def _on_error(self, error: Exception) -> None:
        """Remember why the source stopped."""
        self.error = error

    def _write_loop(self) -> None:
        """Save queued audio until stop() sends None. Errors are kept in self.error."""
        try:
            while (item := self._queue.get()) is not None:
                self._save_buffer(*item)
        except Exception as e:
            self.error = e

    def _save_buffer(self, arrived_at: float, data: bytes, origin: _Input) -> None:
        """Mix to mono, convert to 16 kHz, and write, filling any silent gap first."""
        frames = np.frombuffer(data, np.int16).reshape(-1, origin.source.channels)
        mono = frames.mean(axis=1).astype(np.int16)
        self._level = float(np.sqrt(np.mean(mono.astype(np.float32) ** 2)))
        self.last_audio_at = arrived_at
        if self._level >= wav.SILENCE_LEVEL:
            self.last_heard_at = arrived_at
        self.peak = max(self.peak, self._level)

        samples = origin.resampler.resample_chunk(mono)
        gap = missing_samples(arrived_at - self._started_at, self._written, len(samples))
        if gap:
            self._append(np.zeros(gap, np.int16))
        self._append(samples)

    def _append(self, samples: wav.Samples) -> None:
        """Write samples and update the WAV header, so the file stays valid after a crash."""
        self._file.writeframes(samples.tobytes())
        self._written += len(samples)


class Recorder:
    """Records both sides of a call for as long as its "with" block runs.

    It watches both sides. When a device is unplugged, it goes on with the Windows default.
    """

    def __init__(
        self,
        audio: pyaudio.PyAudio,
        me: Microphone,
        them: TheirSource,
        call: Call,
        on_event: Callable[[Event], None] = lambda _: None,
    ) -> None:
        """Set what to record. Sources are opened when the "with" block starts. Events arrive
        on another thread."""
        self.tracks: dict[Speaker, Track] = {}
        self._audio = audio
        self._sources: dict[Speaker, Source] = {Speaker.ME: me, Speaker.THEM: them}
        self._call = call
        self._on_event = on_event
        self._started_at = 0.0
        self._switching = threading.RLock()
        self._ended = threading.Event()
        self._watcher = threading.Thread(target=self._watch, daemon=True)
        self._silent: set[Speaker] = set()
        self._looked_at = 0.0

    @property
    def elapsed(self) -> float:
        """Seconds since recording started."""
        return time.monotonic() - self._started_at

    def switch_device(
        self, speaker: Speaker, name: str, *, was_unplugged: bool = False
    ) -> None:
        """Record this side from the device with this Windows name."""
        with self._switching:
            try:
                self._use_device(speaker, name)
            except (OSError, CallNotesError):
                # It may have been plugged in after the start, which needs a new list.
                self._reload_devices(without=speaker)
                self._use_device(speaker, name)
        self._on_event(Switched(speaker, name, was_unplugged))

    def switch_app(self, app: App) -> None:
        """Record the other side from one app, which joins later if it is not open."""
        with self._switching:
            self.tracks[Speaker.THEM].switch(self._audio, OneApp(app))
        self._on_event(Switched(Speaker.THEM, app.name, was_unplugged=False))

    def __enter__(self) -> Self:
        """Open both sources, then start them together. If one fails, clean up both."""
        self._call.folder.mkdir(parents=True)
        try:
            for speaker, source in self._sources.items():
                self.tracks[speaker] = Track(self._audio, source, self._call.audio(speaker))
            self._started_at = time.monotonic()
            for track in self.tracks.values():
                track.start(self._started_at)
        except (OSError, CallNotesError) as e:
            self._stop_all()
            shutil.rmtree(self._call.folder)
            if isinstance(e, CallNotesError):
                raise
            raise CallNotesError(f"Could not open an audio device: {e}. {DEVICE_HELP}") from e
        self._watcher.start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Stop recording and save both files."""
        self._stop_all()

    def _stop_all(self) -> None:
        """Stop every track that was opened. A switch that is still going on ends first."""
        self._ended.set()
        with self._switching:
            for track in self.tracks.values():
                track.stop()

    def _use_device(self, speaker: Speaker, name: str) -> None:
        """Switch one side to a device that the audio library knows."""
        if self._ended.is_set():
            return
        source = find_device(self._audio, name, speaker=speaker is Speaker.THEM)
        if source is None:
            raise CallNotesError(f"{name} is not connected.")
        self.tracks[speaker].switch(self._audio, source)

    def _reload_devices(self, *, without: Speaker) -> None:
        """Load the list of devices again. The other side, if it is a device too, stops for a
        moment and goes on."""
        devices = {s: t for s, t in self.tracks.items() if not isinstance(t.source, OneApp)}
        for track in devices.values():
            track.disconnect()
        reload_devices(self._audio)
        for speaker, track in devices.items():
            if speaker is not without:
                self._use_device(speaker, plain_name(track.source))

    def _watch(self) -> None:
        """Look after both sides until the recording ends."""
        with windows_audio():
            while not self._ended.wait(CHECK_SECONDS):
                if self._report_failure():
                    return
                try:
                    self._replace_unplugged()
                except (OSError, CallNotesError, COMError):
                    pass  # nothing else is connected yet, so look again
                self._report_silence()

    def _report_failure(self) -> bool:
        """Say once that a side can no longer be saved. Returns whether the recording
        must end: a file that cannot be written is not a recording."""
        for speaker, track in self.tracks.items():
            if track.error and not self._ended.is_set():
                self._on_event(Failed(speaker, str(track.error) or type(track.error).__name__))
                return True
        return False

    def _replace_unplugged(self) -> None:
        """Move a side whose device is gone to the Windows default."""
        for speaker, track in self.tracks.items():
            looked_at = max(track.last_audio_at, self._looked_at)
            is_quiet = time.monotonic() - looked_at > UNPLUGGED_SECONDS
            if isinstance(track.source, OneApp) or not is_quiet:
                continue
            now = device_names(speakers=speaker is Speaker.THEM)
            self._looked_at = time.monotonic()  # asking costs time, so not all the time
            # A speaker sends nothing while nobody talks, so only its absence counts.
            is_there = plain_name(track.source) in now.names
            if now.default and (speaker is Speaker.ME or not is_there):
                self.switch_device(speaker, now.default, was_unplugged=True)

    def _report_silence(self) -> None:
        """Say so once when a side stays silent, and once when it is back."""
        now = time.monotonic()
        for speaker, other in ((Speaker.ME, Speaker.THEM), (Speaker.THEM, Speaker.ME)):
            silent_for = now - self.tracks[speaker].last_heard_at
            # People listen for minutes, so "Them" is only reported if never heard at all.
            is_new = speaker is Speaker.ME or self.tracks[speaker].was_silent
            other_talks = now - self.tracks[other].last_heard_at < TALKING_SECONDS
            if speaker in self._silent:
                if silent_for < SILENT_SECONDS:
                    self._silent.remove(speaker)
                    self._on_event(HeardAgain(speaker))
            elif silent_for > SILENT_SECONDS and other_talks and is_new:
                self._silent.add(speaker)
                self._on_event(Silent(speaker))
