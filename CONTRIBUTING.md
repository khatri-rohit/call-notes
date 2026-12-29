# Contributing

The [architecture](docs/architecture.md) is agreed. If a decision is wrong, say so. Do not quietly
build something else.

## Checks

From the project folder:

```
uv run ruff format
uv run ruff check
uv run mypy
uv run pytest
uv run python -m callnotes.typescript
```

If you change the React window in `web/`:

```
cd web
npm ci
npm run format
npm run check
npm run build
```

The built files in `src/callnotes/web/` must match that build.

## Rules

- The command line keeps working after every change.
- Only `cli.py` prints. Every public function has a one-line description.
- Never record a real microphone in a test, and never put content from real calls in the project.
- Audio never leaves this PC.
- Data is untyped until it is parsed. After that, trust the type.
- Do not add a layer whose only job is to call the next one.

## First tasks

These are useful and small:

1. A search result that is only a title should still open the page.
2. After **Show** on a full-pass summary, the yellow marks should go away when you leave the page.
3. Long microphone names are cut off in the sentence on the start page.

Open an issue for anything larger than a few files.

## The window

Python owns the API: the methods of `Api` in `window.py`, and the types in `contract.py`.
`uv run python -m callnotes.typescript` writes them for the window.

The window is React, in `web/`, and is built into `src/callnotes/web/`. `npm test` there uses it like a
person does, with a pretend Python. Add a test for whatever you change.

The window from before React is still in `src/callnotes/ui/`, and will be removed. It opens with:

```
CALLNOTES_WINDOW=old uv run callnotes-app
```

The two share `ui/style.css`.
