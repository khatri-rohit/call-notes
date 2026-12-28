"""Make the notes of a finished call again from the full recording, on one thread.

The window asks for it when a call ends or when the user presses "Improve again".
"""

import logging
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from callnotes import log, pipeline
from callnotes.config import Settings
from callnotes.models import CallNotesError, PageId, Speaker
from callnotes.store import Store
from callnotes.view import Data

OnEvent = Callable[[Data], None]
Describe = Callable[[PageId], Data]


class Improver:
    """Runs one full pass at a time, and knows which pages are being improved."""

    def __init__(
        self,
        settings: Settings,
        emit: OnEvent,
        describe: Describe,
        logger: logging.Logger | None = None,
    ) -> None:
        """Be ready to improve a page. Events go to emit, from the pass thread."""
        self._settings = settings
        self._emit = emit
        self._describe = describe
        self._store = Store(settings)
        self._log = logger or logging.getLogger("callnotes")
        self._lock = threading.Lock()
        self._running: set[PageId] = set()
        self._passes = ThreadPoolExecutor(1)

    def is_running(self, page: PageId) -> bool:
        """Whether the notes of this page are being made now."""
        with self._lock:
            return page in self._running

    def queue(self, page: PageId, app: str = "") -> None:
        """Start the full pass of a page, unless it is running already."""
        folder = self._store.folder(page)
        if not all(folder.audio(speaker).exists() for speaker in Speaker):
            raise CallNotesError("The recording of this call is gone.")
        with self._lock:
            if page in self._running:
                return
            self._running.add(page)
        try:
            self._passes.submit(self.run, page, app)
        except RuntimeError:  # the improver was closed
            with self._lock:
                self._running.discard(page)
            raise

    def run(self, page: PageId, app: str = "") -> None:
        """Make transcript and notes from the full recording, and tell the window."""

        def show(event: pipeline.Event) -> None:
            """Say how far it is."""
            self._emit({"type": "progress", "id": page, "text": pipeline.stage_text(event)})

        problem = ""
        try:
            folder = self._store.folder(page)
            if pipeline.write_notes(self._settings, folder, show, app) is None:
                problem = "Nobody spoke in this recording."
        except CallNotesError as e:
            problem = f"The notes could not be improved. Your recording is safe. {e}"
        except Exception as e:
            log.problem(self._log, "Improving the notes", e)
            problem = "The notes could not be improved. Your recording is safe."
        finally:
            with self._lock:
                self._running.discard(page)
        self._emit({"type": "improved", "id": page, "problem": problem} | self._describe(page))

    def close(self) -> None:
        """Wait for the pass that is running, and take no more."""
        self._passes.shutdown(wait=True)
