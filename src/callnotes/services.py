"""Manage our Whisper container, and check the provider that writes the summary.

The app starts and stops Whisper. It never starts or stops the summary provider.
"""

import os
import subprocess

import requests

from callnotes.config import PROJECT_ROOT, Settings
from callnotes.models import CallNotesError


def _compose(settings: Settings, *args: str) -> str:
    """Run a Docker Compose command and return what it wrote. If it fails, its last lines
    become the error message, because a window has no terminal to show them.

    Our settings are passed as environment variables, which fill in compose.yaml.
    """
    files = ["-f", "compose.yaml"]
    if settings.speech_device == "cuda":
        files += ["-f", "compose.gpu.yaml"]
    command = ["docker", "compose", *files, "--progress", "quiet", *args]
    env = {
        **os.environ,
        "DATA_DIR": settings.data_dir.as_posix(),
        "SPEECH_PORT": str(settings.speech_port),
        "SPEECH_MEMORY": settings.speech_memory,
        "SPEECH_IDLE_SECONDS": str(settings.speech_idle_seconds),
    }
    try:
        # Without its own stdin, Docker can freeze while we wait for Enter on ours.
        done = subprocess.run(
            command,
            cwd=PROJECT_ROOT,
            env=env,
            check=True,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except FileNotFoundError as e:
        raise CallNotesError("Docker is not installed, or not on the PATH.") from e
    except subprocess.CalledProcessError as e:
        said = "\n".join((e.stderr or e.stdout or "").strip().splitlines()[-4:])
        raise CallNotesError(
            f"Docker reported an error. Is Docker Desktop running?\n{said}".strip()
        ) from e
    return done.stdout


def start_speech_server(settings: Settings) -> None:
    """Start the Whisper container and wait until it is healthy."""
    _compose(settings, "up", "-d", "--wait", "--remove-orphans")


def stop_speech_server(settings: Settings) -> None:
    """Stop and remove the container. The downloaded model stays on disk."""
    _compose(settings, "down")


def list_containers(settings: Settings) -> str:
    """Return this project's containers and their state, as a table."""
    return _compose(settings, "ps", "--format", "table {{.Name}}\t{{.Status}}")


def has_speech_model(settings: Settings) -> bool:
    """Whether the Whisper model is already downloaded."""
    response = requests.get(f"{settings.speech_url}/v1/models", timeout=30)
    response.raise_for_status()
    return any(
        model["id"] == settings.speech_model for model in response.json()["data"]
    )


def download_speech_model(settings: Settings) -> None:
    """Download the Whisper model, and return when it is finished."""
    url = f"{settings.speech_url}/v1/models/{settings.speech_model}"
    requests.post(url, timeout=3600).raise_for_status()


def check_summary_provider(settings: Settings) -> None:
    """Make sure the provider answers and accepts the API key, or say what to correct.

    Only Ollama is asked whether it has the model. Other providers do not list them all.
    """
    if not settings.uses_notes:
        return
    is_ollama = settings.summary_provider == "ollama"
    url = settings.summary_url + ("/api/tags" if is_ollama else "/models")
    try:
        response = requests.get(url, headers=settings.summary_headers, timeout=15)
    except requests.RequestException as e:
        raise CallNotesError(
            f"The summary provider is not answering at {settings.summary_url}. "
            "Start it, or correct SUMMARY_URL in .env."
        ) from e
    if response.status_code in (401, 403):
        raise CallNotesError("The summary provider refused SUMMARY_API_KEY.")
    if not is_ollama:
        return
    response.raise_for_status()
    if all(m["name"] != settings.summary_model for m in response.json()["models"]):
        raise CallNotesError(
            f"Ollama does not have {settings.summary_model}. "
            f"Get it with: ollama pull {settings.summary_model}"
        )
