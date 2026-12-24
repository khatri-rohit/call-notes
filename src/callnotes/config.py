"""Settings, checked once at startup so that mistakes show before a call, not after.

Values come from three places. Later ones win: .env.example (the defaults), .env, and
environment variables that start with CALLNOTES_.
"""

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from difflib import get_close_matches
from pathlib import Path
from urllib.parse import urlsplit

from callnotes.models import CallNotesError

# uv installs this project in editable mode, so this file stays inside the repository.
PROJECT_ROOT = Path(__file__).resolve().parents[2]
OVERRIDE_PREFIX = "CALLNOTES_"


@dataclass(frozen=True)
class Settings:
    """Everything the user can configure, checked and converted. See .env.example."""

    data_dir: Path
    keep_audio: bool
    open_notes: bool
    microphone: str
    speaker: str
    speech_device: str
    speech_model: str
    language: str
    vocabulary: str
    speech_port: int
    speech_memory: str
    speech_idle_seconds: int
    summary_provider: str
    summary_url: str
    summary_model: str
    summary_api_key: str = field(repr=False)  # keeps the key out of error output
    summary_language: str
    your_name: str

    @property
    def speech_url(self) -> str:
        """The address of our Whisper container, reachable only from this PC."""
        return f"http://127.0.0.1:{self.speech_port}"

    @property
    def uses_cloud_summary(self) -> bool:
        """Whether transcripts leave this PC: to another address, or through a local
        Ollama that passes on models whose name ends in "cloud"."""
        ollama_cloud = self.summary_provider == "ollama" and self.summary_model.endswith(
            "cloud"
        )
        return ollama_cloud or not _is_this_pc(self.summary_url)

    @property
    def summary_headers(self) -> dict[str, str]:
        """The HTTP headers that identify the user to the provider, if there is a key."""
        key = self.summary_api_key
        return {"Authorization": f"Bearer {key}"} if key else {}


def load_settings(
    root: Path = PROJECT_ROOT, environment: Mapping[str, str] = os.environ
) -> Settings:
    """Combine all sources and check every value. DATA_DIR is relative to the project."""
    values = _combine(root, environment)
    api_key = values["SUMMARY_API_KEY"]
    return Settings(
        data_dir=(root / Path(_required(values, "DATA_DIR")).expanduser()).resolve(),
        keep_audio=_yes_no(values, "KEEP_AUDIO"),
        open_notes=_yes_no(values, "OPEN_NOTES"),
        microphone=values["MICROPHONE"],
        speaker=values["SPEAKER"],
        speech_device=_choice(values, "SPEECH_DEVICE", ("cuda", "cpu")),
        speech_model=_required(values, "SPEECH_MODEL"),
        language=values["LANGUAGE"],
        vocabulary=values["VOCABULARY"],
        speech_port=_number(values, "SPEECH_PORT", 1, 65535),
        speech_memory=_memory(values, "SPEECH_MEMORY"),
        speech_idle_seconds=_number(values, "SPEECH_IDLE_SECONDS", 1, 86400),
        summary_provider=_choice(values, "SUMMARY_PROVIDER", ("ollama", "openai")),
        summary_url=_url(values, "SUMMARY_URL", has_secret=bool(api_key)),
        summary_model=_required(values, "SUMMARY_MODEL"),
        summary_api_key=api_key,
        summary_language=_required(values, "SUMMARY_LANGUAGE"),
        your_name=values["YOUR_NAME"],
    )


def read_env_file(path: Path) -> dict[str, str]:
    """Read KEY=VALUE lines, skipping comments and blank lines."""
    pairs = (
        line.split("=", 1)
        for line in path.read_text(encoding="utf-8-sig").splitlines()
        if "=" in line and not line.lstrip().startswith("#")
    )
    return {key.strip(): value.strip().strip("\"'") for key, value in pairs}


def _combine(root: Path, environment: Mapping[str, str]) -> dict[str, str]:
    """Merge the three sources, refusing any name that .env.example does not know."""
    defaults = read_env_file(PROJECT_ROOT / ".env.example")
    env_file = root / ".env"
    chosen = read_env_file(env_file) if env_file.exists() else {}
    for name, value in environment.items():
        if name.startswith(OVERRIDE_PREFIX):
            chosen[name.removeprefix(OVERRIDE_PREFIX)] = value.strip()
    for name in chosen.keys() - defaults.keys():
        similar = get_close_matches(name, defaults, n=1)
        hint = f"Did you mean {similar[0]}?" if similar else "See .env.example."
        raise CallNotesError(f"There is no setting called {name}. {hint}")
    return defaults | chosen


def _required(values: Mapping[str, str], name: str) -> str:
    """Return a value that must not be blank."""
    if not values[name]:
        raise CallNotesError(f"The setting {name} must not be blank.")
    return values[name]


def _is_this_pc(url: str) -> bool:
    """Whether an address points to this PC."""
    return urlsplit(url).hostname in ("localhost", "127.0.0.1", "::1")


def _url(values: Mapping[str, str], name: str, *, has_secret: bool) -> str:
    """Check a web address. An API key is never sent unencrypted to another machine."""
    url = _required(values, name).rstrip("/")
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise CallNotesError(f"The setting {name} must start with http:// or https://.")
    if has_secret and parts.scheme == "http" and not _is_this_pc(url):
        raise CallNotesError(f"The setting {name} must use https:// when there is an API key.")
    return url


def _choice(values: Mapping[str, str], name: str, options: tuple[str, ...]) -> str:
    """Return a value that must be one of a few words, in any letter case."""
    value = values[name].lower()
    if value not in options:
        raise CallNotesError(
            f"The setting {name} must be {' or '.join(options)}, not '{values[name]}'."
        )
    return value


def _yes_no(values: Mapping[str, str], name: str) -> bool:
    """Convert yes or no. Anything else is refused, as guessing could delete audio."""
    return _choice(values, name, ("yes", "no")) == "yes"


def _number(values: Mapping[str, str], name: str, low: int, high: int) -> int:
    """Convert a whole number and check its range."""
    value = values[name]
    if not re.fullmatch(r"[0-9]{1,9}", value) or not low <= int(value) <= high:
        raise CallNotesError(
            f"The setting {name} must be a number from {low} to {high}, not '{value}'."
        )
    return int(value)


def _memory(values: Mapping[str, str], name: str) -> str:
    """Check a memory size in the form Docker accepts."""
    value = values[name].lower()
    if not re.fullmatch(r"[1-9][0-9]*[mg]", value):
        raise CallNotesError(f"The setting {name} must look like 5g or 800m, not '{value}'.")
    return value
