"""The command line: reads commands, calls the other modules, and prints the results.

This is the only module that talks to the user. Another interface, such as a desktop
window, could replace it without changing the rest.
"""

import argparse
import dataclasses
import io
import os
import sys
import threading
import webbrowser
from collections.abc import Callable

import numpy as np
import requests

from callnotes import audio, report, services, storage
from callnotes.config import Settings, load_settings
from callnotes.models import CallNotesError, Speaker
from callnotes.page import build_page
from callnotes.storage import Call
from callnotes.summary import summarize
from callnotes.transcription import transcribe_call

METER_WIDTH = 10
METER_FLOOR_DB = -60  # an empty meter; a full one is 0 dB, the loudest possible
REFRESH_SECONDS = 0.15

Command = Callable[[argparse.Namespace, Settings], None]


# ----------------------------------------------------------------- commands


def record(args: argparse.Namespace, settings: Settings) -> None:
    """Record until the user presses Enter, then write the notes."""
    storage.create_data_folders(settings)
    call = storage.new_call(settings)
    with audio.open_audio() as system:
        microphone = audio.choose_microphone(system, args.mic, settings.microphone)
        speaker = audio.choose_speaker(system, args.speaker, settings.speaker)
        print(f"Me:   {microphone.name}\nThem: {speaker.name}")
        print("Tell everyone on the call that you are recording.")
        print("Press ENTER when the call ends.\n")
        with audio.Recorder(system, microphone, speaker, call) as recorder:
            _show_meters(recorder, args.seconds)

    print(f"\n\nCall saved: {call.folder}\nWriting your notes...")
    for side, track in recorder.tracks.items():
        if track.was_silent:
            who = "Your microphone" if side is Speaker.ME else "The other side"
            print(f"WARNING: {who} was silent ({track.device.name}). {audio.DEVICE_HELP}")
    _write_notes(settings, call)


def process(args: argparse.Namespace, settings: Settings) -> None:
    """Redo the notes of an existing recording."""
    _write_notes(settings, storage.find_call(settings, args.call))


def devices(_args: argparse.Namespace, _settings: Settings) -> None:
    """List the microphones and speakers that can be recorded."""
    with audio.open_audio() as system:
        found = audio.list_devices(system)
        defaults = {
            audio.choose_microphone(system).index,
            audio.choose_speaker(system).index,
        }
    for title, is_loopback in (
        ("Microphones (--mic N)", False),
        ("Speakers (--speaker N)", True),
    ):
        print(title)
        for device in found:
            if device.is_loopback == is_loopback:
                mark = "  <- default" if device.index in defaults else ""
                print(f"  {device.index:3}  {device.name}{mark}")


def show_settings(_args: argparse.Namespace, settings: Settings) -> None:
    """Show the active settings, hiding the API key. Loading them already checked them."""
    for field in dataclasses.fields(settings):
        value = getattr(settings, field.name)
        if value == "":
            value = "(blank)"
        elif field.name == "summary_api_key":
            value = "(set, hidden)"
        elif isinstance(value, bool):
            value = "yes" if value else "no"
        print(f"{field.name.upper():20} {value}")
    print("\nAll settings are valid.")
    if settings.uses_cloud_summary:
        print("The transcript text leaves this PC for the summary. The audio never does.")
    else:
        print("Nothing leaves this PC.")


def start(_args: argparse.Namespace, settings: Settings) -> None:
    """Start the services ahead of a call. Optional, as recording does it when needed."""
    _start_services(settings)


def stop(_args: argparse.Namespace, settings: Settings) -> None:
    """Stop the speech container to free GPU and memory."""
    services.stop_speech_server(settings)
    print("Stopped. GPU and memory are released; your files are kept.")


def status(_args: argparse.Namespace, settings: Settings) -> None:
    """Show the containers and how much disk space each data folder uses."""
    services.show_containers(settings)
    print(f"\nStorage in {settings.data_dir}")
    for folder in sorted(settings.data_dir.glob("*")):
        print(f"  {folder.name:15} {storage.folder_size_gb(folder):6.2f} GB")


def clean(args: argparse.Namespace, settings: Settings) -> None:
    """Delete stored data, after showing exactly what will go and asking first."""
    folders = storage.cleanable_folders(settings, args.what)
    if not folders:
        print("Nothing to delete.")
        return
    print("This permanently deletes:")
    for folder in folders:
        print(f"  {folder}  ({storage.folder_size_gb(folder):.2f} GB)")
    if input("Type yes to continue: ").strip().lower() != "yes":
        print("Nothing was deleted.")
        return
    services.stop_speech_server(settings)  # it keeps the model files open while running
    storage.delete_folders(folders)
    print("Deleted.")


# ------------------------------------------------------- steps of a command


def _start_services(settings: Settings) -> None:
    """Get both services ready, downloading the speech model the first time."""
    storage.create_data_folders(settings)
    print("Starting services...")
    services.start_speech_server(settings)
    if not services.has_speech_model(settings):
        print(f"Downloading {settings.speech_model} (one time, about 1.6 GB)...")
        services.download_speech_model(settings)
    services.check_summary_provider(settings)
    print("Ready.")


def _write_notes(settings: Settings, call: Call) -> None:
    """Run a recording through transcription and summary. On failure, explain the retry."""
    try:
        _start_services(settings)
        print("\nTranscribing...")
        lines = transcribe_call(settings, call, _show_progress)
        if not lines:
            print("No speech was found in this recording, so there is nothing to summarize.")
            return
        transcript = report.format_transcript(lines)
        # Saved before the summary, so a failure there cannot lose it.
        call.transcript.write_text(transcript, encoding="utf-8")
        print("Summarizing...")
        summary = summarize(
            settings, transcript, lambda part, total: print(f"  part {part} of {total}")
        )
    except (CallNotesError, requests.RequestException) as e:
        raise CallNotesError(
            f"{e}\nYour recording is safe. Try again with:\n"
            f"  uv run callnotes process {call.name}"
        ) from e
    notes = report.format_notes(call.name, summary)
    call.notes.write_text(report.format_report(notes, transcript), encoding="utf-8")
    call.page.write_text(build_page(call.name, summary, lines), encoding="utf-8")
    print(f"\n{notes}\nSaved: {call.page}")
    if not settings.keep_audio:
        storage.delete_audio(call)
        print("Audio deleted, because KEEP_AUDIO is no.")
    if settings.open_notes:
        webbrowser.open(call.page.as_uri())


# ----------------------------------------------------------- terminal display


def _show_meters(recorder: audio.Recorder, max_seconds: float | None) -> None:
    """Redraw the timer and level meters until Enter, Ctrl+C, the time limit or an error."""
    enter_pressed = threading.Event()
    threading.Thread(target=_wait_for_enter, args=(enter_pressed,), daemon=True).start()
    try:
        while not enter_pressed.wait(REFRESH_SECONDS):
            elapsed = recorder.elapsed
            meters = "   ".join(
                f"{side.lower()} [{_meter(track.level)}]"
                for side, track in recorder.tracks.items()
            )
            print(f"\r  REC {report.format_time(elapsed)}   {meters} ", end="", flush=True)
            for track in recorder.tracks.values():
                if track.error:
                    print(f"\nRecording problem on {track.device.name}: {track.error}")
                    return
            if max_seconds and elapsed >= max_seconds:
                return
    except KeyboardInterrupt:
        pass  # Ctrl+C ends the call like Enter does, and the notes are still written


def _wait_for_enter(pressed: threading.Event) -> None:
    """Signal once Enter is pressed. Reads plain input, which also works in Git Bash."""
    if os.read(0, 1024):
        pressed.set()


def _meter(level: float) -> str:
    """Draw loudness as a bar. Decibels are used because hearing works that way."""
    decibels = 20 * np.log10(max(level, 1) / 32767)
    filled = int(np.clip((1 - decibels / METER_FLOOR_DB) * METER_WIDTH, 0, METER_WIDTH))
    return "#" * filled + "." * (METER_WIDTH - filled)


def _show_progress(speaker: Speaker, done: float, total: float) -> None:
    """Show how far transcription has come, on one line per side."""
    position = f"{report.format_time(done)} / {report.format_time(total)}"
    print(f"\r  {speaker}: {position}", end="\n" if done >= total else "", flush=True)


# --------------------------------------------------------------- entry point


def build_parser() -> argparse.ArgumentParser:
    """Describe every command and its options."""
    parser = argparse.ArgumentParser(
        prog="callnotes",
        description="Record a call, transcribe it locally, and summarize it.",
    )
    commands = parser.add_subparsers(required=True, metavar="command")

    def add(name: str, run: Command, text: str) -> argparse.ArgumentParser:
        """Register one command and the function that runs it."""
        command = commands.add_parser(name, help=text, description=text)
        command.set_defaults(run=run)
        return command

    command = add("record", record, "Record a call, then transcribe and summarize it")
    command.add_argument(
        "--mic", type=int, metavar="N", help="microphone number from 'devices'"
    )
    command.add_argument(
        "--speaker", type=int, metavar="N", help="speaker number from 'devices'"
    )
    command.add_argument("--seconds", type=float, help="stop automatically after this long")
    command = add("process", process, "Redo the transcript and summary of a recording")
    command.add_argument("call", nargs="?", help="folder name in calls (default: the latest)")
    add("devices", devices, "List microphones and speakers")
    add("settings", show_settings, "Check your settings and show the active values")
    add("start", start, "Start the services early (optional)")
    add("stop", stop, "Stop the speech container, freeing GPU and memory")
    add("status", status, "Show containers and disk use")
    command = add("clean", clean, "Delete stored data to get disk space back")
    command.add_argument("what", choices=storage.CLEANABLE)
    return parser


def main() -> None:
    """Run one command. Known problems become a short message instead of a traceback."""
    if isinstance(sys.stdout, io.TextIOWrapper):
        # Transcripts can contain any script, and piped output should appear at once.
        sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    args = build_parser().parse_args()
    try:
        args.run(args, load_settings())
    except (CallNotesError, requests.RequestException) as e:
        sys.exit(f"\nError: {e}")
