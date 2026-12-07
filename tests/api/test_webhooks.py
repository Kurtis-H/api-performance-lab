"""Webhooks end to end: a real receiver on localhost, the outbox, retries and signatures.

The test server's own dispatcher is idle (it runs hourly in tests), so each
test sends one batch at a time with its own Dispatcher and can watch every
attempt. Time is moved by back-dating next_attempt_at.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest
from sqlalchemy import Engine, text

from app import webhooks
from tests.api.conftest import ADMIN_KEY

ADMIN = {"X-API-Key": ADMIN_KEY}


class Receiver:
    """A partner's endpoint: records what arrives and answers as told."""

    def __init__(self) -> None:
        self.received: list[tuple[dict[str, str], bytes]] = []
        self.answers: list[int] = []  # status to answer, in turn; 200 when empty
        self.delay = 0.0
        receiver = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802 - the http.server API
                body = self.rfile.read(int(self.headers["Content-Length"]))
                receiver.received.append((dict(self.headers.items()), body))
                time.sleep(receiver.delay)
                status = receiver.answers.pop(0) if receiver.answers else 200
                self.send_response(status)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *args: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/hook"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def bodies(self) -> list[dict]:
        return [json.loads(body) for _, body in self.received]


@pytest.fixture
def receiver() -> Iterator[Receiver]:
    r = Receiver()
    yield r
    r.server.shutdown()


@pytest.fixture
def hook(client: httpx.Client, engine: Engine, receiver: Receiver) -> Iterator[dict]:
    # Only this test's webhook is active: the contract fuzzer makes webhooks of
    # its own, and their deliveries would share the dispatcher's batches.
    with engine.begin() as conn:
        conn.execute(text("UPDATE webhooks SET active = false"))
    created = client.post(
        "/admin/webhooks",
        headers=ADMIN,
        json={"url": receiver.url, "events": ["order.placed", "order.cancelled"]},
    )
    assert created.status_code == 201, created.text
    yield created.json()
    client.delete(f"/admin/webhooks/{created.json()['id']}", headers=ADMIN)


def dispatch(engine: Engine, timeout: float = 2.0) -> int:
    return webhooks.Dispatcher(engine, allow_private=True, timeout=timeout).deliver_pending()


def make_due(engine: Engine, hook_id: int) -> None:
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE webhook_deliveries SET next_attempt_at = now() WHERE webhook_id = :w"),
            {"w": hook_id},
        )


def deliveries(client: httpx.Client, hook_id: int) -> list[dict]:
    return client.get(f"/admin/webhooks/{hook_id}/deliveries", headers=ADMIN).json()


def buy(client: httpx.Client, new_event, key: str) -> dict:
    _, seats = new_event(seats=1)
    order = client.post("/orders", headers={"X-API-Key": key}, json={"seat_ids": seats})
    assert order.status_code == 201, order.text
    return order.json()


def test_an_order_reaches_the_partner_signed(
    client: httpx.Client, engine: Engine, new_event, user, receiver, hook
) -> None:
    order = buy(client, new_event, user)
    assert dispatch(engine) >= 1

    (headers, body), *_ = [r for r in receiver.received if order["reference"].encode() in r[1]]
    msg_id = webhooks.verify(hook["secret"], headers, body)
    sent = json.loads(body)
    assert sent["id"] == msg_id
    assert sent["type"] == "order.placed"
    assert sent["data"] == {
        "order_id": order["id"],
        "reference": order["reference"],
        "total_cents": order["total_cents"],
        "seats": 1,
        "products": 0,
    }
    # No personal data: no email, name, address or card.
    assert b"@" not in body


def test_a_cancellation_is_sent_too(
    client: httpx.Client, engine: Engine, new_event, user, receiver, hook
) -> None:
    order = buy(client, new_event, user)
    client.post(f"/orders/{order['id']}/cancel", headers={"X-API-Key": user})
    dispatch(engine)
    types = [b["type"] for b in receiver.bodies() if b["data"]["order_id"] == order["id"]]
    assert sorted(types) == ["order.cancelled", "order.placed"]


def test_a_failing_partner_is_retried_with_the_same_id(
    client: httpx.Client, engine: Engine, new_event, user, receiver, hook
) -> None:
    receiver.answers = [500, 503]
    buy(client, new_event, user)

    dispatch(engine)
    first = deliveries(client, hook["id"])[0]
    assert (first["attempts"], first["last_status"], first["delivered_at"]) == (1, 500, None)
    # Backed off: not due again yet.
    assert dispatch(engine) == 0

    make_due(engine, hook["id"])
    dispatch(engine)
    make_due(engine, hook["id"])
    dispatch(engine)

    done = deliveries(client, hook["id"])[0]
    assert done["attempts"] == 3 and done["delivered_at"] is not None
    ids = {{k.lower(): v for k, v in h.items()}["webhook-id"] for h, _ in receiver.received}
    assert ids == {done["id"]}  # one id across retries, so the partner can dedupe


def test_a_slow_partner_doesnt_slow_an_order(
    client: httpx.Client, engine: Engine, new_event, user, receiver, hook
) -> None:
    receiver.delay = 3
    started = time.monotonic()
    buy(client, new_event, user)
    assert time.monotonic() - started < 1.5  # the order only wrote an outbox row

    dispatch(engine, timeout=0.5)
    attempt = deliveries(client, hook["id"])[0]
    assert attempt["delivered_at"] is None
    assert attempt["last_error"] == "timed out"


def test_a_partner_that_never_answers_is_given_up_on(
    client: httpx.Client, engine: Engine, new_event, user, receiver, hook
) -> None:
    receiver.answers = [500] * (len(webhooks.BACKOFF) + 1)
    buy(client, new_event, user)
    for _ in range(len(webhooks.BACKOFF) + 1):
        make_due(engine, hook["id"])
        dispatch(engine)
    gone = deliveries(client, hook["id"])[0]
    assert gone["gave_up_at"] is not None
    assert gone["attempts"] == len(webhooks.BACKOFF) + 1
    make_due(engine, hook["id"])
    assert dispatch(engine) == 0  # never tried again


def test_a_rolled_back_order_sends_nothing(
    client: httpx.Client, engine: Engine, new_event, users, receiver, hook
) -> None:
    """The outbox row commits with the order or not at all."""
    _, seats = new_event(seats=1)
    winner, loser = users.key(), users.key()
    assert (
        client.post("/orders", headers={"X-API-Key": winner}, json={"seat_ids": seats}).status_code
        == 201
    )
    assert (
        client.post("/orders", headers={"X-API-Key": loser}, json={"seat_ids": seats}).status_code
        == 409
    )
    assert len(deliveries(client, hook["id"])) == 1


def test_a_redirect_is_not_followed(
    client: httpx.Client, engine: Engine, new_event, user, receiver, hook
) -> None:
    """A partner that answers 302 to an internal address gets a failed delivery, not a visit."""
    receiver.answers = [302]
    buy(client, new_event, user)
    dispatch(engine)
    attempt = deliveries(client, hook["id"])[0]
    assert attempt["last_status"] == 302 and attempt["delivered_at"] is None
    assert len(receiver.received) == 1


def test_a_private_address_is_refused_when_sending(
    client: httpx.Client, engine: Engine, new_event, user, receiver, hook
) -> None:
    """With the production setting, the same localhost webhook is never sent to."""
    buy(client, new_event, user)
    webhooks.Dispatcher(engine, allow_private=False).deliver_pending()
    attempt = deliveries(client, hook["id"])[0]
    assert attempt["last_status"] is None
    assert "https" in attempt["last_error"] or "private" in attempt["last_error"]
    assert receiver.received == []


def test_the_secret_is_shown_once(client: httpx.Client, hook) -> None:
    listed = client.get("/admin/webhooks", headers=ADMIN).json()
    mine = next(h for h in listed if h["id"] == hook["id"])
    assert "secret" not in mine
    assert hook["secret"].startswith("whsec_")


@pytest.mark.parametrize(
    "url",
    [
        "ftp://partner.example/hook",
        "https://user:pw@partner.example/x",
        "not a url",
        # A DNS label is at most 63 characters; a longer one can never resolve.
        f"https://{'a' * 64}.example/hook",
        "https://partner..example/hook",
    ],
)
def test_a_bad_url_is_refused(client: httpx.Client, url: str) -> None:
    created = client.post(
        "/admin/webhooks", headers=ADMIN, json={"url": url, "events": ["order.placed"]}
    )
    assert created.status_code == 422


def test_one_partner_that_cant_be_resolved_doesnt_hold_up_the_others(
    client: httpx.Client, engine: Engine, new_event, user, receiver, hook
) -> None:
    """A webhook saved before its URL was checked as strictly (a 480-character host
    label, say) fails on its own; the good partner's delivery in the same batch
    still goes through once and is marked delivered."""
    bad = client.post(
        "/admin/webhooks",
        headers=ADMIN,
        json={"url": "https://partner.example/hook", "events": ["order.placed"]},
    ).json()
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE webhooks SET url = :url WHERE id = :id"),
            {"url": f"http://{'a' * 480}/hook", "id": bad["id"]},
        )
    try:
        order = buy(client, new_event, user)
        dispatch(engine)
        dispatch(engine)

        good = deliveries(client, hook["id"])[0]
        assert good["delivered_at"] is not None
        sent = [r for r in receiver.received if order["reference"].encode() in r[1]]
        assert len(sent) == 1, "the good partner was sent the same delivery again"
        failed = deliveries(client, bad["id"])[0]
        assert failed["delivered_at"] is None and failed["last_error"]
    finally:
        client.delete(f"/admin/webhooks/{bad['id']}", headers=ADMIN)


def test_an_unexpected_failure_for_one_partner_is_kept_to_that_partner(
    client: httpx.Client, engine: Engine, new_event, user, receiver, hook
) -> None:
    """Whatever goes wrong while sending to one partner is recorded on its delivery;
    it doesn't roll back the rest of the batch."""
    other = client.post(
        "/admin/webhooks",
        headers=ADMIN,
        json={"url": "https://partner.example/hook", "events": ["order.placed"]},
    ).json()

    def resolver(host: str, port: int, *, allow_private: bool = False) -> str:
        if host == "partner.example":
            raise RuntimeError("resolver blew up")
        return webhooks.resolve_public(host, port, allow_private=allow_private)

    try:
        buy(client, new_event, user)
        for _ in range(2):
            webhooks.Dispatcher(engine, allow_private=True, resolver=resolver).deliver_pending()
        assert deliveries(client, hook["id"])[0]["delivered_at"] is not None
        assert len(receiver.received) == 1
        assert "resolver blew up" in deliveries(client, other["id"])[0]["last_error"]
    finally:
        client.delete(f"/admin/webhooks/{other['id']}", headers=ADMIN)
