"""Tests for the logic that can go wrong quietly. No audio devices or services needed."""

import os
from pathlib import Path

import numpy as np
import pytest

from callnotes import apps, wav
from callnotes.apps import App, follow_sound, match_app
from callnotes.audio import missing_samples
from callnotes.cli import build_parser
from callnotes.config import load_settings, locked_names, needs_setup, save_profile
from callnotes.models import CallNotesError, Speaker, Utterance
from callnotes.report import format_transcript
from callnotes.sources import AudioDevice, match_name
from callnotes.storage import Call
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
    words = [
        word(" move", 6.4, 7.0),
        word(" it", 7.0, 7.2),
        word(" agreed", 17.8, 19.0),
    ]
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


def test_notes_can_be_turned_off(tmp_path: Path) -> None:
    """Recording still works when nobody writes notes yet."""
    settings = load_settings(tmp_path, {"CALLNOTES_SUMMARY_PROVIDER": "none"})
    assert not settings.uses_notes and not settings.uses_cloud_summary


def test_what_was_changed_in_the_window_wins(tmp_path: Path) -> None:
    """.env gives the values to begin with, and only a variable of this run is stronger."""
    env = {"APPDATA": str(tmp_path / "roam"), "CALLNOTES_DATA_DIR": str(tmp_path)}
    (tmp_path / ".env").write_text("YOUR_NAME=Sam\nLANGUAGE=hi\n", encoding="utf-8")
    assert load_settings(tmp_path, env).your_name == "Sam"
    save_profile({"YOUR_NAME": "Priya"}, root=tmp_path, environment=env)
    settings = load_settings(tmp_path, env)
    assert (settings.your_name, settings.language) == ("Priya", "hi")
    fixed = env | {"CALLNOTES_YOUR_NAME": "Asha"}
    assert load_settings(tmp_path, fixed).your_name == "Asha"
    assert locked_names(fixed) == {"DATA_DIR", "YOUR_NAME"}
    assert not needs_setup(tmp_path, env)


def test_settings_still_work_when_env_is_deleted(tmp_path: Path) -> None:
    """The window alone must be enough."""
    env = {"APPDATA": str(tmp_path / "roam"), "LOCALAPPDATA": str(tmp_path / "local")}
    (tmp_path / ".env").write_text("SUMMARY_MODEL=old\n", encoding="utf-8")
    save_profile({"SUMMARY_MODEL": "new"}, root=tmp_path, environment=env)
    (tmp_path / ".env").unlink()
    assert load_settings(tmp_path, env).summary_model == "new"
    assert not needs_setup(tmp_path, env)


def test_new_user_without_env_uses_the_windows_folder(tmp_path: Path) -> None:
    """Developers with .env keep their data where it is."""
    local = tmp_path / "local"
    roam = tmp_path / "roam"
    env = {"LOCALAPPDATA": str(local), "APPDATA": str(roam)}
    settings = load_settings(tmp_path, env)
    assert settings.data_dir == (local / "call-notes").resolve()
    assert needs_setup(tmp_path, env)


def test_window_switch_is_not_a_setting(tmp_path: Path) -> None:
    """CALLNOTES_WINDOW chooses the trial React page; it is not a setting."""
    load_settings(tmp_path, {"CALLNOTES_WINDOW": "web"})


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
    segment: Segment = {
        "text": text,
        "no_speech_prob": no_speech,
        "compression_ratio": 1.0,
        "words": [],
    }
    assert is_invented(segment) is invented


@pytest.mark.parametrize(
    ("ratio", "seconds", "invented"),
    [(14.6, 0.1, True), (14.6, 2.0, False), (1.4, 0.1, False)],
)
def test_loop_in_a_silence_is_dropped(ratio: float, seconds: float, invented: bool) -> None:
    """Whisper repeated a sentence seven times within half a second. Somebody who really
    repeats a word needs time for it."""
    words = [word(f" {n}", 5 + n * seconds / 4, 5 + (n + 1) * seconds / 4) for n in range(4)]
    segment: Segment = {
        "text": "yeah yeah yeah yeah",
        "no_speech_prob": 0.0,
        "compression_ratio": ratio,
        "words": words,
    }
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


def test_program_inside_an_app_is_not_recorded_instead(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """call-notes was started in Cursor's terminal and recorded itself for a whole call."""
    voice, terminal, other = (40, 10, 1), (os.getpid(), 21, 20, 10, 1), (30, 25, 10, 1)
    assert follow_sound(10, [terminal, voice]) == 10
    assert follow_sound(10, [other, voice]) == 10  # its own voice wins over deeper sound
    assert follow_sound(10, [terminal]) == 10  # never this program, even if alone
    assert follow_sound(10, [other]) == 25  # deeper sound still counts when it is all there is


def test_restarted_app_is_found_again(monkeypatch: pytest.MonkeyPatch) -> None:
    """After a restart the number is new. While the app is closed there is none."""
    monkeypatch.setattr(apps, "_has_name", lambda *_: False)
    monkeypatch.setattr(apps, "_sound_sessions", dict)
    monkeypatch.setattr(apps, "_process_names", lambda: {30: "Cliq", 31: "Other"})
    monkeypatch.setattr(
        apps,
        "_running_apps",
        lambda _, ids: [App("Cliq", process_id) for process_id in ids],
    )
    assert apps.process_to_record(CLIQ) == 30
    monkeypatch.setattr(apps, "_process_names", dict)
    assert apps.process_to_record(CLIQ) is None


def test_app_and_speaker_cannot_be_combined() -> None:
    """Both say who "Them" is, so giving both is a mistake."""
    with pytest.raises(SystemExit):
        build_parser().parse_args(["record", "--app", "cliq", "--speaker", "3"])


@pytest.mark.parametrize("name", ["SUMMARY_PROVIDER", "SUMMARY_LANGUAGE", "DATA_DIR"])
def test_settings_that_would_stop_the_next_start_are_not_saved(
    tmp_path: Path, name: str
) -> None:
    """The window could not be opened to correct them."""
    environment = {"APPDATA": str(tmp_path / "a"), "LOCALAPPDATA": str(tmp_path / "l")}
    save_profile({"YOUR_NAME": "Sam"}, root=tmp_path, environment=environment)
    with pytest.raises(CallNotesError, match=name):
        save_profile({"YOUR_NAME": "Asha", name: ""}, root=tmp_path, environment=environment)
    assert load_settings(tmp_path, environment).your_name == "Sam"
