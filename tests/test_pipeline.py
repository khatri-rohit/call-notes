"""Tests for the logic that can go wrong quietly. No audio devices or services needed."""

from pathlib import Path

import numpy as np
import pytest

from callnotes import wav
from callnotes.audio import missing_samples
from callnotes.config import load_settings
from callnotes.models import ActionItem, CallNotesError, Speaker, Utterance
from callnotes.report import format_notes, format_transcript
from callnotes.storage import Call
from callnotes.summary import parse_notes, split_transcript
from callnotes.transcription import CHUNK_SECONDS, Word, group_words, split_audio


def word(text: str, start: float, end: float) -> Word:
    """Build a word the way Whisper returns it."""
    return {"word": text, "start": start, "end": end}


def test_silent_gap_is_filled_but_jitter_is_not() -> None:
    """Two silent seconds must be padded; a 0.2 second delay must not."""
    assert missing_samples(elapsed=3.0, written=16_000, incoming=1_600) == 30_400
    assert missing_samples(elapsed=1.2, written=16_000, incoming=1_600) == 0


def test_pause_starts_a_new_line() -> None:
    """A reply from the other side fits into the pause, so the line must break there."""
    words = [word(" move", 6.4, 7.0), word(" it", 7.0, 7.2), word(" agreed", 17.8, 19.0)]
    assert list(group_words(words)) == [(6.4, "move it"), (17.8, "agreed")]


def test_long_speech_without_pauses_is_split_without_losing_words() -> None:
    """Whisper sometimes leaves out punctuation, so there is a hard limit too."""
    words = [word(" hello", i * 0.5, i * 0.5 + 0.5) for i in range(200)]
    lines = [text for _, text in group_words(words)]
    assert len(lines) > 1
    assert " ".join(lines).split() == ["hello"] * 200


def test_audio_is_cut_in_the_quiet_part_and_nothing_is_lost() -> None:
    """The cut must land in the pause, and the chunks must add up to the original."""
    samples = np.full((CHUNK_SECONDS + 60) * wav.SAMPLE_RATE, 5_000, np.int16)
    quiet = slice(290 * wav.SAMPLE_RATE, 292 * wav.SAMPLE_RATE)
    samples[quiet] = 0
    chunks = list(split_audio(samples))
    assert len(chunks) == 2
    assert quiet.start <= chunks[1][0] <= quiet.stop
    assert np.array_equal(np.concatenate([chunk for _, chunk in chunks]), samples)


def test_transcript_is_split_between_lines() -> None:
    """No part may exceed the limit, and joining them must give the original back."""
    transcript = "".join(f"[00:{i:02}] Me: line {i}\n" for i in range(50))
    parts = split_transcript(transcript, 200)
    assert all(len(part) <= 200 and part.endswith("\n") for part in parts)
    assert "".join(parts) == transcript


def test_model_reply_is_read_despite_code_fence_and_missing_owner() -> None:
    """Cloud models wrap JSON in remarks and leave fields out."""
    notes = parse_notes(
        'Here you go:\n```json\n{"summary": "s", "key_points": [], "decisions": ["d"],'
        ' "action_items": [{"task": "t"}], "open_questions": []}\n```'
    )
    assert notes.action_items == [ActionItem(owner="Unclear", task="t", deadline="")]
    assert "- **Unclear**: t\n" in format_notes("x", notes)


@pytest.mark.parametrize("reply", ["sorry, no", '{"summary": "only this"}', "{broken}"])
def test_unusable_model_reply_is_refused(reply: str) -> None:
    """A bad reply must become a clear error, never half-empty notes."""
    with pytest.raises(CallNotesError):
        parse_notes(reply)


def test_transcript_is_in_time_order() -> None:
    """Sorting lines from both sides must give the conversation as it happened."""
    lines = [Utterance(9, Speaker.ME, "yes"), Utterance(6, Speaker.THEM, "friday?")]
    assert format_transcript(sorted(lines)) == "[00:06] Them: friday?\n[00:09] Me: yes\n"


def test_recordings_keep_their_file_names(tmp_path: Path) -> None:
    """Old recordings are found by these names, so they must not change."""
    call = Call(tmp_path)
    assert [call.audio(s).name for s in Speaker] == ["me.wav", "them.wav"]


def test_missing_setting_is_named(tmp_path: Path) -> None:
    """A settings mistake must say which line to fix."""
    (tmp_path / ".env").write_text("# comment\nDATA_DIR=data\n", encoding="utf-8")
    with pytest.raises(CallNotesError, match="SPEECH_PORT"):
        load_settings(tmp_path)
