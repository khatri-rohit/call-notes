# call-notes

Records a call from this PC's audio (Zoho Cliq or any other app), then writes a transcript
and summary. Audio only, no video.

**Privacy:** recording and transcription stay on this PC. The transcript text is sent to
Ollama cloud for the summary, unless SUMMARY_MODEL in .env is a local model.

```
microphone ──────────> me.wav ───┐
                                 ├─> Whisper (Docker) ─> transcript ─> Ollama cloud model ─> notes.md
speakers (loopback) ─> them.wav ─┘
```

The recorder runs on Windows because containers cannot hear Windows audio.

## Use

These are PowerShell commands. In Git Bash, write `./callnotes.cmd record` instead of
`.\callnotes record`, and the same for the others.

| Command | What it does |
|---|---|
| `.\callnotes record` | Record. Press Enter when the call ends; notes follow automatically |
| `.\callnotes stop` | Stop the containers, free GPU and memory |
| `.\callnotes start` | Start the containers early (optional, `record` does it when needed) |
| `.\callnotes process [call]` | Redo the notes of a recording (default: the latest) |
| `.\callnotes devices` | List microphones and speakers |
| `.\callnotes status` | Show containers and disk use |
| `.\callnotes clean models\|calls\|all` | Delete stored data, after confirmation |

Docker Desktop must be running for the notes, not for the recording.

## Before a call

- Tell everyone you are recording.
- Wear headphones, or your microphone also picks up the other side.
- Watch the two meters. If `them` stays flat, pick the right speaker with `--speaker N`.
- Do not switch headphones mid-call. Mute music, since all sound on that speaker is recorded.

## Storage

Everything large is in `../call-notes-data`: `speech-models`, `calls`, `venv`.
Recordings take about 230 MB per hour of call. To remove the project completely, run
`.\callnotes clean all`, then delete both folders. The speech image is shared with
`agent-speaches`, so `clean` leaves it alone.

Summaries use the existing `ollama` container, which this project never starts or stops.
Models, addresses and language are set in `.env`.
# call-notes
