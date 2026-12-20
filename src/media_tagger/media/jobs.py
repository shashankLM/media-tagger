"""Background jobs, newest request first.

Requests outpace decoding whenever someone scrolls a long list or holds an arrow key. A
plain thread pool serves them oldest first, so what is on screen waits behind what was on
screen a second ago. Here the newest request runs first, and the oldest are dropped past a
limit; a dropped request is simply made again if its result is still wanted.

Urgent requests (the image about to be shown) always run before background ones (prefetch,
thumbnails).
"""

from __future__ import annotations

import functools
import logging
from collections import OrderedDict
from collections.abc import Callable, Hashable
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QObject, QThreadPool, Signal

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class JobFailed:
    message: str


class JobQueue(QObject):
    """Runs ``work(key)`` on a private thread pool; ``on_result(key, result)`` on this thread.

    ``work`` runs on pool threads, so it must not touch widgets or shared state. A job that
    raises yields a ``JobFailed`` rather than wedging its key.
    """

    _finished = Signal(object, object)

    def __init__(
        self,
        work: Callable[[Any], Any],
        on_result: Callable[[Any, Any], None],
        *,
        threads: int,
        urgent_limit: int = 1,
        background_limit: int = 64,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._work = work
        self._on_result = on_result
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(threads)
        self._queues: tuple[OrderedDict[Hashable, None], ...] = (OrderedDict(), OrderedDict())
        self._limits = (urgent_limit, background_limit)
        self._running: set[Hashable] = set()
        self._finished.connect(self._done)

    def submit(self, key: Hashable, *, urgent: bool = False) -> None:
        if key in self._running:
            return
        for queue in self._queues:
            queue.pop(key, None)
        index = 0 if urgent else 1
        queue = self._queues[index]
        queue[key] = None
        while len(queue) > self._limits[index]:
            queue.popitem(last=False)
        self._pump()

    def is_pending(self, key: Hashable) -> bool:
        return key in self._running or any(key in queue for queue in self._queues)

    def cancel_queued(self) -> None:
        for queue in self._queues:
            queue.clear()

    def shutdown(self) -> None:
        """Drop what has not started and wait for what has; call before the app exits."""
        self.cancel_queued()
        self._pool.waitForDone()

    def _pump(self) -> None:
        while len(self._running) < self._pool.maxThreadCount():
            queue = next((queue for queue in self._queues if queue), None)
            if queue is None:
                return
            key, _ = queue.popitem(last=True)
            self._running.add(key)
            self._pool.start(functools.partial(self._run, key))

    def _run(self, key: Hashable) -> None:
        try:
            result = self._work(key)
        except Exception as error:
            log.exception("background job failed for %r", key)
            result = JobFailed(str(error) or type(error).__name__)
        self._finished.emit(key, result)

    def _done(self, key: Hashable, result: Any) -> None:
        self._running.discard(key)
        self._on_result(key, result)
        self._pump()
