from __future__ import annotations

import threading

import pytest
from pytestqt.qtbot import QtBot

from media_tagger.media.jobs import JobFailed, JobQueue

pytestmark = pytest.mark.gui


def test_the_newest_request_runs_first_and_old_ones_are_dropped(qtbot: QtBot) -> None:
    gate = threading.Event()
    done: list[str] = []

    def work(key: str) -> str:
        if key == "first":
            gate.wait(5)
        return key.upper()

    queue = JobQueue(work, lambda key, result: done.append(result), threads=1, background_limit=2)
    for key in ("first", "old", "middle", "new"):
        queue.submit(key)
    gate.set()
    qtbot.waitUntil(lambda: len(done) == 3)
    assert done == ["FIRST", "NEW", "MIDDLE"]
    assert not queue.is_pending("old")
    queue.shutdown()


def test_urgent_requests_jump_the_background_queue(qtbot: QtBot) -> None:
    gate = threading.Event()
    done: list[str] = []

    def work(key: str) -> str:
        if key == "busy":
            gate.wait(5)
        return key

    queue = JobQueue(work, lambda key, result: done.append(result), threads=1)
    queue.submit("busy")
    queue.submit("prefetch")
    queue.submit("current", urgent=True)
    gate.set()
    qtbot.waitUntil(lambda: len(done) == 3)
    assert done == ["busy", "current", "prefetch"]
    queue.shutdown()


def test_a_failing_job_reports_failure_and_the_queue_goes_on(qtbot: QtBot) -> None:
    results: dict[str, object] = {}

    def work(key: str) -> str:
        if key == "bad":
            raise ValueError("boom")
        return key

    queue = JobQueue(work, results.__setitem__, threads=1)
    queue.submit("bad")
    queue.submit("good")
    qtbot.waitUntil(lambda: len(results) == 2)
    assert results["bad"] == JobFailed("boom")
    assert results["good"] == "good"
    queue.shutdown()
