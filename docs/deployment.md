# Deployment

How a change gets from this folder to the people who use the app. Last checked on 2 January 2027.

## Where it runs

Nothing is hosted. There is no server, no website and no cloud account of ours.

| Part | Where | Comes from |
|---|---|---|
| The code | [github.com/khatri-rohit/call-notes](https://github.com/khatri-rohit/call-notes), public | `main` is what users get |
| The app | Each user's Windows PC, run from a clone of the repository | `git clone`, then `uv` |
| The built window | In the repository, `src/callnotes/web/` | `npm run build` in `web/`. Users need no Node |
| Speech to text | A Docker container on the same PC, at `127.0.0.1` only | The image in `compose.yaml`, pinned by digest |
| Notes model | Ollama on the same PC, or a provider that the user chooses | The user's settings |
| Recordings and notes | The user's data folder, outside the repository | Never uploaded, and not touched by an update |

There is **no release, no installer and no version tag** yet.

## The pipeline

```
branch ──push──> check (GitHub Actions) ──pull request──> check again ──squash merge──> main ──git pull──> user
```

The only workflow is [check.yml](../.github/workflows/check.yml). It runs on every push and every pull request, on
Windows, and takes about 1.5 minutes:

1. Python: format, lint, types, tests.
2. Writes `web/src/contract.ts` from the Python types.
3. Window: format, types, tests, build.
4. Fails if the built window or `contract.ts` in the commit is not exactly what it just built.

It publishes nothing and needs no secrets.

**`main` is not protected.** GitHub lets you merge while the check is red, so look at it yourself first.

## Publish a change

1. Make a branch, and change the code.
2. If anything in `web/` or the types in `contract.py` changed, build, or step 4 of the check fails:

   ```
   uv run python -m callnotes.typescript
   cd web
   npm ci
   npm run format
   npm run build
   ```

3. Run the checks in [CONTRIBUTING.md](../CONTRIBUTING.md#checks).
4. Push, open a pull request, wait for a green check, and squash merge. It is live for everyone who updates.

## Update a PC

Quit the app first, with the right mouse button on its icon near the clock. Then, in the project folder:

```
git pull
uv sync
```

Open the app again. `uv sync` matters because the desktop shortcut starts the app without checking its packages.
If `compose.yaml` changed, also run `uv run callnotes stop` and `uv run callnotes start`.

If the project folder was moved: `uv sync`, then `uv run callnotes shortcut`.

## Go back

- **For everyone:** revert the pull request on GitHub, and merge that.
- **On one PC:** `git checkout <commit>`, then `uv sync`. `git checkout main` returns to the newest.

Old versions refuse pages that a newer page format wrote. The format is `FORMAT_VERSION` in `codec.py`. Before
raising it, know that users cannot go back without losing sight of pages saved since.

## Update the speech container

The image never changes by itself. Put the new digest in `compose.yaml`, run `uv run callnotes stop` and `start`, and
process one recording before you merge. Users download about 9 GB again.

## What an installer still needs

1. **No project folder.** `PROJECT_ROOT` in `config.py` finds `.env.example` and the Docker files next to the source.
   An installed app has no such folder.
2. **No Docker.** Speech needs the container today, which is too much to ask of a normal user.
3. **A build job** that packs the app, and publishes it as a GitHub release with a version number.
4. **A signature.** Without one, Windows warns people before they open the installer.
