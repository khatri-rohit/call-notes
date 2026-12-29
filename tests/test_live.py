"""Tests for following a call. The sound is made up, and Whisper and the model are replaced."""

import threading
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import requests

from callnotes import live, models, pipeline, wav
from callnotes.config import Settings, load_settings
from callnotes.live import Cutter, Follower, Live, NewLine, NewNotes, Piece, Trouble
from callnotes.models import (
    CallNotesError,
    Flow,
    Note,
    NoteId,
    Notes,
    PageId,
    Point,
    Speaker,
    Utterance,
)
from callnotes.storage import Call, new_call, recording_lock
from callnotes.store import Store
from callnotes.update import Update

RATE = wav.SAMPLE_RATE


def sound(seconds: float, loudness: int) -> wav.Samples:
    """Noise of a given loudness, the same every time."""
    noise = np.random.default_rng(1).normal(0, 1, int(seconds * RATE))
    return (noise * loudness).clip(-32768, 32767).astype(np.int16)


def cut(sounds: Sequence[wav.Samples], step: float = 0.23) -> list[Piece]:
    """Send sounds to a cutter in small steps, as a recording grows."""
    everything, cutter, pieces = np.concatenate(sounds), Cutter(), list[Piece]()
    size = int(step * RATE)
    for start in range(0, len(everything), size):
        pieces += cutter.add(everything[start : start + size])
    last = cutter.end_piece()
    return [*pieces, last] if last else pieces


@pytest.mark.parametrize("room", [0, 100])
def test_speech_is_cut_at_pauses(room: int) -> None:
    """A noisy room must not hide the pause, and the position must stay exact."""
    parts = [
        sound(3, room),
        sound(2, 3000),
        sound(1.5, room),
        sound(1, 3000),
        sound(2, room),
    ]
    pieces = [p for p in cut(parts) if len(p.samples) > RATE]
    starts = [piece.start / RATE for piece in pieces[-2:]]
    assert starts == pytest.approx([2.7, 6.2], abs=0.11)
    everything = np.concatenate(parts)
    for piece in pieces:
        end = piece.start + len(piece.samples)
        assert np.array_equal(everything[piece.start : end], piece.samples)


def test_long_speech_is_cut_without_losing_any() -> None:
    """Somebody who never pauses must still get lines, cut where it is quietest."""
    parts = [sound(13, 3000), sound(0.2, 5), sound(12, 3000)]
    first, second = cut(parts)
    assert (first.start + len(first.samples)) / RATE == pytest.approx(13.1, abs=0.15)
    assert second.start == first.start + len(first.samples)
    assert second.start + len(second.samples) == sum(map(len, parts))


def test_click_is_no_speech() -> None:
    """Sending it would only cost time."""
    assert not cut([sound(1, 0), sound(0.1, 9000), sound(2, 0)])


def test_silence_that_windows_does_not_send_ends_a_piece(tmp_path: Path) -> None:
    """A quiet app sends nothing, so its file stops growing right after the last word."""
    path = tmp_path / "them.wav"
    with wav.open_writer(path) as writer:
        follower = Follower(path)
        writer.writeframes(sound(1.25, 3000).tobytes())
        assert not follower.read(1.3)
        (piece,) = follower.read(2.5)
        assert (piece.start, len(piece.samples)) == (0, int(1.25 * RATE))
        writer.writeframes(np.concatenate([sound(1.75, 0), sound(1, 3000)]).tobytes())
        assert not follower.read(4.0)
        (piece,) = follower.read(5.5)
        assert piece.start / RATE == pytest.approx(2.7, abs=0.11)


def test_noise_of_the_room_is_not_sent(tmp_path: Path) -> None:
    """Whisper wrote "Thank you" for it. A quiet voice must still be heard, but not a sound
    that is far below that voice."""
    path = tmp_path / "me.wav"
    parts = [sound(2, 0), sound(1, 60), sound(2, 0), sound(1, 400), sound(2, 0)]
    parts += [sound(1, 6000), sound(2, 0), sound(1, 150), sound(2, 0)]
    with wav.open_writer(path) as writer:
        writer.writeframes(np.concatenate(parts).tobytes())
    starts = [piece.start / RATE for piece in Follower(path).read(14.0)]
    assert starts == pytest.approx([4.7, 7.7], abs=0.11)


def wait_for(condition: Callable[[], bool]) -> None:
    """Wait until something happened on another thread."""
    end = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < end, "it did not happen"
        time.sleep(0.01)


@pytest.fixture
def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    """Settings with a temporary data folder, and no long waits."""
    monkeypatch.setattr(live, "POLL_SECONDS", 0.01)
    monkeypatch.setattr(live, "RETRY_SECONDS", 0.01)
    monkeypatch.setattr(live, "NOTES_AFTER_SECONDS", 0.05)
    monkeypatch.setattr(live, "NOTES_AFTER_QUIET", 0.05)
    monkeypatch.setattr(pipeline, "prepare_speech", lambda *_: None)
    return load_settings(tmp_path, {"CALLNOTES_DATA_DIR": str(tmp_path)})


def test_failures_only_delay_lines_and_notes(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Whisper and the model both fail at first. Afterwards nothing may be missing, and
    nothing may be saved once the call has ended."""
    call = new_call(settings)
    call.folder.mkdir(parents=True)
    for speaker, parts in {
        Speaker.ME: [sound(1, 3000), sound(5, 0)],
        Speaker.THEM: [sound(3, 0), sound(1, 3000), sound(2, 0)],
    }.items():
        with wav.open_writer(call.audio(speaker)) as writer:
            writer.writeframes(np.concatenate(parts).tobytes())
    failures = {"whisper": 5, "model": 2}
    may_answer = threading.Event()

    def transcribe(_: Any, speaker: Speaker, offset: float, piece: Any, *_rest: Any) -> Any:
        """Be unreachable at first. The silent warm-up piece has no words."""
        if not piece.any():
            return []
        if failures["whisper"]:
            failures["whisper"] -= 1
            raise requests.ConnectionError
        return [Utterance(offset, speaker, f"{speaker} speaks")]

    def answer(_: Any, notes: Notes, _earlier: Any, new: list[Utterance], **_kw: Any) -> Update:
        """Fail at first, then make one note of each line."""
        if failures["model"]:
            failures["model"] -= 1
            raise CallNotesError("offline")
        may_answer.wait(5)
        added = (Note(NoteId(f"i{line.start}"), Point(line.text)) for line in new)
        return Update("", (*notes, *added))

    monkeypatch.setattr(live, "transcribe_piece", transcribe)
    monkeypatch.setattr(live, "update", answer)
    events: list[live.Event] = []
    store = Store(settings)
    name = PageId(call.name)

    def noted() -> int:
        """Count the notes that were shown."""
        shown = [event.page.notes for event in events if isinstance(event, NewNotes)]
        return len(shown[-1]) if shown else 0

    with Live(settings, call, "Cliq", lambda: 6.0, events.append):
        wait_for(lambda: sum(isinstance(e, NewLine) for e in events) == 2)
        assert not noted()  # a slow model does not hold up the lines
        may_answer.set()
        wait_for(lambda: noted() == 2)
    assert any(isinstance(event, Trouble) for event in events)
    assert [line.speaker for line in store.load_lines(name)] == [
        Speaker.ME,
        Speaker.THEM,
    ]
    page = store.load(name)
    assert page.call and page.call.app == "Cliq" and page.call.seconds == 6.0
    assert page.call.is_final is False
    assert not call.history.exists()  # nobody wants to undo each change of a live call


def test_caption_shows_words_before_the_pause(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Somebody can speak for 15 seconds without a pause, which is too long to wait."""
    call = new_call(settings)
    call.folder.mkdir(parents=True)
    sounds = {
        Speaker.ME: sound(4, 0),
        Speaker.THEM: np.concatenate([sound(1, 0), sound(3, 3000)]),
    }
    for speaker, samples in sounds.items():
        with wav.open_writer(call.audio(speaker)) as writer:
            writer.writeframes(samples.tobytes())

    def transcribe(_: Any, speaker: Speaker, offset: float, piece: Any, *_rest: Any) -> Any:
        """Write what the warm-up piece does not have."""
        return [Utterance(offset, speaker, "so far")] if piece.any() else []

    monkeypatch.setattr(live, "transcribe_piece", transcribe)
    events: list[live.Event] = []
    with Live(settings, call, "", lambda: 4.0, events.append):
        wait_for(lambda: any(isinstance(event, live.Hearing) for event in events))
        time.sleep(0.1)
        heard = [event for event in events if not isinstance(event, live.Status)]
        assert heard == [live.Hearing(Speaker.THEM, "so far")]  # once, since nothing was added


def test_nothing_is_saved_after_the_call(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A late answer would otherwise get in the way of the full pass."""
    call = new_call(settings)
    call.folder.mkdir(parents=True)
    follow = Live(settings, call, "", lambda: 0.0, lambda _: None)
    before = {path.name: path.read_bytes() for path in call.folder.iterdir()}
    follow.__exit__(None, None, None)
    line = Utterance(1, Speaker.ME, "late")
    follow._add_lines([line])
    follow._save_notes((), (Note(NoteId("i1"), Point("late")),), [line])
    assert before == {path.name: path.read_bytes() for path in call.folder.iterdir()}


def quiet_call(settings: Settings) -> Call:
    """A call in which the recordings hold a second of silence."""
    call = new_call(settings)
    call.folder.mkdir(parents=True)
    for speaker in Speaker:
        with wav.open_writer(call.audio(speaker)) as writer:
            writer.writeframes(sound(1, 0).tobytes())
    return call


@pytest.mark.parametrize("is_talking", [True, False])
def test_a_model_that_hangs_is_noticed(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, is_talking: bool
) -> None:
    """It gives no error, and neither new lines nor silence may hide that notes are late."""
    monkeypatch.setattr(models, "NOTES_BEHIND_SECONDS", 0.3)
    monkeypatch.setattr(live, "transcribe_piece", lambda *_: [])
    release = threading.Event()

    def hang(_: Any, notes: Notes, *_rest: Any, **_kw: Any) -> Update:
        """Answer only when the test is over."""
        release.wait(5)
        return Update("", notes)

    monkeypatch.setattr(live, "update", hang)
    events: list[live.Event] = []

    def shown() -> list[Flow]:
        """What the window was told about the notes."""
        return [event.status.notes for event in events if isinstance(event, live.Status)]

    with Live(settings, quiet_call(settings), "", lambda: 1.0, events.append) as follow:
        for number in range(8):
            if is_talking or number == 0:
                follow._add_lines([Utterance(number, Speaker.ME, f"line {number}")])
            time.sleep(0.1)
        assert Flow.BEHIND in shown()
        release.set()
        wait_for(lambda: shown()[-1] is Flow.WORKING)


def test_a_whisper_that_hangs_is_noticed(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The line must not say Listening while a piece waits for its words."""
    monkeypatch.setattr(models, "LINES_BEHIND_SECONDS", 0.2)
    call = quiet_call(settings)
    with wav.open_writer(call.audio(Speaker.ME)) as writer:
        writer.writeframes(np.concatenate([sound(1, 3000), sound(1, 0)]).tobytes())
    release = threading.Event()

    def hang(_: Any, _speaker: Any, _offset: Any, piece: Any, *_rest: Any) -> Any:
        """Only the warm-up piece is answered at once."""
        if piece.any():
            release.wait(5)
        return []

    monkeypatch.setattr(live, "transcribe_piece", hang)
    events: list[live.Event] = []

    def shown() -> list[Flow]:
        """What the window was told about the lines."""
        return [event.status.lines for event in events if isinstance(event, live.Status)]

    with Live(settings, call, "", lambda: 2.0, events.append):
        wait_for(lambda: Flow.BEHIND in shown())
        release.set()
        wait_for(lambda: shown()[-1] is Flow.WORKING)


def test_a_call_without_notes_yet_is_finished_after_a_crash(settings: Settings) -> None:
    """The app can stop before the first note, or while Whisper is away."""
    call = quiet_call(settings)
    Live(settings, call, "Cliq", lambda: 1.0, lambda _: None)
    assert Store(settings).needing_pass() == (PageId(call.name),)


def test_only_one_call_is_recorded_at_a_time(settings: Settings) -> None:
    """The lock also keeps "stop" and "clean" away, and ends with the recording."""
    with recording_lock(settings):
        with (
            pytest.raises(CallNotesError, match="being recorded"),
            recording_lock(settings),
        ):
            pass
    with recording_lock(settings):
        pass


def test_a_list_that_grows_is_tidied(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """If that fails, nothing is lost and the notes do not count as delayed."""
    monkeypatch.setattr(live, "TIDY_AFTER_NOTES", 2)
    monkeypatch.setattr(live, "transcribe_piece", lambda *_: [])
    tidied: list[int] = []

    def answer(_: Any, notes: Notes, _earlier: Any, new: list[Utterance], **_kw: Any) -> Update:
        """Make one note of each line."""
        added = (Note(NoteId(f"i{line.start}"), Point(line.text)) for line in new)
        return Update("", (*notes, *added))

    def tidy(_: Any, notes: Notes, _timeout: float) -> Notes:
        """Fail at first, then keep only the first note."""
        tidied.append(len(notes))
        if len(tidied) == 1:
            raise CallNotesError("offline")
        return notes[:1]

    monkeypatch.setattr(live, "update", answer)
    monkeypatch.setattr(live, "tidy_notes", tidy)
    events: list[live.Event] = []
    with Live(settings, quiet_call(settings), "", lambda: 1.0, events.append) as follow:
        follow._add_lines([Utterance(n, Speaker.ME, f"line {n}") for n in range(2)])
        wait_for(lambda: tidied == [2])
        follow._add_lines([Utterance(n, Speaker.ME, f"line {n}") for n in range(2, 4)])
        wait_for(lambda: len(follow._page.notes) == 1)
    assert tidied == [2, 4]
    assert all(e.status.notes is Flow.WORKING for e in events if isinstance(e, live.Status))
