# call-notes

Records calls on Windows, transcribes them on this PC, and turns them into notes. Python 3.11, `uv`.

**The code is the only source of truth.** Each module begins with what it does and why. Begin with
`src/callnotes/models.py` for the data, and `web/src/state.ts` for the window. Tests say what must stay true.

[docs/deployment.md](docs/deployment.md) is the only document: how a change reaches users. Never write a document
that explains how the code works, or a plan. Put a reason beside the code that it protects.

## Checks

```
uv run ruff format
uv run ruff check
uv run mypy
uv run pytest
```

## Rules

- If a reason written in the code turns out wrong, say so and ask. Do not quietly build something else.
- The command line keeps working after every step.
- Only `cli.py` prints. Every public function has a one-line description.
- Never record a real microphone in a test, and never put content from real calls in the project.
- Audio never leaves this PC.
- Commit only when asked, as Rohit Khatri, without AI attribution.
- Text for the user is short and plain.
