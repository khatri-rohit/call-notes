"""Tests for the logic that can go wrong quietly. No audio devices or services needed."""

from pathlib import Path

import numpy as np
import pytest

from callnotes import wav
from callnotes.audio import AudioDevice, match_name, missing_samples
from callnotes.config import load_settings
from callnotes.models import ActionItem, CallNotes, CallNotesError, Speaker, Utterance
from callnotes.page import build_page
from callnotes.report import format_notes, format_transcript
from callnotes.storage import Call
from callnotes.summary import build_prompt, parse_notes, split_transcript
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


def test_defaults_work_and_keep_data_on_this_pc(tmp_path: Path) -> None:
    """A new user without .env must get valid settings that do not use the cloud."""
    assert not load_settings(tmp_path, {}).uses_cloud_summary


def test_env_file_beats_defaults_and_variables_beat_env_file(tmp_path: Path) -> None:
    """Only CALLNOTES_ variables count, so an unrelated LANGUAGE cannot interfere."""
    (tmp_path / ".env").write_text("SPEECH_PORT=9000\nLANGUAGE=hi\n", encoding="utf-8")
    settings = load_settings(tmp_path, {"CALLNOTES_SPEECH_PORT": "9001", "LANGUAGE": "en"})
    assert (settings.speech_port, settings.language) == (9001, "hi")


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("SUMARY_MODEL=x", "Did you mean SUMMARY_MODEL"),
        ("KEEP_AUDIO=maybe", "KEEP_AUDIO must be yes or no"),
        ("SPEECH_PORT=80100", "SPEECH_PORT must be a number"),
        ("SPEECH_MEMORY=lots", "SPEECH_MEMORY must look like"),
        ("SUMMARY_MODEL=", "SUMMARY_MODEL must not be blank"),
        ("SUMMARY_URL=api.openai.com", "SUMMARY_URL must start with"),
        ("SUMMARY_API_KEY=k\nSUMMARY_URL=http://example.com", "must use https"),
    ],
)
def test_settings_mistake_is_explained(tmp_path: Path, line: str, message: str) -> None:
    """Each mistake must name the setting and say what is allowed."""
    (tmp_path / ".env").write_text(line, encoding="utf-8")
    with pytest.raises(CallNotesError, match=message):
        load_settings(tmp_path, {})


@pytest.mark.parametrize(
    ("provider", "url", "model", "leaves_pc"),
    [
        ("ollama", "http://127.0.0.1:11434", "qwen3.5:4b", False),
        ("ollama", "http://127.0.0.1:11434", "glm-5.4:cloud", True),
        ("openai", "http://localhost:1234/v1", "any", False),
        ("openai", "https://api.openai.com/v1", "any", True),
    ],
)
def test_privacy_statement_is_right(
    tmp_path: Path, provider: str, url: str, model: str, leaves_pc: bool
) -> None:
    """The app tells users whether their transcript leaves the PC, so it must be true."""
    chosen = {"PROVIDER": provider, "URL": url, "MODEL": model}
    environment = {f"CALLNOTES_SUMMARY_{key}": value for key, value in chosen.items()}
    assert load_settings(tmp_path, environment).uses_cloud_summary is leaves_pc


def test_api_key_never_shows_up_in_printed_settings(tmp_path: Path) -> None:
    """Settings can end up in a bug report, so the key must not be part of their text."""
    settings = load_settings(tmp_path, {"CALLNOTES_SUMMARY_API_KEY": "hush"})
    assert settings.summary_headers == {"Authorization": "Bearer hush"}
    assert "hush" not in repr(settings)


def test_data_dir_can_be_a_full_path(tmp_path: Path) -> None:
    """A full path must be used as it is, not placed inside the project folder."""
    target = tmp_path / "my calls"
    settings = load_settings(tmp_path / "project", {"CALLNOTES_DATA_DIR": str(target)})
    assert settings.data_dir == target.resolve()


def test_device_name_must_match_exactly_one_device() -> None:
    """Part of a name is enough, but an unclear one must not pick a device at random."""
    names = ["Microphone (Realtek)", "Microphone (PHOCUS 40A)"]
    devices = [AudioDevice(i, name, 1, 48_000, False) for i, name in enumerate(names)]
    assert match_name(devices, "phocus", loopback=False).index == 1
    with pytest.raises(CallNotesError, match="several"):
        match_name(devices, "microphone", loopback=False)


def test_prompt_uses_name_and_language(tmp_path: Path) -> None:
    """Without a name, the prompt must not mention one."""
    changed = {"CALLNOTES_YOUR_NAME": "Sam", "CALLNOTES_SUMMARY_LANGUAGE": "Hindi"}
    prompt = build_prompt(load_settings(tmp_path, changed))
    assert "called Sam" in prompt and "Write in Hindi" in prompt
    assert "is called" not in build_prompt(load_settings(tmp_path, {}))


def test_page_puts_my_tasks_first_and_escapes_call_text() -> None:
    """Spoken or generated text must show up as text, never run as part of the page."""
    tasks = [ActionItem("Them", "send <docs>", ""), ActionItem("Me", "write script", "Friday")]
    attack = "</textarea><script>alert(1)</script>"
    notes = CallNotes(attack, [], [], tasks, [])
    page = build_page("2026-12-24_095939", notes, [Utterance(1, Speaker.THEM, attack)])
    assert page.index("write script") < page.index("send &lt;docs&gt;")
    assert "Call on Thursday, 24 December 2026 at 09:59" in page
    assert "<script>alert" not in page
