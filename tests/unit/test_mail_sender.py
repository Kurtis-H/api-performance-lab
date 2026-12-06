"""The email sender's background loop (found by mutation testing).

Mutating the loop condition went unnoticed: nothing checked that a full batch
is followed straight away by another, that a short batch waits for the next
tick, or that stop() ends the loop. These drive the loop with a stand-in for
send_pending, so they need no database or mail server.
"""

from __future__ import annotations

import logging
import threading
import time

import pytest

from app.mail import Sender


class _Counting(Sender):
    """A sender whose outbox holds a fixed queue of batch sizes."""

    def __init__(self, batches: list[int | Exception], interval: float, delay: float = 0.0) -> None:
        super().__init__(engine=None, host="unused", port=0, interval=interval, batch=20)  # type: ignore[arg-type]
        self.batches = batches
        self.calls: list[float] = []
        self.done = threading.Event()
        self.delay = delay  # how long each send takes

    def send_pending(self) -> int:
        self.calls.append(time.monotonic())
        time.sleep(self.delay)
        if not self.batches:
            self.done.set()
            return 0
        sent = self.batches.pop(0)
        if isinstance(sent, Exception):
            raise sent
        return sent


def test_full_batches_go_out_back_to_back_without_waiting() -> None:
    """Three full batches and a short one: four sends in one tick, not four ticks."""
    sender = _Counting([20, 20, 20, 3], interval=5.0)
    sender.start()
    try:
        time.sleep(0.3)
        assert len(sender.calls) == 4
    finally:
        sender.stop()


def test_a_short_batch_waits_for_the_next_tick() -> None:
    sender = _Counting([3, 2, 1], interval=0.2)
    sender.start()
    try:
        time.sleep(0.1)
        assert len(sender.calls) == 1  # waiting, not polling
        assert sender.done.wait(2)
    finally:
        sender.stop()
    gaps = [b - a for a, b in zip(sender.calls, sender.calls[1:], strict=False)]
    assert all(gap >= 0.15 for gap in gaps), gaps


def test_stop_ends_the_loop_even_mid_drain() -> None:
    sender = _Counting([20] * 1_000, interval=5.0, delay=0.005)  # 5 s of full batches
    sender.start()
    time.sleep(0.05)
    started = time.monotonic()
    sender.stop()
    assert time.monotonic() - started < 2
    assert sender._thread is not None and not sender._thread.is_alive()
    assert sender.batches  # it stopped before draining everything


def test_a_failure_is_logged_and_retried(caplog: pytest.LogCaptureFixture) -> None:
    sender = _Counting([RuntimeError("smtp down"), 1], interval=0.05)
    with caplog.at_level(logging.WARNING, logger="booking.mail"):
        sender.start()
        try:
            assert sender.done.wait(2)
        finally:
            sender.stop()
    assert "Couldn't send emails; will retry" in caplog.text
    # With the traceback: "will retry" alone doesn't say what to fix.
    assert any(r.exc_info and r.exc_info[0] is RuntimeError for r in caplog.records)
    assert len(sender.calls) >= 3  # failed, then sent, then found nothing


def test_the_sender_never_keeps_the_api_from_exiting() -> None:
    """A daemon thread, named so it can be found in a thread dump."""
    sender = _Counting([], interval=5.0)
    sender.start()
    try:
        assert sender._thread is not None
        assert sender._thread.daemon
        assert sender._thread.name == "mail-sender"
    finally:
        sender.stop()
