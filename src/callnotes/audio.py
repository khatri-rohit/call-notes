"""Record both sides of a call to disk, in step with each other.

Each side is a Track with its own file. What a Track listens to is a source.
"""

import queue
import shutil
import threading
import time
from pathlib import Path
from types import TracebackType
from typing import Self

import numpy as np
import pyaudiowpatch as pyaudio
import soxr

from callnotes import wav
from callnotes.models import CallNotesError, Speaker
from callnotes.sources import DEVICE_HELP, Microphone, Source, TheirSource, open_stream
from callnotes.storage import Call

METER_HOLD_SECONDS = 0.3


def missing_samples(elapsed: float, written: int, incoming: int) -> int:
    """Count the samples of silence needed to catch up with the clock.

    Windows sends nothing while a speaker is silent, so gaps must be filled to keep both
    sides in step. Gaps under half a second are normal timing jitter.
    """
    gap = int(elapsed * wav.SAMPLE_RATE) - written - incoming
    return gap if gap > wav.SAMPLE_RATE // 2 else 0


class Track:
    """Records one source to one WAV file.

    Windows delivers audio on its own thread, which only fills a queue. A second thread
    empties the queue, converts the audio and saves it, so slow disks cause no gaps.
    """

    def __init__(self, audio: pyaudio.PyAudio, source: Source, path: Path) -> None:
        """Open the source and the file, without recording yet."""
        self.source = source
        self.peak = 0.0
        self.error: Exception | None = None
        self._level = 0.0
        self._last_audio_at = 0.0
        self._started_at = 0.0
        self._written = 0
        self._queue: queue.Queue[tuple[float, bytes] | None] = queue.Queue()
        self._resampler = soxr.ResampleStream(
            source.sample_rate, wav.SAMPLE_RATE, 1, dtype="int16"
        )
        self._stream = open_stream(audio, source, self._on_audio, self._on_error)
        self._file = wav.open_writer(path)
        self._writer = threading.Thread(target=self._write_loop)

    @property
    def level(self) -> float:
        """How loud it is right now. Zero once audio stops arriving."""
        is_fresh = time.monotonic() - self._last_audio_at < METER_HOLD_SECONDS
        return self._level if is_fresh else 0.0

    @property
    def was_silent(self) -> bool:
        """Whether nothing was heard, which usually means the wrong device."""
        return self.peak < wav.SILENCE_LEVEL

    def start(self, started_at: float) -> None:
        """Begin recording. Both tracks get the same start time, so they line up."""
        self._started_at = started_at
        self._writer.start()
        self._stream.start()

    def stop(self) -> None:
        """Stop the source, save everything still queued, and close the file."""
        self._stream.close()
        if self._writer.is_alive():
            self._queue.put(None)
            self._writer.join()
        self._file.close()

    def _on_audio(self, data: bytes) -> None:
        """Receive one buffer and queue it for the writer thread."""
        self._queue.put((time.monotonic(), data))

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

    def _save_buffer(self, arrived_at: float, data: bytes) -> None:
        """Mix to mono, convert to 16 kHz, and write, filling any silent gap first."""
        frames = np.frombuffer(data, np.int16).reshape(-1, self.source.channels)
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
        """Write samples and update the WAV header, so the file stays valid after a crash."""
        self._file.writeframes(samples.tobytes())
        self._written += len(samples)


class Recorder:
    """Records both sides of a call for as long as its "with" block runs."""

    def __init__(
        self,
        audio: pyaudio.PyAudio,
        me: Microphone,
        them: TheirSource,
        call: Call,
    ) -> None:
        """Set what to record. Sources are opened when the "with" block starts."""
        self.tracks: dict[Speaker, Track] = {}
        self._audio = audio
        self._sources: dict[Speaker, Source] = {Speaker.ME: me, Speaker.THEM: them}
        self._call = call
        self._started_at = 0.0

    @property
    def elapsed(self) -> float:
        """Seconds since recording started."""
        return time.monotonic() - self._started_at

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
        """Stop every track that was opened."""
        for track in self.tracks.values():
            track.stop()
