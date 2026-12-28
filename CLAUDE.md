# call-notes

Records calls on Windows, transcribes them on this PC, and turns them into notes. Python 3.11, `uv`.

**Continue here:** [docs/plan.md](docs/plan.md) says which step is next and when it is done. Tick its
boxes as you finish.

| Read | For |
|---|---|
| [docs/plan.md](docs/plan.md) | Order of work, tasks, the notes prompt |
| [docs/architecture.md](docs/architecture.md) | Decisions, modules, types, data |
| [docs/design.md](docs/design.md), [docs/mockup/index.html](docs/mockup/index.html) | The agreed look and behaviour |
| [docs/reference.md](docs/reference.md) | Lessons, test methods, phase 3 prompts |

## Checks

```
uv run ruff format
uv run ruff check
uv run mypy
uv run pytest
```

## Rules

- The decisions in the architecture are agreed. If one turns out wrong, say so and ask. Do not
  quietly build something else.
- The command line keeps working after every step.
- Only `cli.py` prints. Every public function has a one-line description.
- Never record a real microphone in a test, and never put content from real calls in the project.
- Audio never leaves this PC.
- Commit only when asked, as Rohit Khatri, without AI attribution.
- Text for the user is short and plain.
