"""Email receipts: sent from the outbox, once, and never in the order's way.

A real SMTP server (aiosmtpd) runs in the test process and records what it
receives. The tests drive the sender directly (send_pending) so they don't
wait on its timer, except where the timer is the point.
"""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import Iterator
from email import message_from_bytes
from email.message import Message
from typing import Any

import httpx
import pytest
from aiosmtpd.controller import Controller
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.config import Settings
from app.mail import Sender
from app.main import create_app
from app.seed import user_key
from tests.api.conftest import CANCEL_ADMIN_KEY

ADMIN = {"X-API-Key": CANCEL_ADMIN_KEY}


class Inbox:
    """aiosmtpd handler: keeps every message it's handed."""

    def __init__(self) -> None:
        self.messages: list[Message] = []
        self._lock = threading.Lock()

    async def handle_DATA(self, server: Any, session: Any, envelope: Any) -> str:  # noqa: N802
        with self._lock:
            self.messages.append(message_from_bytes(envelope.content))
        return "250 OK"

    def to(self, address: str) -> list[Message]:
        with self._lock:
            return [m for m in self.messages if m["To"] == address]


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def smtp_server(port: int) -> tuple[Controller, Inbox]:
    inbox = Inbox()
    controller = Controller(inbox, hostname="127.0.0.1", port=port)
    controller.start()
    return controller, inbox


@pytest.fixture
def smtp() -> Iterator[tuple[int, Inbox]]:
    port = _free_port()
    controller, inbox = smtp_server(port)
    yield port, inbox
    controller.stop()


@pytest.fixture
def outbox(engine: Engine) -> Engine:
    """Starts each test with an empty outbox.

    The other tests' orders were placed with email off, so they're all still
    owed a receipt, and their sign-ups a confirmation. Marking them sent keeps
    each test to its own emails.
    """
    with engine.begin() as conn:
        conn.execute(text("UPDATE signups SET sent_at = now(), token = NULL WHERE sent_at IS NULL"))
        conn.execute(
            text(
                "UPDATE orders SET receipt_sent_at = coalesce(receipt_sent_at, now()), "
                "cancellation_sent_at = CASE WHEN cancelled_at IS NULL THEN NULL "
                "ELSE coalesce(cancellation_sent_at, now()) END"
            )
        )
    return engine


def drain(sender: Sender) -> None:
    while sender.send_pending():
        pass


def email_of(key: str) -> str:
    return f"user{key.removeprefix('key-user-')}@example.test"


def event(client: httpx.Client, seats: int = 3) -> list[int]:
    created = client.post(
        "/admin/events",
        headers=ADMIN,
        json={
            "name": "Receipt test",
            "venue": "Mail hall",
            "starts_at": "2027-06-01T19:00:00+00:00",
            "seats": seats,
            "price_cents": 2500,
        },
    )
    assert created.status_code == 201, created.text
    page = client.get(f"/events/{created.json()['id']}/seats", params={"limit": 100}).json()
    return [s["id"] for s in page["items"]]


def body(message: Message) -> str:
    payload = message.get_payload(decode=True)
    assert isinstance(payload, bytes)
    return payload.decode()


def test_a_paid_order_gets_one_receipt_with_what_was_bought(
    client: httpx.Client, user: str, outbox: Engine, smtp: tuple[int, Inbox]
) -> None:
    port, inbox = smtp
    seats = event(client)
    order = client.post("/orders", headers={"X-API-Key": user}, json={"seat_ids": seats[:2]})
    assert order.status_code == 201, order.text
    placed = order.json()

    sender = Sender(outbox, "127.0.0.1", port)
    drain(sender)
    drain(sender)  # a second pass finds nothing left to send

    received = inbox.to(email_of(user))
    assert len(received) == 1
    receipt = received[0]
    assert receipt["Subject"] == f"Your booking {placed['reference']}"
    text_ = body(receipt)
    assert placed["reference"] in text_
    assert text_.count("Seat ") == 2
    assert "$50.00" in text_  # two seats at $25
    # The deadline is the API's rule, 24 hours before the event (19:00 UTC on
    # 1 June), in the venue's time: the default, Utah, in daylight time.
    assert "until Mon 31 May 2027, 1:00 PM MDT" in text_


def test_a_cancelled_order_gets_a_cancellation_email(
    client: httpx.Client, user: str, outbox: Engine, smtp: tuple[int, Inbox]
) -> None:
    port, inbox = smtp
    seats = event(client)
    headers = {"X-API-Key": user}
    order = client.post("/orders", headers=headers, json={"seat_ids": [seats[0]]}).json()
    sender = Sender(outbox, "127.0.0.1", port)
    drain(sender)

    cancelled = client.post(f"/orders/{order['id']}/cancel", headers=headers)
    assert cancelled.status_code == 200, cancelled.text
    drain(sender)

    subjects = [m["Subject"] for m in inbox.to(email_of(user))]
    assert subjects == [
        f"Your booking {order['reference']}",
        f"Booking {order['reference']} cancelled",
    ]
    assert "$25.00 is on its way back" in body(inbox.to(email_of(user))[1])


def test_an_order_that_failed_sends_nothing(
    client: httpx.Client, users: Any, outbox: Engine, smtp: tuple[int, Inbox]
) -> None:
    port, inbox = smtp
    winner, loser = users.key(), users.key()
    seats = event(client)
    assert (
        client.post("/orders", headers={"X-API-Key": winner}, json={"seat_ids": [seats[0]]})
    ).status_code == 201
    taken = client.post("/orders", headers={"X-API-Key": loser}, json={"seat_ids": [seats[0]]})
    assert taken.status_code == 409

    drain(Sender(outbox, "127.0.0.1", port))

    assert len(inbox.to(email_of(winner))) == 1
    assert inbox.to(email_of(loser)) == []


def test_a_buyer_with_no_address_leaves_the_outbox_without_an_email(
    client: httpx.Client, outbox: Engine, smtp: tuple[int, Inbox]
) -> None:
    port, inbox = smtp
    key = user_key(256)
    with outbox.begin() as conn:
        conn.execute(text("UPDATE users SET email = NULL WHERE name = 'User 256'"))
    try:
        seats = event(client)
        order = client.post("/orders", headers={"X-API-Key": key}, json={"seat_ids": [seats[0]]})
        assert order.status_code == 201, order.text
        sender = Sender(outbox, "127.0.0.1", port)
        drain(sender)
        assert inbox.messages == []
        with outbox.connect() as conn:
            sent = conn.execute(
                text("SELECT receipt_sent_at FROM orders WHERE id = :id"),
                {"id": order.json()["id"]},
            ).scalar_one()
        assert sent is not None  # not retried forever
    finally:
        with outbox.begin() as conn:
            conn.execute(
                text("UPDATE users SET email = 'user256@example.test' WHERE name = 'User 256'")
            )


def test_two_senders_at_once_send_each_receipt_once(
    client: httpx.Client, users: Any, outbox: Engine, smtp: tuple[int, Inbox]
) -> None:
    # Two API processes each run a sender. Row locks (SKIP LOCKED) keep them
    # from both sending the same order.
    port, inbox = smtp
    buyers = [users.key() for _ in range(6)]
    seats = event(client, seats=30)
    for n, buyer in enumerate(buyers):
        for seat in seats[n * 5 : n * 5 + 5]:
            placed = client.post("/orders", headers={"X-API-Key": buyer}, json={"seat_ids": [seat]})
            assert placed.status_code == 201, placed.text

    senders = [Sender(outbox, "127.0.0.1", port, batch=3) for _ in range(2)]
    start = threading.Barrier(2)

    def run(sender: Sender) -> None:
        start.wait()
        drain(sender)

    threads = [threading.Thread(target=run, args=(s,)) for s in senders]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)

    for buyer in buyers:
        subjects = [m["Subject"] for m in inbox.to(email_of(buyer))]
        assert len(subjects) == 5, subjects
        assert len(set(subjects)) == 5  # five orders, one receipt each


@pytest.mark.catches_receipt_in_request
def test_orders_still_go_through_while_the_mail_server_is_down(
    settings: Settings, client: httpx.Client, outbox: Engine
) -> None:
    # The mail server is down when the order is placed. The order must still
    # succeed, and the receipt must arrive (once) when the server comes back.
    port = _free_port()  # nothing is listening here yet
    app = create_app(
        settings.with_overrides(smtp_host="127.0.0.1", smtp_port=port, mail_interval_seconds=0.2)
    )
    key = user_key(257)
    seats = event(client)
    with TestClient(app, raise_server_exceptions=False) as api:
        started = time.monotonic()
        order = api.post("/orders", headers={"X-API-Key": key}, json={"seat_ids": [seats[0]]})
        assert order.status_code == 201, order.text
        assert time.monotonic() - started < 2  # and not held up waiting on mail

        time.sleep(0.6)  # the sender tries, fails, and keeps the receipt owed
        controller, inbox = smtp_server(port)
        try:
            deadline = time.monotonic() + 10
            while not inbox.to(email_of(key)) and time.monotonic() < deadline:
                time.sleep(0.1)
            time.sleep(0.6)  # a few more rounds: nothing is sent twice
            received = inbox.to(email_of(key))
            assert len(received) == 1
            assert received[0]["Subject"] == f"Your booking {order.json()['reference']}"
        finally:
            controller.stop()
