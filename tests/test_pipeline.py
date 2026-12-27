"""Tests for the logic that can go wrong quietly. No audio devices or services needed."""

import dataclasses
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from callnotes import apps, checks, pipeline, wav
from callnotes.apps import App, match_app
from callnotes.audio import missing_samples
from callnotes.cli import build_parser
from callnotes.config import load_settings
from callnotes.models import ActionItem, CallNotes, CallNotesError, Speaker, Utterance
from callnotes.notes import save_note
from callnotes.page import build_page
from callnotes.report import format_notes, format_transcript
from callnotes.sources import AudioDevice, match_name
from callnotes.storage import Call, find_call
from callnotes.summary import build_prompt, parse_notes, split_transcript
from callnotes.transcription import (
    CHUNK_SECONDS,
    Segment,
    Word,
    group_words,
    is_invented,
    split_audio,
)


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


NOTES = CallNotes("We launch.", ["k"], ["27 January"], [ActionItem("Me", "t", "")], [])


@pytest.mark.parametrize(
    ("text", "no_speech", "invented"),
    [
        (" Thanks for watching!", 0.6, True),
        (" Subtitles by the Example community", 0.6, True),
        (" Thank you.", 0.0, False),
        (" Thank you, I will send it.", 0.6, False),
    ],
)
def test_only_stock_phrases_without_speech_are_dropped(
    text: str, no_speech: float, invented: bool
) -> None:
    """A real "thank you" must stay, and so must longer sentences."""
    segment: Segment = {"text": text, "no_speech_prob": no_speech, "words": []}
    assert is_invented(segment) is invented


def test_quiet_speech_is_raised_and_loud_speech_is_not() -> None:
    """The recording keeps its length, and nothing may overflow into noise."""
    quiet = np.tile(np.array([400, -400], np.int16), 8_000)
    raised = wav.raise_volume(quiet)
    assert len(raised) == len(quiet) and raised.max() == wav.SPEECH_LEVEL
    loud = np.tile(np.array([20_000, -20_000], np.int16), 8_000)
    assert np.array_equal(wav.raise_volume(loud), loud)
    quiet[0] = 30_000  # a click must be cut off at the limit, not wrap around
    assert wav.raise_volume(quiet)[0] == 32_767


CLIQ = App("Cliq", 10, has_sound=True)
APPS = [CLIQ, App("Cliq", 11), App("ClickUp", 20), App("Click Helper", 21)]


@pytest.mark.parametrize("wanted", ["cliq", "CLIQ.exe", "liq", "10"])
def test_app_is_found_by_name_or_number(wanted: str) -> None:
    """Of two copies of one app, the one that uses sound is meant."""
    assert match_app(APPS, wanted) == CLIQ


@pytest.mark.parametrize(
    ("wanted", "message"),
    [("zoom", "not running"), ("click", "several apps: Click Helper, ClickUp")],
)
def test_unclear_app_is_refused(wanted: str, message: str) -> None:
    """Recording the wrong app would lose the call, so it must never guess."""
    with pytest.raises(CallNotesError, match=message):
        match_app(APPS, wanted)


def test_copies_of_an_app_need_a_number() -> None:
    """When nothing tells two copies apart, the message must show their numbers."""
    with pytest.raises(CallNotesError, match="10, 11"):
        match_app([App("Cliq", 10), App("Cliq", 11)], "cliq")


@pytest.mark.parametrize(
    ("sounds", "expected"),
    [
        ({}, 10),  # nothing plays yet
        ({12: True}, 10),  # started by the app itself, so Windows includes it
        ({14: True}, 13),  # deeper down, so the process above the sound is needed
        ({12: False, 14: True}, 13),  # the one that is playing now matters most
        ({99: True}, 10),  # another program
    ],
)
def test_recording_follows_the_process_that_makes_sound(
    monkeypatch: pytest.MonkeyPatch, sounds: dict[int, bool], expected: int
) -> None:
    """Windows leaves out sound from deeper processes, which would lose the other side."""
    above = {12: [12, 10, 1], 14: [14, 13, 10, 1], 99: [99, 1]}
    monkeypatch.setattr(apps, "_has_name", lambda *_: True)
    monkeypatch.setattr(apps, "_sound_sessions", lambda: sounds)
    monkeypatch.setattr(apps, "_with_ancestors", above.__getitem__)
    assert apps.process_to_record(CLIQ) == expected


def test_restarted_app_is_found_again(monkeypatch: pytest.MonkeyPatch) -> None:
    """After a restart the number is new. While the app is closed there is none."""
    monkeypatch.setattr(apps, "_has_name", lambda *_: False)
    monkeypatch.setattr(apps, "_sound_sessions", dict)
    monkeypatch.setattr(apps, "_process_names", lambda: {30: "Cliq", 31: "Other"})
    monkeypatch.setattr(
        apps, "_running_apps", lambda _, ids: [App("Cliq", process_id) for process_id in ids]
    )
    assert apps.process_to_record(CLIQ) == 30
    monkeypatch.setattr(apps, "_process_names", dict)
    assert apps.process_to_record(CLIQ) is None


def test_app_and_speaker_cannot_be_combined() -> None:
    """Both say who "Them" is, so giving both is a mistake."""
    with pytest.raises(SystemExit):
        build_parser().parse_args(["record", "--app", "cliq", "--speaker", "3"])


def test_redoing_notes_keeps_the_earlier_ones(tmp_path: Path) -> None:
    """Each version must survive, with a revision that counts up."""
    call = Call(tmp_path)
    versions = [dataclasses.replace(NOTES, summary=text) for text in ("one", "two", "three")]
    assert [save_note(call, notes) for notes in versions] == [1, 2, 3]
    current = json.loads(call.note.read_text(encoding="utf-8"))
    assert (current["summary"], current["revision"]) == ("three", 3)
    kept = [json.loads(f.read_text(encoding="utf-8")) for f in sorted(call.history.iterdir())]
    assert [(old["summary"], old["revision"]) for old in kept] == [("one", 1), ("two", 2)]


def _fake_pipeline(monkeypatch: pytest.MonkeyPatch, lines: list[Utterance]) -> None:
    """Replace Whisper and the language model with fixed answers."""
    monkeypatch.setattr(pipeline, "prepare_services", lambda *_: None)
    monkeypatch.setattr(pipeline, "transcribe_call", lambda *_: lines)
    monkeypatch.setattr(pipeline, "summarize", lambda *_: NOTES)


def _recorded_call(folder: Path) -> Call:
    """Create a call folder with two empty recordings."""
    folder.mkdir(parents=True)
    call = Call(folder)
    for speaker in Speaker:
        call.audio(speaker).write_bytes(b"")
    return call


def test_pipeline_saves_every_file_and_then_deletes_the_audio(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The transcript must keep exact times, and KEEP_AUDIO=no must be respected."""
    _fake_pipeline(monkeypatch, [Utterance(1.25, Speaker.THEM, "hello")])
    settings = load_settings(
        tmp_path, {"CALLNOTES_KEEP_AUDIO": "no", "CALLNOTES_DATA_DIR": str(tmp_path)}
    )
    call = _recorded_call(tmp_path / "calls" / "x")
    assert pipeline.write_notes(settings, call, lambda _: None) == NOTES
    names = {path.name for path in call.folder.iterdir()}
    assert names == {
        "history", "note.json", "notes.html", "notes.md", "transcript.json", "transcript.txt",
    }  # fmt: skip
    data = json.loads(call.transcript_data.read_text(encoding="utf-8"))
    assert data["lines"] == [{"start": 1.25, "speaker": "Them", "text": "hello"}]
    with pytest.raises(CallNotesError, match="audio of x was deleted"):
        find_call(settings, "x")


def test_audio_is_kept_when_nobody_spoke_or_a_step_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without finished notes, the recording is all there is, so it must stay."""
    settings = load_settings(tmp_path, {"CALLNOTES_KEEP_AUDIO": "no"})
    call = _recorded_call(tmp_path / "x")
    _fake_pipeline(monkeypatch, [])
    assert pipeline.write_notes(settings, call, lambda _: None) is None

    def fail(*_: Any) -> CallNotes:
        """Stand in for a language model that cannot be reached."""
        raise CallNotesError("offline")

    _fake_pipeline(monkeypatch, [Utterance(1, Speaker.ME, "hello")])
    monkeypatch.setattr(pipeline, "summarize", fail)
    with pytest.raises(CallNotesError, match="offline"):
        pipeline.write_notes(settings, call, lambda _: None)
    assert all(call.audio(speaker).exists() for speaker in Speaker)


def test_model_check_accepts_right_notes_and_names_each_mistake() -> None:
    """A model that misses the corrected deadline must fail exactly that check."""
    tasks = [
        ActionItem("Me", "Send the pricing text", "Wednesday"),
        ActionItem("Them", "List search keywords", "Monday"),
    ]
    right = CallNotes("", [], ["Launch on 27 January"], tasks, ["Who writes the help pages?"])
    assert all(checks.judge(right).values())
    late = dataclasses.replace(tasks[0], deadline="Tuesday")
    wrong = checks.judge(dataclasses.replace(right, action_items=[late, tasks[1]]))
    assert [question for question, passed in wrong.items() if not passed] == [
        "Its corrected deadline is used"
    ]
