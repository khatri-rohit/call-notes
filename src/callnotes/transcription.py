"""Turn recordings into timed lines of text, using the local Whisper server.

VOCABULARY is never sent to Whisper: its hotwords made it hear those words in noise and repeat
itself. Only the notes model gets them.
"""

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
# Whisper learned from subtitles, and can write these when it hears no speech.
SUBTITLE_PHRASES = (
    "like and subscribe",
    "please subscribe",
    "subtitles by",
    "thank you",
    "thank you for watching",
    "thanks for watching",
    "you",
)
# Whisper's own sign that it repeats itself. Speech is around 1.5.
REPEATING_LIMIT = 2.4
FASTEST_SPEECH = 8.0  # words per second. Nobody talks this fast
NO_SPEECH_LIMIT = 0.1  # real speech scores close to 0, on a scale up to 1
SENTENCE_ENDS = (".", "?", "!", "\u0964")  # the last one ends sentences in Hindi

# Called with (side, seconds done, seconds in total).
Progress = Callable[[Speaker, float, float], None]


class Word(TypedDict):
    """One word as Whisper returns it. Times are seconds from the start of the chunk."""

    word: str
    start: float
    end: float


class Segment(TypedDict):
    """A phrase as Whisper returns it, with how likely it is that nobody spoke."""

    text: str
    no_speech_prob: float
    compression_ratio: float
    words: list[Word]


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
        yield from transcribe_piece(settings, speaker, offset, chunk)
    on_progress(speaker, total, total)


def transcribe_piece(
    settings: Settings,
    speaker: Speaker,
    offset: float,
    piece: wav.Samples,
    timeout: float = 1800,
) -> list[Utterance]:
    """Transcribe one piece of a recording that starts `offset` seconds into it."""
    words = request_words(settings, piece, timeout)
    return [Utterance(offset + start, speaker, text) for start, text in group_words(words)]


def split_audio(samples: wav.Samples) -> Iterator[tuple[int, wav.Samples]]:
    """Split into chunks of up to 5 minutes, each with the position it starts at.

    Short chunks stop Whisper from repeating itself for long. Each cut is made at the
    quietest half second near the chunk's end, to avoid splitting a word.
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


def request_words(settings: Settings, chunk: wav.Samples, timeout: float = 1800) -> list[Word]:
    """Send one chunk to Whisper and return its words with their times."""
    form = {
        "model": settings.speech_model,
        "response_format": "verbose_json",
        "vad_filter": "true",  # skip parts without speech
        "timestamp_granularities[]": ["word", "segment"],
    }
    if settings.language:
        form["language"] = settings.language
    response = requests.post(
        f"{settings.speech_url}/v1/audio/transcriptions",
        data=form,
        files={"file": ("audio.wav", wav.encode(wav.raise_volume(chunk)), "audio/wav")},
        timeout=timeout,
    )
    response.raise_for_status()
    segments: list[Segment] = response.json()["segments"] or []
    return [word for s in segments if not is_invented(s) for word in s["words"]]


def is_invented(segment: Segment) -> bool:
    """Whether Whisper wrote this although nobody said it.

    Either it is a stock phrase where Whisper hears no speech, or a loop: in a silence it
    can repeat what came before, squeezed into one moment. Each needs two signs, since people
    do say "thank you", and also "yeah yeah yeah yeah".
    """
    text = segment["text"].lower().strip(" .,!?")
    is_stock_phrase = text in SUBTITLE_PHRASES or text.startswith("subtitles by ")
    if is_stock_phrase and segment["no_speech_prob"] >= NO_SPEECH_LIMIT:
        return True
    words = segment["words"]
    if not words or segment["compression_ratio"] <= REPEATING_LIMIT:
        return False
    return len(words) > FASTEST_SPEECH * (words[-1]["end"] - words[0]["start"])


def group_words(words: Iterable[Word]) -> Iterator[tuple[float, str]]:
    """Join words into lines of (start, text), beginning a new line at every pause.

    Whisper's own segments run across pauses, where the other side may have replied.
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
