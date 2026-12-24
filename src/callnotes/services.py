"""Manage the two services: our Whisper container, and the user's shared Ollama.

We start and stop Whisper ourselves. Ollama belongs to other projects too, so we only
check that it is ready and never manage it.
"""

import subprocess

import requests

from callnotes.config import PROJECT_ROOT, Settings
from callnotes.models import CallNotesError


def _compose(*args: str) -> None:
    """Run a Docker Compose command. Its output goes straight to the terminal."""
    command = ["docker", "compose", "--progress", "quiet", *args]
    try:
        subprocess.run(command, cwd=PROJECT_ROOT, check=True)
    except FileNotFoundError as e:
        raise CallNotesError("Docker is not installed, or not on the PATH.") from e
    except subprocess.CalledProcessError as e:
        raise CallNotesError(
            "Docker reported an error (see above). Is Docker Desktop running?"
        ) from e


def start_speech_server() -> None:
    """Start the Whisper container and wait until it is healthy."""
    _compose("up", "-d", "--wait", "--remove-orphans")


def stop_speech_server() -> None:
    """Stop and remove the container. The downloaded model stays on disk."""
    _compose("down")


def show_containers() -> None:
    """Print this project's containers and their state."""
    _compose("ps", "--format", "table {{.Name}}\t{{.Status}}")


def has_speech_model(settings: Settings) -> bool:
    """Whether the Whisper model is already downloaded."""
    response = requests.get(f"{settings.speech_url}/v1/models", timeout=30)
    response.raise_for_status()
    return any(model["id"] == settings.speech_model for model in response.json()["data"])


def download_speech_model(settings: Settings) -> None:
    """Have the server download the Whisper model. Returns when it is finished."""
    url = f"{settings.speech_url}/v1/models/{settings.speech_model}"
    requests.post(url, timeout=3600).raise_for_status()


def check_summary_model(settings: Settings) -> None:
    """Make sure Ollama is running and has the summary model, or say how to fix it."""
    try:
        response = requests.get(f"{settings.ollama_url}/api/tags", timeout=10)
        response.raise_for_status()
    except requests.RequestException as e:
        raise CallNotesError(
            f"Ollama is not answering at {settings.ollama_url}. Try: docker start ollama"
        ) from e
    if all(m["name"] != settings.summary_model for m in response.json()["models"]):
        raise CallNotesError(
            f"Ollama does not have {settings.summary_model}. "
            f"Try: docker exec ollama ollama pull {settings.summary_model}"
        )
