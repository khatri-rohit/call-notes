"""Read the settings and check them at startup.

Values come from four places. Later ones win: defaults, .env, what was changed in the window,
and environment variables that start with CALLNOTES_. The window saves in the Windows profile,
and the API key in Credential Manager, so the app also works without a .env.
"""

import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from difflib import get_close_matches
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from callnotes.models import CallNotesError, Mode

# Works because uv installs the project in editable mode, so this file is not copied.
PROJECT_ROOT = Path(__file__).resolve().parents[2]
OVERRIDE_PREFIX = "CALLNOTES_"
CREDENTIAL_TARGET = "call-notes/SUMMARY_API_KEY"
PROFILE_KEYS = (
    "YOUR_NAME",
    "SUMMARY_LANGUAGE",
    "VOCABULARY",
    "SUMMARY_PROVIDER",
    "SUMMARY_URL",
    "SUMMARY_MODEL",
    "LANGUAGE",
    "SPEECH_DEVICE",
    "KEEP_AUDIO",
    "DATA_DIR",
)


@dataclass(frozen=True)
class Settings:
    """Everything the user can configure, checked and converted. See .env.example."""

    data_dir: Path
    keep_audio: bool
    open_notes: bool
    microphone: str
    speaker: str
    app: str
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
    summary_api_key: str = field(repr=False)  # kept out of logs
    summary_language: str
    your_name: str
    mode: Mode = Mode.WORK  # chosen in the window, not in .env

    @property
    def mode_dir(self) -> Path:
        """Where the pages of this mode are. Work has no folder of its own, because it was
        there first."""
        return self.data_dir if self.mode is Mode.WORK else self.data_dir / self.mode

    @property
    def speech_url(self) -> str:
        """The address of our Whisper container, reachable only from this PC."""
        return f"http://127.0.0.1:{self.speech_port}"

    @property
    def uses_notes(self) -> bool:
        """Whether a notes model is chosen. Without one, recording and lines still work."""
        return self.summary_provider != "none"

    @property
    def uses_cloud_summary(self) -> bool:
        """Whether transcripts leave this PC. A local Ollama also sends them away when
        the model name ends in "cloud"."""
        if not self.uses_notes:
            return False
        ollama_cloud = self.summary_provider == "ollama" and self.summary_model.endswith(
            "cloud"
        )
        return ollama_cloud or not _is_this_pc(self.summary_url)

    @property
    def summary_headers(self) -> dict[str, str]:
        """The HTTP headers that carry the API key, if there is one."""
        key = self.summary_api_key
        return {"Authorization": f"Bearer {key}"} if key else {}


def load_settings(
    root: Path = PROJECT_ROOT,
    environment: Mapping[str, str] = os.environ,
    profile: Mapping[str, str] | None = None,
) -> Settings:
    """Combine all sources and check every value. DATA_DIR is relative to the project.
    A profile that is given is used instead of the saved one."""
    defaults = read_env_file(PROJECT_ROOT / ".env.example")
    if profile is None:
        profile = _read_profile(environment)
    env_file = root / ".env"
    chosen = read_env_file(env_file) if env_file.exists() else {}
    overrides = _overrides(environment)
    for name in (chosen.keys() | overrides.keys()) - defaults.keys():
        similar = get_close_matches(name, defaults, n=1)
        hint = f"Did you mean {similar[0]}?" if similar else "See .env.example."
        raise CallNotesError(f"There is no setting called {name}. {hint}")
    values = {**defaults, **chosen, **profile, **overrides}
    uses_machine = environment is os.environ
    api_key = values["SUMMARY_API_KEY"]
    if uses_machine and "SUMMARY_API_KEY" not in overrides:
        api_key = _read_credential() or api_key
    provider = _choice(values, "SUMMARY_PROVIDER", ("ollama", "openai", "none"))
    return Settings(
        data_dir=_data_dir(root, values, environment, env_file.exists(), profile, overrides),
        keep_audio=_yes_no(values, "KEEP_AUDIO"),
        open_notes=_yes_no(values, "OPEN_NOTES"),
        microphone=values["MICROPHONE"],
        speaker=values["SPEAKER"],
        app=values["APP"],
        speech_device=_choice(values, "SPEECH_DEVICE", ("cuda", "cpu")),
        speech_model=_required(values, "SPEECH_MODEL"),
        language=values["LANGUAGE"],
        vocabulary=values["VOCABULARY"],
        speech_port=_number(values, "SPEECH_PORT", 1, 65535),
        speech_memory=_memory(values, "SPEECH_MEMORY"),
        speech_idle_seconds=_number(values, "SPEECH_IDLE_SECONDS", 1, 86400),
        summary_provider=provider,
        summary_url=_notes_url(values, provider, has_secret=bool(api_key)),
        summary_model=_notes_model(values, provider),
        summary_api_key=api_key,
        summary_language=_required(values, "SUMMARY_LANGUAGE"),
        your_name=values["YOUR_NAME"],
    )


def locked_names(environment: Mapping[str, str] = os.environ) -> frozenset[str]:
    """Settings that an environment variable fixes for this run. Changing them in the window
    would have no effect, so it does not offer that."""
    return frozenset(_overrides(environment))


def _overrides(environment: Mapping[str, str]) -> dict[str, str]:
    """Return the settings among the environment variables, without their prefix."""
    return {
        name.removeprefix(OVERRIDE_PREFIX): value.strip()
        for name, value in environment.items()
        if name.startswith(OVERRIDE_PREFIX) and name != "CALLNOTES_WINDOW"
    }


def needs_setup(root: Path = PROJECT_ROOT, environment: Mapping[str, str] = os.environ) -> bool:
    """Whether the first-start steps should run. Anyone with .env never sees them."""
    if (root / ".env").exists():
        return False
    path = _profile_path(environment)
    return path is None or not path.exists()


def save_profile(
    changes: Mapping[str, str],
    *,
    api_key: str | None = None,
    root: Path = PROJECT_ROOT,
    environment: Mapping[str, str] = os.environ,
) -> None:
    """Write what the window changed, which then wins over .env. Values with which the app
    could not start again are refused."""
    for name in changes:
        if name not in PROFILE_KEYS:
            raise CallNotesError(f"There is no setting called {name}.")
    path = _profile_path(environment)
    if path is None:
        raise CallNotesError("Windows did not say where to save settings.")
    load_settings(root, environment, _read_profile(environment) | dict(changes))
    path.parent.mkdir(parents=True, exist_ok=True)
    current = _read_profile_file(path)
    current.update(changes)
    current["setup_done"] = "yes"
    current.pop("SUMMARY_API_KEY", None)
    path.write_text(json.dumps(current, indent=2) + "\n", encoding="utf-8")
    if api_key is not None:
        if api_key:
            _write_credential(api_key)
        else:
            _delete_credential()


def read_env_file(path: Path) -> dict[str, str]:
    """Read KEY=VALUE lines, skipping comments and blank lines."""
    pairs = (
        line.split("=", 1)
        for line in path.read_text(encoding="utf-8-sig").splitlines()
        if "=" in line and not line.lstrip().startswith("#")
    )
    return {key.strip(): value.strip().strip("\"'") for key, value in pairs}


def _data_dir(
    root: Path,
    values: Mapping[str, str],
    environment: Mapping[str, str],
    has_env: bool,
    profile: Mapping[str, str],
    overrides: Mapping[str, str],
) -> Path:
    """Resolve DATA_DIR. A new user without .env keeps files in the Windows profile."""
    chosen = _required(values, "DATA_DIR")
    path = Path(chosen).expanduser()
    if path.is_absolute() or has_env or "DATA_DIR" in profile or "DATA_DIR" in overrides:
        return (path if path.is_absolute() else root / path).resolve()
    local = _windows_dir(environment, "LOCALAPPDATA")
    if local is not None:
        return (local / "call-notes").resolve()
    return (root / path).resolve()


def _windows_dir(environment: Mapping[str, str], name: str) -> Path | None:
    """The Windows folder of this name, only when this is a real run or a test set it."""
    if name in environment:
        return Path(environment[name])
    if environment is os.environ:
        value = os.environ.get(name)
        return Path(value) if value else None
    return None


def _profile_path(environment: Mapping[str, str]) -> Path | None:
    """Where the window stores settings, or None when this run should ignore the profile."""
    roam = _windows_dir(environment, "APPDATA")
    return None if roam is None else roam / "call-notes" / "settings.json"


def _read_profile(environment: Mapping[str, str]) -> dict[str, str]:
    """Read saved settings, ignoring the API key and flags that are not settings."""
    path = _profile_path(environment)
    if path is None or not path.exists():
        return {}
    defaults = read_env_file(PROJECT_ROOT / ".env.example")
    data = _read_profile_file(path)
    return {
        name: value
        for name, value in data.items()
        if name in defaults and name != "SUMMARY_API_KEY" and isinstance(value, str)
    }


def _read_profile_file(path: Path) -> dict[str, Any]:
    """Read the profile JSON, or an empty object if it is missing or empty."""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise CallNotesError(f"Cannot read {path}: {e!r}") from e
    if not isinstance(data, dict):
        raise CallNotesError(f"Cannot read {path}: settings must be an object.")
    return data


def _required(values: Mapping[str, str], name: str) -> str:
    """Return a value that must not be blank."""
    if not values[name]:
        raise CallNotesError(f"The setting {name} must not be blank.")
    return values[name]


def _notes_model(values: Mapping[str, str], provider: str) -> str:
    """The notes model. Blank is allowed only when notes are turned off."""
    if provider == "none":
        return values["SUMMARY_MODEL"]
    return _required(values, "SUMMARY_MODEL")


def _notes_url(values: Mapping[str, str], provider: str, *, has_secret: bool) -> str:
    """The notes provider address. Unused when notes are turned off."""
    if provider == "none":
        return values["SUMMARY_URL"].rstrip("/") or "http://127.0.0.1:11434"
    return _url(values, "SUMMARY_URL", has_secret=has_secret)


def _is_this_pc(url: str) -> bool:
    """Whether an address points to this PC."""
    return urlsplit(url).hostname in ("localhost", "127.0.0.1", "::1")


def _url(values: Mapping[str, str], name: str, *, has_secret: bool) -> str:
    """Check a web address. With an API key, other machines must use https."""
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
    """Convert yes or no to a boolean."""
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


def _read_credential() -> str:
    """Read the API key from Windows Credential Manager. Blank if none is stored."""
    import ctypes
    from ctypes import wintypes

    cred = ctypes.c_void_p()
    if not ctypes.windll.advapi32.CredReadW(CREDENTIAL_TARGET, 1, 0, ctypes.byref(cred)):
        return ""

    class Credential(ctypes.Structure):
        """The Windows CREDENTIAL structure, enough to read the secret."""

        _fields_ = [
            ("Flags", wintypes.DWORD),
            ("Type", wintypes.DWORD),
            ("TargetName", wintypes.LPWSTR),
            ("Comment", wintypes.LPWSTR),
            ("LastWritten", wintypes.FILETIME),
            ("CredentialBlobSize", wintypes.DWORD),
            ("CredentialBlob", ctypes.POINTER(ctypes.c_char)),
            ("Persist", wintypes.DWORD),
            ("AttributeCount", wintypes.DWORD),
            ("Attributes", ctypes.c_void_p),
            ("TargetAlias", wintypes.LPWSTR),
            ("UserName", wintypes.LPWSTR),
        ]

    try:
        parsed = ctypes.cast(cred, ctypes.POINTER(Credential)).contents
        blob = ctypes.string_at(parsed.CredentialBlob, parsed.CredentialBlobSize)
        return blob.decode("utf-16-le").rstrip("\x00")
    finally:
        ctypes.windll.advapi32.CredFree(cred)


def _write_credential(secret: str) -> None:
    """Store the API key in Windows Credential Manager."""
    import ctypes
    from ctypes import wintypes

    blob = secret.encode("utf-16-le")

    class Credential(ctypes.Structure):
        """The Windows CREDENTIAL structure, enough to write the secret."""

        _fields_ = [
            ("Flags", wintypes.DWORD),
            ("Type", wintypes.DWORD),
            ("TargetName", wintypes.LPWSTR),
            ("Comment", wintypes.LPWSTR),
            ("LastWritten", wintypes.FILETIME),
            ("CredentialBlobSize", wintypes.DWORD),
            ("CredentialBlob", ctypes.c_char_p),
            ("Persist", wintypes.DWORD),
            ("AttributeCount", wintypes.DWORD),
            ("Attributes", ctypes.c_void_p),
            ("TargetAlias", wintypes.LPWSTR),
            ("UserName", wintypes.LPWSTR),
        ]

    cred = Credential()
    cred.Type = 1
    cred.TargetName = CREDENTIAL_TARGET
    cred.CredentialBlobSize = len(blob)
    cred.CredentialBlob = blob
    cred.Persist = 2
    cred.UserName = "call-notes"
    if not ctypes.windll.advapi32.CredWriteW(ctypes.byref(cred), 0):
        raise CallNotesError("Windows could not save the API key.")


def _delete_credential() -> None:
    """Remove the stored API key, if there is one."""
    import ctypes

    ctypes.windll.advapi32.CredDeleteW(CREDENTIAL_TARGET, 1, 0)
