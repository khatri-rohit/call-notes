# call-notes

Records a call from this PC's audio (Zoho Cliq or any other app), then writes a transcript
and summary. Audio only, no video. Windows only.

**Privacy:** recording and transcription stay on this PC. The transcript text is sent to
Ollama cloud for the summary, unless `SUMMARY_MODEL` in `.env` is a local model.

## Set up

You need [uv](https://docs.astral.sh/uv/), Docker Desktop, an NVIDIA GPU, and a running
`ollama` container that has the summary model. Then, in this folder:

```
cp .env.example .env
uv sync
```

## Use

Run these from this folder. They are the same in PowerShell and Git Bash.

| Command | What it does |
|---|---|
| `uv run callnotes record` | Record. Press Enter when the call ends; notes follow automatically |
| `uv run callnotes stop` | Stop the speech container, free GPU and memory |
| `uv run callnotes start` | Start the services early (optional, `record` does it when needed) |
| `uv run callnotes process [call]` | Redo the notes of a recording (default: the latest) |
| `uv run callnotes devices` | List microphones and speakers |
| `uv run callnotes status` | Show containers and disk use |
| `uv run callnotes clean models` | Delete stored data, after confirmation. Also `calls` or `all` |

Docker Desktop must be running for the notes, not for the recording.

### Before a call

- Tell everyone you are recording.
- Wear headphones, or your microphone also picks up the other side.
- Watch the two meters. If `them` stays flat, pick the right speaker with `--speaker N`.
- Do not switch headphones mid-call. Mute music, since all sound on that speaker is recorded.

## How it works

```
microphone ──────────> me.wav ───┐
                                 ├─> Whisper ─> transcript.txt ─> Ollama ─> notes.md
speakers (loopback) ─> them.wav ─┘   (Docker)
```

1. **Record.** Windows can hand out a copy of what a speaker is playing, called loopback.
   That is "Them"; the microphone is "Me". Two files means we always know which side spoke.
2. **Transcribe.** Each file goes to Whisper in pieces of up to 5 minutes. The words that
   come back are joined into lines, and both sides are merged by time.
3. **Summarize.** A language model turns the transcript into fixed fields (decisions, action
   items and so on). Its reply is checked before it is used.

The recorder runs on Windows because containers cannot hear Windows audio. The recording is
saved before anything else happens, so a later failure never costs you the call.

### The code

Read the files in `src/callnotes` in this order. Each one only uses those above it.

| File | Job |
|---|---|
| `models.py` | The data: `Utterance` (a spoken line), `ActionItem`, `CallNotes` |
| `config.py` | Reads `.env` into `Settings` |
| `storage.py` | Where files live: `Call` is one call's folder |
| `wav.py` | The one audio format used everywhere |
| `audio.py` | Finds devices and records: `Track` is one side, `Recorder` is both |
| `transcription.py` | Recordings to timed lines of text |
| `summary.py` | Transcript to `CallNotes`, including the prompt |
| `report.py` | Notes and transcript to Markdown |
| `services.py` | Starts Whisper, checks Ollama |
| `cli.py` | The commands, and everything printed on screen |

### Check your changes

```
uv run ruff format
uv run ruff check
uv run mypy
uv run pytest
```

`ruff check` also fails when a public function has no description.

## Storage

Everything large is in `../call-notes-data`: `speech-models`, `calls` and `uv-cache`.
Recordings take about 230 MB per hour of call. To remove the project completely, run
`uv run callnotes clean all`, then delete both folders. The speech image is shared with
`agent-speaches`, so `clean` leaves it alone.
