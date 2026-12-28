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
uv run python -m callnotes.contract
```

If you change the React window in `web/`:

```
cd web
npm ci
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
3. The React window in `web/` should keep the caret when a new note arrives (the vanilla window already does).

Open an issue for anything larger than a few files.

## The window

Python owns the API. `src/callnotes/contract.py` lists every method and event.
`uv run python -m callnotes.contract` writes the TypeScript types. The window you run today is
`src/callnotes/ui/`. React lives in `web/` and builds into `src/callnotes/web/`. To try it:

```
CALLNOTES_WINDOW=web uv run callnotes-app
```
