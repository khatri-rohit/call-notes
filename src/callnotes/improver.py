"""Make the notes of a finished call again from the full recording, on one thread.

The window asks for it when a call ends or when the user presses "Improve again".
"""

import logging
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

from callnotes import log, pipeline, report
from callnotes.config import Settings
from callnotes.contract import AnyPage, Event, ImprovedEvent, ProgressEvent
from callnotes.models import CallNotesError, Mode, NoteId, PageId, Speaker
from callnotes.store import Store

OnEvent = Callable[[Event], None]
Describe = Callable[[PageId], AnyPage | None]


class Improver:
    """Runs one full pass at a time, and knows which pages are being improved."""

    def __init__(
        self,
        settings: Settings,
        emit: OnEvent,
        describe: Describe,
        is_in_call: Callable[[], bool] | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        """Be ready to improve a page. Events go to emit, from the pass thread."""
        self._settings = settings
        self._emit = emit
        self._describe = describe
        self._is_in_call = is_in_call or (lambda: False)
        self._log = logger or logging.getLogger("callnotes")
        self._lock = threading.Lock()
        self._running: dict[PageId, Mode] = {}
        self._passes = ThreadPoolExecutor(1)

    def is_running(self, page: PageId) -> bool:
        """Whether the notes of this page are being made now."""
        with self._lock:
            return page in self._running

    def running(self) -> dict[PageId, Mode]:
        """The pages whose notes are being made or wait for that, and the mode of each."""
        with self._lock:
            return dict(self._running)

    def queue(self, page: PageId, app: str = "") -> None:
        """Start the full pass of a page, unless it is running already."""
        self._queue(self._settings, page, app)

    def _queue(self, settings: Settings, page: PageId, app: str = "") -> None:
        """Start a pass that keeps these settings, and so its mode, also when it has to wait
        for its turn."""
        folder = Store(settings).folder(page)
        if not all(folder.audio(speaker).exists() for speaker in Speaker):
            raise CallNotesError("The recording of this call is gone.")
        with self._lock:
            if page in self._running:
                return
            self._running[page] = settings.mode
        try:
            self._passes.submit(self.run, page, app, settings)
        except RuntimeError:  # the improver was closed
            with self._lock:
                self._running.pop(page, None)
            raise

    def run(self, page: PageId, app: str, settings: Settings) -> None:
        """Make transcript and notes from the full recording, and tell the window."""
        store = Store(settings)

        def show(event: pipeline.Event) -> None:
            """Say how far it is."""
            self._emit(ProgressEvent(page, pipeline.stage_text(event)))

        problem = ""
        summary = ""
        changed: list[NoteId] = []
        try:
            folder = store.folder(page)
            before = store.load(page).notes if store.has_page(page) else ()
            written = pipeline.write_notes(
                settings, folder, show, app, should_wait=self._is_in_call
            )
            if written is None:
                problem = "Nobody spoke in this recording."
            else:
                summary = report.pass_summary(before, written.notes)
                known = {note.id: note.content for note in before}
                changed = [
                    note.id for note in written.notes if known.get(note.id) != note.content
                ]
        except CallNotesError as e:
            problem = f"The notes could not be improved. Your recording is safe. {e}"
        except Exception as e:
            log.problem(self._log, "Improving the notes", e)
            problem = "The notes could not be improved. Your recording is safe."
        finally:
            with self._lock:
                self._running.pop(page, None)
        self._emit(ImprovedEvent(page, problem, summary, changed, self._describe(page)))

    def use(self, settings: Settings) -> None:
        """Use these from the next pass. A running pass keeps the ones it started with."""
        self._settings = settings

    def resume(self) -> None:
        """Finish calls whose notes never got the full recording, such as after a restart. The
        window can be in either mode by then."""
        for mode in Mode:
            settings = replace(self._settings, mode=mode)
            for page in Store(settings).needing_pass():
                try:
                    self._queue(settings, page)
                except CallNotesError:
                    continue

    def close(self) -> None:
        """Wait for the pass that is running, and take no more."""
        self._passes.shutdown(wait=True)
