"""A log file for problems and what the app did, never what was said.

The file is DATA_DIR/logs/call-notes.log, kept to a few hundred kilobytes. It is what
to ask for when something went wrong on someone else's PC.
"""

import logging
import logging.handlers
import traceback
from pathlib import Path

from callnotes.models import CallNotesError

BYTES = 200_000
FILES = 3


def start(folder: Path) -> logging.Logger:
    """Write to folder/call-notes.log, and to nothing else. Calling this again is harmless."""
    logger = logging.getLogger("callnotes")
    if logger.handlers:  # the tests start it for every data folder
        logger.handlers[0].close()
        logger.handlers.clear()
    folder.mkdir(parents=True, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(
        folder / "call-notes.log", maxBytes=BYTES, backupCount=FILES, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    return logger


def problem(logger: logging.Logger, where: str, error: BaseException) -> None:
    """Record why something failed, with the type of the error and its text."""
    logger.error("%s: %s: %s", where, type(error).__name__, error)


def unexpected(logger: logging.Logger, where: str, error: BaseException) -> None:
    """Record a fault in the program by its type and place. Its text is left out, because
    nobody knows what it holds, and it could be words from a call."""
    frames = traceback.extract_tb(error.__traceback__)
    place = f"{Path(frames[-1].filename).name}:{frames[-1].lineno}" if frames else "unknown"
    logger.error("%s: %s at %s", where, type(error).__name__, place)


def unreadable(logger: logging.Logger, where: str, error: BaseException) -> str:
    """Return one sentence for the user, and record the details for support."""
    problem(logger, where, error)
    if isinstance(error, CallNotesError):
        return str(error)
    return f"{where} failed. See the log for details."
