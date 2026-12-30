"""The command line: reads commands, calls the other modules, and prints the results.

This is the only module that prints or reads input.
"""

import argparse
import dataclasses
import io
import os
import queue
import sys
import threading
import webbrowser
from collections.abc import Callable
from typing import assert_never

import numpy as np
import requests

from callnotes import (
    apps,
    audio,
    checks,
    clipboard,
    live,
    pipeline,
    report,
    services,
    session,
    shortcut,
    sources,
    storage,
    view,
)
from callnotes.config import Settings, load_settings
from callnotes.models import CallNotesError, Speaker
from callnotes.pipeline import Stage, SummarizingPart, Transcribed
from callnotes.sources import OneApp, TheirSource
from callnotes.storage import Call
from callnotes.store import Kind, PageInfo, Store

METER_WIDTH = 10
METER_FLOOR_DB = -60  # level of an empty meter; a full one is 0 dB
REFRESH_SECONDS = 0.15
STATUS_WIDTH = 60

Command = Callable[[argparse.Namespace, Settings], None]


def record(args: argparse.Namespace, settings: Settings) -> None:
    """Record until the user presses Enter, then write the notes."""
    with sources.open_audio() as system:
        me = sources.choose_microphone(system, args.mic, settings.microphone)
        app = args.app or (settings.app if args.speaker is None else "")
        them: TheirSource = (
            OneApp(apps.find_app(app))
            if app
            else sources.choose_speaker(system, args.speaker, settings.speaker)
        )
    app_name = them.app.name if isinstance(them, OneApp) else ""
    print(f"Me:   {me.name}\nThem: {them.name}")
    if isinstance(them, OneApp) and them.app.is_browser:
        print("WARNING: This is a browser, so the sound of all its tabs is recorded.")
    print("Tell everyone on the call that you are recording.")
    if args.live and settings.uses_cloud_summary:
        print("The words of this call go to your summary provider while you talk.")
    print("Press ENTER when the call ends.\n")
    events: queue.Queue[session.Event] = queue.Queue()
    call_state = session.Idle(settings).start(
        session.Picked(app_name, sources.plain_name(them), me.name),
        events.put,
        with_notes=args.live,
    )
    try:
        _show_meters(call_state, args.seconds, events)
        call = call_state.call
        silent = {side for side, track in call_state.tracks.items() if track.was_silent}
    finally:
        call_state.stop()

    print(f"\n\nCall saved: {call.folder}\nWriting your notes...")
    for side in silent:
        who = "Your microphone" if side is Speaker.ME else "The other side"
        help_text = apps.APPS_HELP if app_name else sources.DEVICE_HELP
        print(f"WARNING: {who} was silent. {help_text}")
    _write_notes(settings, call, app_name)


def process(args: argparse.Namespace, settings: Settings) -> None:
    """Redo the notes of an existing recording."""
    _write_notes(settings, storage.find_call(settings, args.call))


def list_pages(args: argparse.Namespace, settings: Settings) -> None:
    """List all pages, or those that contain some words."""
    found = Store(settings).list(" ".join(args.words))
    if not found:
        print("Nothing found." if args.words else "There are no notes yet.")
    for info in found:
        print(f"{info.id:20}{_describe(info)}")


def show(args: argparse.Namespace, settings: Settings) -> None:
    """Print the notes of one page, or copy them."""
    store = Store(settings)
    info = store.find(" ".join(args.page))
    match info.kind:
        case Kind.PAGE:
            text = report.format_notes(store.load(info.id))
        case Kind.TEXT:
            text = store.load_text(info.id) + "\n"
        case Kind.UNFINISHED:
            raise CallNotesError(
                f"{info.id} has no notes yet. Make them with:\n"
                f"  uv run callnotes process {info.id}"
            )
        case Kind.DAMAGED:
            store.load(info.id)  # explains what is wrong
            return
        case _:
            assert_never(info.kind)
    if args.copy:
        clipboard.copy(text)
        print(f"Copied the notes of {info.id}.")
        return
    print(text)
    web_page = store.folder(info.id).web_page
    if web_page.exists():
        print(f"Web page: {web_page}")


def devices(_args: argparse.Namespace, _settings: Settings) -> None:
    """List the microphones and speakers that can be recorded."""
    with sources.open_audio() as system:
        found = sources.list_devices(system)
        defaults = {
            sources.choose_microphone(system).device.index,
            sources.choose_speaker(system).device.index,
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


def show_apps(_args: argparse.Namespace, _settings: Settings) -> None:
    """List the apps that can be recorded on their own."""
    print("Apps (--app NAME, or --app NUMBER when a name appears twice)")
    for app in apps.list_apps():
        state = "playing sound" if app.is_playing else "uses sound" if app.has_sound else ""
        print(f"  {app.process_id:6}  {app.name:28} {state}".rstrip())
    print("An app without a window may be missing here, but its name still works.")


def check_model(args: argparse.Namespace, settings: Settings) -> None:
    """Test whether the language model writes correct notes, using made-up calls."""
    services.check_summary_provider(settings)
    print(f"Asking {settings.summary_model} for notes of made-up calls...")
    runs: int = args.runs
    results = checks.check_model(settings, runs, lambda n: print(f"  run {n} of {runs}"))
    for way, answers in results.items():
        print(way)
        for question, passed in answers.items():
            print(f"  {'ok    ' if passed == runs else 'FAILED'}  {passed}/{runs}  {question}")
    if not all(n == runs for answers in results.values() for n in answers.values()):
        raise CallNotesError("This model makes mistakes that would end up in your notes.")
    print("This model is good enough for call notes.")


def show_settings(_args: argparse.Namespace, settings: Settings) -> None:
    """Show the active settings, with the API key hidden."""
    for field in dataclasses.fields(settings):
        if field.name == "mode":  # chosen in the window; the command line is always Work
            continue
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
    """Start the speech container before it is needed."""
    pipeline.prepare_services(settings, _print_event)


def open_window(_args: argparse.Namespace, _settings: Settings) -> None:
    """Open the window, and wait until the user quits it."""
    from callnotes import desktop  # loads a lot that no other command needs

    print("The window opens. Closing it leaves an icon near the clock. Quit it there.")
    desktop.open_app()


def add_shortcut(_args: argparse.Namespace, _settings: Settings) -> None:
    """Add the app to the desktop and the Start menu."""
    for file in shortcut.add_shortcuts():
        print(f"Added {file}")
    print("Double-click call-notes to open it. Run this again if you move the project folder.")


def stop(_args: argparse.Namespace, settings: Settings) -> None:
    """Stop the speech container to free GPU and memory."""
    with storage.recording_lock(settings):
        services.stop_speech_server(settings)
    print("Stopped. GPU and memory are released; your files are kept.")


def status(_args: argparse.Namespace, settings: Settings) -> None:
    """Show the containers and how much disk space each data folder uses."""
    print(services.list_containers(settings).rstrip())
    print(f"\nStorage in {settings.data_dir}")
    for folder in sorted(settings.data_dir.glob("*")):
        if folder.is_dir():
            print(f"  {folder.name:15} {storage.folder_size_gb(folder):6.2f} GB")


def clean(args: argparse.Namespace, settings: Settings) -> None:
    """Delete stored data, after listing it and asking for confirmation."""
    folders = storage.cleanable_folders(settings, args.what)
    if not folders:
        print("Nothing to delete.")
        return
    print("This permanently deletes:")
    for folder in folders:
        print(f"  {folder}  ({storage.folder_size_gb(folder):.2f} GB)")
    if args.what in ("calls", "all"):
        print("That includes every recording, transcript and note.")
    if args.what == "pages":
        print("These are the pages without a call. Your calls are kept.")
    if input("Type yes to continue: ").strip().lower() != "yes":
        print("Nothing was deleted.")
        return
    with storage.recording_lock(settings):
        if args.what != "pages":
            services.stop_speech_server(settings)  # releases the model files
        storage.delete_folders(folders)
    print("Deleted.")


def _describe(info: PageInfo) -> str:
    """Say what a page is about, or why it has no title."""
    if info.kind is Kind.PAGE:
        return report.heading(info.page) if info.page else ""
    return f"({view.about(info)})"


def _write_notes(settings: Settings, call: Call, app: str = "") -> None:
    """Turn a recording into notes, show them, and open the page."""
    try:
        page = pipeline.write_notes(settings, call, _print_event, app)
    except (CallNotesError, requests.RequestException) as e:
        raise CallNotesError(
            f"{e}\nYour recording is safe. Try again with:\n"
            f"  uv run callnotes process {call.name}"
        ) from e
    if page is None:
        print("No speech was found in this recording, so there is nothing to summarize.")
        return
    print(f"\n{report.format_notes(page)}\nSaved: {call.web_page}")
    if not settings.keep_audio:
        print("Audio deleted, because KEEP_AUDIO is no.")
    if settings.open_notes:
        webbrowser.open(call.web_page.as_uri())


def _print_event(event: pipeline.Event) -> None:
    """Show what the pipeline is doing."""
    match event:
        case Stage.STARTING_SERVICES:
            print("Starting services...")
        case Stage.DOWNLOADING_SPEECH_MODEL:
            print("Downloading the speech model (one time, about 1.6 GB)...")
        case Stage.SERVICES_READY:
            print("Ready.")
        case Stage.TRANSCRIBING:
            print("\nTranscribing...")
        case Stage.SUMMARIZING:
            print("Summarizing...")
        case Transcribed(speaker, done, total):
            position = f"{report.format_time(done)} / {report.format_time(total)}"
            end = "\n" if done >= total else ""
            print(f"\r  {speaker}: {position}", end=end, flush=True)
        case SummarizingPart(number, total_parts):
            print(f"  part {number} of {total_parts}")
        case _:
            assert_never(event)


def _print_live(event: session.Event) -> None:
    """Show what was said, or what changed in the notes."""
    match event:
        case live.NewLine(line):
            print(report.format_transcript([line]), end="")
        case live.Hearing():
            pass  # the complete line follows, and printed text cannot change
        case live.NewNotes(before, page):
            for change in report.format_changes(before, page):
                print(f"        >> {change}")
        case live.Status(status):
            if status.reason:
                print(f"  {status.reason}")
        case live.Trouble(message):
            print(f"  {message}")
        case audio.Switched() | audio.Silent() | audio.HeardAgain() | audio.Failed():
            print(f"  {session.describe(event)}")
        case _:
            _print_event(event)


def _show_meters(
    call: session.InCall, max_seconds: float | None, events: queue.Queue[session.Event]
) -> None:
    """Redraw the timer and level meters until Enter, Ctrl+C, the time limit or an error.
    Lines and notes of a live call are printed above them."""
    enter_pressed = threading.Event()
    threading.Thread(target=_wait_for_enter, args=(enter_pressed,), daemon=True).start()
    try:
        while not enter_pressed.wait(REFRESH_SECONDS):
            elapsed = call.elapsed
            while not events.empty():
                print("\r" + " " * STATUS_WIDTH, end="\r")
                _print_live(events.get())
            meters = "   ".join(
                f"{side.lower()} [{_meter(track.level)}]" for side, track in call.tracks.items()
            )
            print(f"\r  REC {report.format_time(elapsed)}   {meters} ", end="", flush=True)
            for track in call.tracks.values():
                if track.error:
                    print(f"\nRecording problem on {track.source.name}: {track.error}")
                    return
            if max_seconds and elapsed >= max_seconds:
                return
    except KeyboardInterrupt:
        pass  # Ctrl+C ends the recording, just like Enter


def _wait_for_enter(pressed: threading.Event) -> None:
    """Signal when Enter is pressed. Plain input is used because it works in Git Bash."""
    if os.read(0, 1024):
        pressed.set()


def _meter(level: float) -> str:
    """Draw loudness, in decibels, as a bar."""
    decibels = 20 * np.log10(max(level, 1) / 32767)
    filled = int(np.clip((1 - decibels / METER_FLOOR_DB) * METER_WIDTH, 0, METER_WIDTH))
    return "#" * filled + "." * (METER_WIDTH - filled)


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

    add("app", open_window, "Open the window")
    add("shortcut", add_shortcut, "Add the app to the desktop and the Start menu")
    command = add("record", record, "Record a call, then transcribe and summarize it")
    command.add_argument(
        "--mic", type=int, metavar="N", help="microphone number from 'devices'"
    )
    theirs = command.add_mutually_exclusive_group()
    theirs.add_argument(
        "--app", metavar="NAME", help="record only this app, such as Cliq (see 'apps')"
    )
    theirs.add_argument(
        "--speaker", type=int, metavar="N", help="speaker number from 'devices'"
    )
    command.add_argument(
        "--live", action="store_true", help="show lines and notes during the call"
    )
    command.add_argument("--seconds", type=float, help="stop automatically after this long")
    command = add("process", process, "Redo the transcript and summary of a recording")
    command.add_argument("call", nargs="?", help="folder name in calls (default: the latest)")
    command = add("list", list_pages, "List your notes, newest first")
    command.add_argument("words", nargs="*", help="only notes that contain these words")
    command = add("show", show, "Show the notes of a call")
    command.add_argument(
        "page", nargs="*", help="name from 'list', or words in it (default: the latest)"
    )
    command.add_argument("--copy", action="store_true", help="copy the notes instead")
    add("devices", devices, "List microphones and speakers")
    add("apps", show_apps, "List apps that can be recorded on their own")
    command = add("check-model", check_model, "Test the language model with made-up calls")
    command.add_argument("--runs", type=int, default=3, choices=range(1, 21), metavar="N")
    add("settings", show_settings, "Check your settings and show the active values")
    add("start", start, "Start the services early (optional)")
    add("stop", stop, "Stop the speech container, freeing GPU and memory")
    add("status", status, "Show containers and disk use")
    command = add("clean", clean, "Delete stored data to get disk space back")
    command.add_argument("what", choices=storage.CLEANABLE)
    return parser


def main() -> None:
    """Run one command, showing known problems as a short message."""
    if isinstance(sys.stdout, io.TextIOWrapper):
        # UTF-8 for transcripts in any language; line buffering for piped output.
        sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    args = build_parser().parse_args()
    try:
        args.run(args, load_settings())
    except KeyboardInterrupt:
        sys.exit("\nStopped.")
    except (CallNotesError, requests.RequestException) as e:
        sys.exit(f"\nError: {e}")
