# call-notes

Never forget what was agreed on a call. call-notes records a call on your Windows PC, writes
a transcript, and opens a page of notes when you hang up: your tasks first, then what others
owe you, decisions and open questions. Each note can show the exact words it came from.

You choose your microphone and one app, such as Zoho Cliq, and only those two are recorded.
You can also record a whole speaker, which works with any call app. Nothing joins the call
and no app needs connecting.

- **Private by default.** Audio never leaves your PC. With the default settings, neither
  does the transcript. If you choose a cloud model for the summary, the transcript text is
  sent to that provider.
- **Ask before you record.** Many places require everyone's agreement, and your company may
  have its own rules.

## Set up

### 1. Install what it needs

| Needed                                                            | Notes                                                                                               |
| ----------------------------------------------------------------- | --------------------------------------------------------------------------------------------------- |
| Windows 10 or 11                                                  | Other systems are not supported                                                                     |
| [Git](https://git-scm.com/)                                       | To download the project                                                                             |
| [uv](https://docs.astral.sh/uv/getting-started/installation/)     | Installs Python and all packages for you                                                            |
| [Docker Desktop](https://www.docker.com/products/docker-desktop/) | Runs the speech-to-text model                                                                       |
| [Ollama](https://ollama.com/download)                             | Writes the summary. Not needed if you [use a cloud provider](#use-a-cloud-provider-for-the-summary) |
| About 15 GB of free disk space                                    | The speech container alone is about 9 GB                                                            |
| NVIDIA GPU                                                        | Recommended. Without one it still works, but slowly                                                 |

### 2. Download the project

```
git clone https://github.com/khatri-rohit/call-notes.git
cd call-notes
```

### 3. Get the models

Start Docker Desktop and Ollama, then run:

```
ollama pull qwen3.5:4b
uv run callnotes-app
```

The window asks three things: your name, who writes the notes, and how speech is recognised.
**No NVIDIA GPU?** Choose "Processor" in the last one. Then load the speech model:

```
uv run callnotes start
```

The first start downloads about 10 GB, so give it time. It is finished when it says `Ready.`
If your Ollama runs in Docker, use `docker exec ollama ollama pull qwen3.5:4b` instead, where
the first `ollama` is the name of your container.

### 4. Try it without a call

Play any video with speech, then run:

```
uv run callnotes record
```

Say a few words yourself. Both meters should move: `me` for your microphone and `them` for
the video. Press **Enter**, and the notes open in your browser. If a meter stays flat, see
[Problems](#problems).

## The window

```
uv run callnotes-app
```

The first time, the window asks your name, who writes the notes, and whether speech is ready.
Later, **Settings** is at the top. What you change there
wins over a `.env` file, so the window alone is enough.

Choose the app and your microphone in the sentence, then press **Start**. Open tasks from every
call sit on this page. Search finds the sentence, not the names of JSON fields.

While you talk, tasks, decisions and open questions appear, and **Conversation** shows every line
with the important words marked. **Mark** keeps the last line as your note. Type anywhere to add
one. **All notes** looks something up without ending the call. Click the app's name at the bottom
to record something else, without stopping the call. Ctrl + Alt + M marks from anywhere.

After **End call**, the notes are made again from the full recording. Then you can:

- point at a note and press **Why?** to see the words behind it,
- tick a task, or click any text to correct it: a note, a date, the title or the other person's
  name. The app never changes a note that you touched,
- ask for something in the floating line: a message, a table, a flowchart, a system diagram or
  a chart. Type it and press **Enter**. Or press **Speak**, say it, press again, then Enter.
  Holding Speak or Ctrl + Space puts the words in the line; they are not sent until Enter. Speak
  again to go on: the new words are added to what is there.
  **Stop** drops a request that is taking too long,
- click a part and say what to change. Drag a box to move it, or click it to rename or remove it,
- drag a note, a table or a diagram by its six dots to move it. Under another heading a note becomes that
  kind, such as a decision. The arrows beside a heading move the whole section, on every page,
- go back with **Undo** or Ctrl + Z, and forward with **Redo** or Ctrl + Y. **Back** or Alt + Left shows where
  you were before.

A note without a title gets one from its content when you first ask for something. Click it to change it.

### Several notes at once

Every note that you open gets a tab. The button at the right end of the floating line chooses what a request
is about: **This note**, **Several** or **All notes**. With **Several**, each chosen note is changed on its own, or
you get one answer from all of them. That answer is a new page, which shows the exact words and the notes it
comes from. The same button lists what is running, and stops it.

With a cloud model, the words of all chosen notes are sent to it. For **All notes** those are the 8 that fit your
question best.

Drag the floating line by its left end to put it at the top, the bottom or a corner. A double-click there puts
it back.

**New page** is the same without a call. Closing the window leaves an icon near the clock. From
there, call-notes offers to take notes when the app you chose begins to use your microphone. If you
never chose one, or chose all sound, any known call app counts. The offer stays above other windows.
Ctrl + Alt + N opens the window. Ctrl + Alt + M marks during a call. To quit, click the icon with
the right mouse button. A recording starts only when you say so.

New users without a `.env` keep files in `%LOCALAPPDATA%\call-notes`. The window saves settings in
`%APPDATA%\call-notes`. An API key goes to Windows Credential Manager, never into that file. If
there is a `.env`, it gives the values that you did not change in the window.

### Open it with a double-click

Run this once, in the project folder:

```
uv run callnotes shortcut
```

**call-notes** is then on your desktop and in the Start menu, and opens without a terminal. Keep the
project folder, because the app runs from it. If you move the folder, run `uv sync` and then this again.

### Personal mode, for learning

**Work | Personal** at the top of the start page switches between two separate places. Notes, search, tasks
and the chosen app of one never show in the other. You cannot switch while recording.

- **To learn** is your list of topics. Type one and press **Enter**: it gets a page of its own for notes,
  tables and diagrams. Tick it when you have learned it.
- **Start** records a lesson, a video or a talk. Its notes are key ideas, things to learn next, and what is
  still unclear.
- Ask for an explanation, a study plan or a diagram in the line. Here the model may use what it knows, so
  check what matters. In Work it only uses your page.
- Say **add this to learning**, **update key ideas** or **mark it as learned** in the line, and your points
  change instead: they are written, corrected, joined, moved or removed. **Undo** takes it back. To get
  a table or a text about them, say so: "make a table of my key ideas".

**Move to Personal** and **Copy to Personal** are at the bottom of every page, and **Move to Work** and
**Copy to Work** in the other mode. The recording, the conversation and the history go along. A copy is
separate: changing or deleting one never touches the other. Notes stay as they are; **Improve again** makes
them new in the style of the mode they are in now.

Personal pages are in the `personal` folder of your data folder. The commands below only see Work, so
`clean` never deletes personal pages.

## Choose what gets recorded

| In the notes | Comes from                                                         |
| ------------ | ------------------------------------------------------------------ |
| **Me**       | The microphone you choose                                          |
| **Them**     | One app, or everything played on the speaker or headset you choose |

Nothing else is recorded. By default, these are your Windows default devices.

### Record only one app

Music, other apps and their notifications are left out. Open the app first, then:

```
uv run callnotes record --app cliq
```

`uv run callnotes apps` lists the names. To do this for every call, put `APP=cliq` in `.env`.

- **Use the desktop app, not the browser.** From a browser, the sound of all its tabs is
  recorded.
- If the app restarts during a call, recording continues when it is back.
- With some apps, the first word after a silence at the start of a call can be missing.
- This needs Windows 11 or a recent Windows 10.

### Record a whole speaker

To see all devices, with their numbers:

```
uv run callnotes devices
```

**For one call**, pick by number:

```
uv run callnotes record --mic 23 --speaker 26
```

**For every call**, put part of each name in `.env`. This is safer than numbers, which can
change when you plug devices in or out:

```
MICROPHONE=PHOCUS
SPEAKER=Realtek HD Audio
```

`record` shows both sides when it starts, so you can check them. The speaker must be the one
you hear the call through. Music and notifications on it are recorded too.

## Record a call

1. Put on headphones. Otherwise your microphone also picks up the other side.
2. If you record a whole speaker, mute music and other apps.
3. Tell everyone you are recording.
4. Run `uv run callnotes record` in the project folder.
5. Press **Enter** when the call ends, and leave the window open until the notes appear.
6. Run `uv run callnotes stop` when you are finished, to free GPU and memory.

Add `--live` to see lines and notes while you talk. The words then go to your summary model during
the call.

If your microphone is unplugged, recording goes on with the one that Windows uses then.

Each call gets its own folder, named after its date and time, in `../call-notes-data/calls`:

| File                           | Contents                                                  |
| ------------------------------ | --------------------------------------------------------- |
| `notes.html`                   | The page that opens after the call                        |
| `notes.md`                     | The same notes as plain text, with the transcript         |
| `transcript.txt`               | The transcript alone                                      |
| `me.wav`, `them.wav`           | The two recordings, about 230 MB per hour together        |
| `page.json`, `transcript.json` | The same notes and transcript as data, for other programs |
| `history`                      | Earlier versions of the notes, kept when you redo them    |

Under each note, **Why?** shows what was said, with the important words marked in yellow. A note
without **Why?** is one whose words were not found in the transcript, so check it yourself.

### Find earlier notes

```
uv run callnotes list
uv run callnotes list website launch
uv run callnotes show
```

`list` shows all notes, newest first. With words behind it, it shows only the notes that contain
all of them, in the title, the notes or the conversation. `show` prints the latest notes. For
others, add a name from the list, or words that only those notes contain. `show --copy` copies the
notes, ready to paste into a chat.

Calls from older versions open as well. To get titles and **Why?** for one of them, run
`uv run callnotes process` with its name, as long as its audio exists. This sends its transcript to
your summary model again.

### What to expect

- Everyone except you is called "Them". It cannot tell several people apart.
- Speech recognition mishears words, and the summary can give a task to the wrong person.
  Check important dates and tasks against the transcript.
- Notes during a call can be wrong for a moment, such as a date that is still being discussed. They
  are corrected as the call goes on, and made again at the end.

## Commands

Run them in the project folder. They are the same in PowerShell and Git Bash.

| Command                              | What it does                                                            |
| ------------------------------------ | ----------------------------------------------------------------------- |
| `uv run callnotes app`               | Open the window. `uv run callnotes-app` does it without a terminal      |
| `uv run callnotes shortcut`          | Add the app to the desktop and the Start menu                           |
| `uv run callnotes record --live`     | Show lines and notes during the call                                    |
| `uv run callnotes record`            | Record until you press Enter, then write the notes                      |
| `uv run callnotes process`           | Redo the notes of the latest call. Add a folder name for another        |
| `uv run callnotes list`              | List your notes. Add words to search                                    |
| `uv run callnotes show`              | Show the latest notes. Add a name or words for others, `--copy` to copy |
| `uv run callnotes record --app cliq` | Record only that app and your microphone                                |
| `uv run callnotes apps`              | List the apps that can be recorded                                      |
| `uv run callnotes devices`           | List microphones and speakers                                           |
| `uv run callnotes check-model`       | Test the summary model with made-up calls, 3 times. `--runs 5` for more |
| `uv run callnotes settings`          | Check your settings and show the active values                          |
| `uv run callnotes status`            | Show whether the speech container runs, and disk use                    |
| `uv run callnotes start`             | Start the speech container early, which saves time after the call       |
| `uv run callnotes stop`              | Stop it, to free GPU and memory                                         |
| `uv run callnotes clean calls`       | Permanently delete all recordings and notes, after asking               |
| `uv run callnotes clean pages`       | Permanently delete pages without a call, after asking                   |
| `uv run callnotes clean models`      | Delete the speech model, after asking. `all` also deletes all of Work  |

## Settings

Most settings are in the window, and what you change there wins. All of them can get a first value
in a file called `.env`, which you make with `cp .env.example .env`. It is not in Git, so your own values stay private. Any line you
leave out uses the default from [.env.example](.env.example). Mistakes are reported before
a recording starts.

| Setting                 | Meaning                                                                                 |
| ----------------------- | --------------------------------------------------------------------------------------- |
| `DATA_DIR`              | Folder for recordings, notes and the speech model. A full path works too                |
| `KEEP_AUDIO`            | `no` permanently deletes the audio once the notes are written                           |
| `OPEN_NOTES`            | `yes` opens the notes in the browser when they are ready                                |
| `MICROPHONE`, `SPEAKER` | Part of a device name. Blank uses the Windows default                                   |
| `APP`                   | Record only this app instead of the whole speaker, such as `cliq`                       |
| `SPEECH_DEVICE`         | `cuda` for an NVIDIA GPU, `cpu` for any PC (much slower)                                |
| `SPEECH_MODEL`          | Whisper model in faster-whisper format                                                  |
| `LANGUAGE`              | Language spoken, such as `en` or `hi`. Blank detects it                                 |
| `VOCABULARY`            | Names and terms that get misheard, separated by commas. The notes then spell them right |
| `SPEECH_PORT`           | Port of the speech container. Change it if 8010 is taken                                |
| `SPEECH_MEMORY`         | Most memory the speech container may use                                                |
| `SPEECH_IDLE_SECONDS`   | Idle time before the speech model leaves the GPU. `stop` frees it at once               |
| `SUMMARY_PROVIDER`      | `ollama`, or `openai` for any OpenAI-compatible provider                                |
| `SUMMARY_URL`           | Address of the provider                                                                 |
| `SUMMARY_MODEL`         | Model that writes the notes                                                             |
| `SUMMARY_API_KEY`       | Secret key for a cloud provider. The window keeps it in Windows Credential Manager      |
| `SUMMARY_LANGUAGE`      | Language the notes are written in                                                       |
| `YOUR_NAME`             | Your name on calls, so tasks given to you by name count as yours                        |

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

## Problems

Your recording is saved before anything else happens. If a later step fails, fix the cause
and run `uv run callnotes process`.

| Problem                                 | What to do                                                                                               |
| --------------------------------------- | -------------------------------------------------------------------------------------------------------- |
| The `them` meter stays flat             | The call plays in another app or on another speaker. [Choose it](#choose-what-gets-recorded)             |
| "The app ... is not running"            | Open the app first. `uv run callnotes apps` shows the exact name                                         |
| "Windows cannot record this app"        | Record the whole speaker instead, with `--speaker`                                                       |
| The `me` meter stays flat               | [Choose another microphone](#choose-what-gets-recorded), and check that Windows lets desktop apps use it |
| "Is Docker Desktop running?"            | Start Docker Desktop and wait until it is ready                                                          |
| Docker reports a GPU or NVIDIA error    | Update the NVIDIA driver, or set `SPEECH_DEVICE=cpu`                                                     |
| Docker says the port is in use          | Set another `SPEECH_PORT`                                                                                |
| "The summary provider is not answering" | Start Ollama, or correct `SUMMARY_URL`                                                                   |
| "Ollama does not have ..."              | Run the `ollama pull` command it shows                                                                   |
| "refused SUMMARY_API_KEY"               | Correct the key in `.env`                                                                                |
| Names or terms are misheard             | Add them to `VOCABULARY`                                                                                 |
| The wrong language is detected          | Set `LANGUAGE`, for example `en` or `hi`                                                                 |

## How it works

```
microphone ──────────> me.wav ───┐
                                 ├─> Whisper ─> transcript.txt ─> LLM ─> notes.html
speakers (loopback) ─> them.wav ─┘   (Docker)                           notes.md
```

1. **Record.** Windows can hand out a copy of what one app or one speaker is playing, called
   loopback. That is "Them"; the microphone is "Me". Two files means we always know which side spoke.
2. **Transcribe.** Each file goes to Whisper in pieces of up to 5 minutes. The words that
   come back are joined into lines, and both sides are merged by time.
3. **Make notes.** A language model gets the lines and returns tasks, decisions, questions and
   points, each with the exact words that prove it. The app looks those words up in the
   transcript, and never shows words that are not there. A long call is sent in parts.

The recorder runs on Windows because containers cannot hear Windows audio. The recording is
saved before anything else happens, so a later failure never costs you the call.

### The code

Read the files in `src/callnotes` in this order. Each one only uses those above it.

| File               | Job                                                                 |
| ------------------ | ------------------------------------------------------------------- |
| `models.py`        | The data: `Utterance` (a spoken line), `Note`, `Quote`, `Page`      |
| `config.py`        | Reads and checks the settings                                       |
| `wav.py`           | The one audio format used everywhere                                |
| `storage.py`       | Where files live: `Call` is one call's folder, and safe writes      |
| `apps.py`          | Finds running apps, and which of their processes makes sound        |
| `loopback.py`      | Records one app, through Windows                                    |
| `sources.py`       | What can be recorded: a microphone, a speaker or one app            |
| `audio.py`         | Records: `Track` is one side, `Recorder` is both                    |
| `transcription.py` | Recordings to timed lines of text                                   |
| `llm.py`           | Sends a request to the language model, and reads its JSON           |
| `edit.py`          | What you can change on a page yourself                              |
| `update.py`        | Notes so far and new lines to better notes, including the prompt    |
| `recycle.py`       | Moves a folder to the Windows recycle bin                           |
| `codec.py`         | Turns a page into JSON and back                                     |
| `report.py`        | A page to Markdown, and its opening sentence                        |
| `store.py`         | Saves, finds and undoes pages. Reads calls from older versions      |
| `review.py`        | A second look at notes: corrects opposites, shortens the live list  |
| `samples.py`       | Made-up calls that `check-model` uses                               |
| `page.py`          | A page to the web page, using `page.html`                           |
| `clipboard.py`     | Copies text                                                         |
| `ask.py`           | A request to a table, diagram, chart or text, including the prompts |
| `services.py`      | Starts Whisper, checks the summary provider                         |
| `checks.py`        | Tests a language model with a made-up call                          |
| `pipeline.py`      | All steps after a recording, without printing                       |
| `live.py`          | Follows a growing recording: lines and notes during the call        |
| `choices.py`       | Which app and devices the window chooses, and why                   |
| `session.py`       | Whether a call is running, and what is possible then                |
| `view.py`          | Pages as plain data for the window                                  |
| `improver.py`      | Runs the full pass of a finished call, one at a time                |
| `window.py`, `ui/` | What the window can ask for, and the window's page                  |
| `desktop.py`       | The window itself, its icon, the shortcut and the watch for calls   |
| `shortcut.py`      | Puts the app on the desktop and in the Start menu                   |
| `offer.py`         | The small window that offers to take notes when a call begins       |
| `cli.py`           | The commands, and everything printed on screen                      |

### Check your changes

```
uv run ruff format
uv run ruff check
uv run mypy
uv run pytest
```

`ruff check` also fails when a public function has no description.

## Uninstall

This permanently deletes your calls and personal pages as well.

1. Run `uv run callnotes clean all`.
2. Delete the project folder and the `call-notes-data` folder next to it.
3. To remove the speech container's image, run `docker images` and then
   `docker rmi` with the ID of `ghcr.io/speaches-ai/speaches`.

## License

[MIT](LICENSE)
