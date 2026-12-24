"""Settings, read once from the .env file that Docker Compose also uses."""

from dataclasses import dataclass
from pathlib import Path

from callnotes.models import CallNotesError

# uv installs this project in editable mode, so this file stays inside the repository.
PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    """Everything the user can configure, already checked and converted."""

    data_dir: Path
    speech_url: str
    speech_model: str
    ollama_url: str
    summary_model: str
    language: str | None

    @property
    def uses_cloud_summary(self) -> bool:
        """Whether transcripts leave this PC. Ollama marks such models with "cloud"."""
        return self.summary_model.endswith("cloud")


def read_env_file(path: Path) -> dict[str, str]:
    """Read KEY=VALUE lines, skipping comments and blank lines."""
    if not path.exists():
        raise CallNotesError(f"{path} is missing. Copy .env.example to .env first.")
    pairs = (
        line.split("=", 1)
        for line in path.read_text(encoding="utf-8").splitlines()
        if "=" in line and not line.lstrip().startswith("#")
    )
    return {key.strip(): value.strip() for key, value in pairs}


def load_settings(root: Path = PROJECT_ROOT) -> Settings:
    """Build Settings from .env. A relative DATA_DIR is resolved from the project folder."""
    env = read_env_file(root / ".env")
    try:
        return Settings(
            data_dir=(root / env["DATA_DIR"]).resolve(),
            speech_url=f"http://127.0.0.1:{env['SPEECH_PORT']}",
            speech_model=env["SPEECH_MODEL"],
            ollama_url=env["OLLAMA_URL"].rstrip("/"),
            summary_model=env["SUMMARY_MODEL"],
            language=env.get("LANGUAGE") or None,
        )
    except KeyError as e:
        raise CallNotesError(f"{e.args[0]} is missing from .env. See .env.example.") from e
