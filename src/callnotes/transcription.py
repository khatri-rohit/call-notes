"""Turn recordings into timed lines of text, using the local Whisper server."""

from collections.abc import Callable, Iterable, Iterator
from typing import TypedDict

import numpy as np
import requests

from callnotes import wav
from callnotes.config import Settings
from callnotes.models import Speaker, Utterance
from callnotes.storage import Call

CHUNK_SECONDS = 300
CUT_SEARCH_SECONDS = 30
PAUSE_SECONDS = 0.8
LONG_LINE = 200  # break at the next sentence end after this many characters
MAX_LINE = 400  # break here even without a sentence end
SENTENCE_ENDS = (".", "?", "!", "\u0964")  # the last one ends sentences in Hindi

# Called with (side, seconds done, seconds in total).
Progress = Callable[[Speaker, float, float], None]


class Word(TypedDict):
    """One word as Whisper returns it. Times are seconds from the start of the chunk."""

    word: str
    start: float
    end: float


def transcribe_call(settings: Settings, call: Call, on_progress: Progress) -> list[Utterance]:
    """Transcribe both sides separately, then merge them into one conversation by time."""
    return sorted(
        line
        for speaker in Speaker
        for line in _transcribe_side(settings, call, speaker, on_progress)
    )


def _transcribe_side(
    settings: Settings, call: Call, speaker: Speaker, on_progress: Progress
) -> Iterator[Utterance]:
    """Transcribe one recording chunk by chunk, skipping silent chunks."""
    samples = wav.read_samples(call.audio(speaker))
    total = len(samples) / wav.SAMPLE_RATE
    for first_sample, chunk in split_audio(samples):
        offset = first_sample / wav.SAMPLE_RATE
        on_progress(speaker, offset, total)
        if wav.is_silent(chunk):
            continue
        for start, text in group_words(_request_words(settings, chunk)):
            yield Utterance(offset + start, speaker, text)
    on_progress(speaker, total, total)


def split_audio(samples: wav.Samples) -> Iterator[tuple[int, wav.Samples]]:
    """Split into chunks of up to 5 minutes, each with the position it starts at.

    Whisper can get stuck repeating itself, and short chunks limit the damage. Each cut
    is made at the quietest half second near the chunk's end, to avoid splitting a word.
    """
    size = CHUNK_SECONDS * wav.SAMPLE_RATE
    search = CUT_SEARCH_SECONDS * wav.SAMPLE_RATE
    window = wav.SAMPLE_RATE // 2
    start = 0
    while len(samples) - start > size:
        search_from = start + size - search
        tail = samples[search_from : start + size].astype(np.float32)
        energy = (tail.reshape(-1, window) ** 2).mean(axis=1)
        cut = search_from + int(energy.argmin()) * window + window // 2
        yield start, samples[start:cut]
        start = cut
    yield start, samples[start:]


def _request_words(settings: Settings, chunk: wav.Samples) -> list[Word]:
    """Send one chunk to Whisper and return its words with their times."""
    form = {
        "model": settings.speech_model,
        "response_format": "verbose_json",
        "vad_filter": "true",  # skip parts without speech
        "timestamp_granularities[]": "word",
    }
    if settings.language:
        form["language"] = settings.language
    if settings.vocabulary:
        form["hotwords"] = settings.vocabulary  # makes Whisper favour these words
    response = requests.post(
        f"{settings.speech_url}/v1/audio/transcriptions",
        data=form,
        files={"file": ("audio.wav", wav.encode(chunk), "audio/wav")},
        timeout=1800,
    )
    response.raise_for_status()
    words: list[Word] = response.json()["words"] or []
    return words


def group_words(words: Iterable[Word]) -> Iterator[tuple[float, str]]:
    """Join words into lines of (start, text), beginning a new line at every pause.

    Whisper's own segments run across pauses, which would hide the other side's reply.
    """
    start, text, last_end = 0.0, "", 0.0
    for word in words:
        paused = word["start"] - last_end > PAUSE_SECONDS
        too_long = len(text) > MAX_LINE or (
            len(text) > LONG_LINE and text.endswith(SENTENCE_ENDS)
        )
        if text.strip() and (paused or too_long):
            yield start, text.strip()
            text = ""
        if not text:
            start = word["start"]
        text += word["word"]
        last_end = word["end"]
    if text.strip():
        yield start, text.strip()
