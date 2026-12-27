"""Save a call's notes as data. note.json is the original; notes.md and notes.html are
written from it."""

import json
import os
from collections.abc import Iterable
from dataclasses import asdict
from pathlib import Path
from typing import Any

from callnotes.models import CallNotes, Utterance
from callnotes.storage import Call

FORMAT_VERSION = 1


def save_note(call: Call, notes: CallNotes) -> int:
    """Save the notes and return their revision. The previous ones move to history."""
    call.history.mkdir(exist_ok=True)
    revision = len(list(call.history.glob("*.json"))) + 1
    if call.note.exists():
        os.replace(call.note, call.history / f"{revision:04}.json")
        revision += 1
    _write_json(
        call.note,
        {"version": FORMAT_VERSION, "id": call.name, "revision": revision} | asdict(notes),
    )
    return revision


def save_transcript(call: Call, lines: Iterable[Utterance]) -> None:
    """Save every spoken line with its exact start time in seconds."""
    _write_json(
        call.transcript_data,
        {"version": FORMAT_VERSION, "lines": [asdict(line) for line in lines]},
    )


def _write_json(path: Path, data: dict[str, Any]) -> None:
    """Write a whole file or nothing, so a crash never leaves half a file."""
    draft = path.with_suffix(".tmp")
    draft.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(draft, path)
