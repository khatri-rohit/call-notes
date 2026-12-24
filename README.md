# call-notes

Records a call from this PC's audio (Zoho Cliq or any other app), then writes a transcript
and summary. Audio only, no video. Windows only.

When the call ends, the notes open in your browser with your own tasks at the top.

**Privacy:** recording and transcription stay on your PC. So does the summary with the
default settings. If you choose a cloud provider or an Ollama cloud model, the transcript
text is sent there, but never the audio.

**Consent:** many places require everyone's agreement before a call is recorded. Ask first.

## Set up

You need:

- Windows 10 or 11
- [uv](https://docs.astral.sh/uv/) and [Docker Desktop](https://www.docker.com/products/docker-desktop/)
- [Ollama](https://ollama.com/), installed normally or in Docker, or an API key for a cloud
  provider
- About 15 GB of free disk space, most of it for the speech container
- An NVIDIA GPU is recommended. Without one, set `SPEECH_DEVICE=cpu`

Then, in this folder:

```
cp .env.example .env
ollama pull qwen3.5:4b
uv run callnotes start
```

The first start downloads the speech container and model, which takes a while.

## Settings

Settings live in `.env`, which is not in Git, so your own values stay private. Any line you
leave out uses the default from [.env.example](.env.example). Mistakes are reported before
a recording starts.

| Setting | Meaning |
|---|---|
| `DATA_DIR` | Folder for recordings, notes and the speech model. A full path works too |
| `KEEP_AUDIO` | `no` permanently deletes the audio once the notes are written |
| `OPEN_NOTES` | `yes` opens the notes in the browser when they are ready |
| `MICROPHONE`, `SPEAKER` | Part of a device name. Blank uses the Windows default |
| `SPEECH_DEVICE` | `cuda` for an NVIDIA GPU, `cpu` for any PC (much slower) |
| `SPEECH_MODEL` | Whisper model in faster-whisper format |
| `LANGUAGE` | Language spoken, such as `en` or `hi`. Blank detects it |
| `VOCABULARY` | Names and terms that get misheard, separated by commas |
| `SPEECH_PORT` | Port of the speech container. Change it if 8010 is taken |
| `SPEECH_MEMORY` | Most memory the speech container may use |
| `SPEECH_IDLE_SECONDS` | Idle time before the speech model leaves the GPU |
| `SUMMARY_PROVIDER` | `ollama`, or `openai` for any OpenAI-compatible provider |
| `SUMMARY_URL` | Address of the provider |
| `SUMMARY_MODEL` | Model that writes the notes |
| `SUMMARY_API_KEY` | Secret key for a cloud provider. Keep it in `.env` only |
| `SUMMARY_LANGUAGE` | Language the notes are written in |
| `YOUR_NAME` | Your name on calls, so tasks given to you by name count as yours |

`uv run callnotes settings` checks everything and shows what is active.

### Use a cloud provider for the summary

Put these lines in `.env`, with your provider's address, model and key:

```
SUMMARY_PROVIDER=openai
SUMMARY_URL=https://api.openai.com/v1
SUMMARY_MODEL=your-model-name
SUMMARY_API_KEY=your-key
```

### Change where data is stored

Set `DATA_DIR`, for example to `D:/CallNotes`. Existing files are not moved. Run
`uv run callnotes stop` first, then move the old folder's contents yourself to keep your
calls and avoid downloading the speech model again.

### Change a setting for a while

To change a setting for one terminal session, put `CALLNOTES_` before its name:

```
$env:CALLNOTES_SUMMARY_MODEL = "llama3.1:8b"    # PowerShell
export CALLNOTES_SUMMARY_MODEL=llama3.1:8b      # Git Bash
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
| `uv run callnotes settings` | Check your settings and show the active values |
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
                                 ├─> Whisper ─> transcript.txt ─> LLM ─> notes.html
speakers (loopback) ─> them.wav ─┘   (Docker)                           notes.md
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
| `config.py` | Reads and checks the settings |
| `storage.py` | Where files live: `Call` is one call's folder |
| `wav.py` | The one audio format used everywhere |
| `audio.py` | Finds devices and records: `Track` is one side, `Recorder` is both |
| `transcription.py` | Recordings to timed lines of text |
| `summary.py` | Transcript to `CallNotes`, including the prompt |
| `report.py` | Notes and transcript to Markdown |
| `page.py` | Notes to the web page, using `page.html` |
| `services.py` | Starts Whisper, checks the summary provider |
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

Everything large is in `DATA_DIR`: `speech-models` and `calls`. uv keeps its downloads in
`../call-notes-data/uv-cache`, which is set in `pyproject.toml`.
Recordings take about 230 MB per hour of call. To remove everything, run
`uv run callnotes clean all`, then delete both folders.

## License

[MIT](LICENSE)
