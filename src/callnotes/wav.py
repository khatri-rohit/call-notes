"""Read and write 16 kHz, mono, 16-bit WAV, the format Whisper expects."""

import io
import wave
from pathlib import Path
from typing import BinaryIO

import numpy as np
import numpy.typing as npt

SAMPLE_RATE = 16_000
HEADER_BYTES = 44  # before the first sample, in the files written here
SILENCE_LEVEL = 30  # quieter than this counts as silence; the maximum is 32767

# Quiet audio is raised until its loudest moments reach this level.
SPEECH_LEVEL = 8_000
SPEECH_PERCENTILE = 99.5  # ignores the few loudest samples, such as a click
MAX_GAIN = 20.0

Samples = npt.NDArray[np.int16]


def open_writer(target: Path | BinaryIO) -> wave.Wave_write:
    """Open a WAV file or memory buffer for writing in the app's audio format."""
    writer = wave.open(str(target) if isinstance(target, Path) else target, "wb")
    writer.setnchannels(1)
    writer.setsampwidth(2)
    writer.setframerate(SAMPLE_RATE)
    return writer


def read_samples(path: Path) -> Samples:
    """Load a whole recording into memory (about 115 MB per hour of audio)."""
    with wave.open(str(path), "rb") as reader:
        return np.frombuffer(reader.readframes(reader.getnframes()), np.int16)


def encode(samples: Samples) -> bytes:
    """Turn samples into the bytes of a WAV file, ready to upload."""
    buffer = io.BytesIO()
    with open_writer(buffer) as writer:
        writer.writeframes(samples.tobytes())
    return buffer.getvalue()


def loudness(samples: Samples) -> float:
    """How loud the loudest moments are, without the few that may be a click."""
    return float(np.percentile(np.abs(samples.astype(np.float32)), SPEECH_PERCENTILE))


def raise_volume(samples: Samples) -> Samples:
    """Make quiet speech louder, because Whisper mishears it more often. Speech that is
    already loud stays as it is."""
    gain = min(SPEECH_LEVEL / max(loudness(samples), 1.0), MAX_GAIN)
    if gain <= 1:
        return samples
    louder: Samples = np.clip(samples * gain, -32768, 32767).astype(np.int16)
    return louder


def is_silent(samples: Samples) -> bool:
    """Whether nothing in these samples is loud enough to hear."""
    return not len(samples) or int(np.abs(samples.astype(np.int32)).max()) < SILENCE_LEVEL
