"""Provider side of the consumer contracts: replay every consumer's pact here.

booking-web and booking-mobile each record what they need from this API as a
Pact file (`pacts/*.json` in their repos). CI checks those repos out into
`consumers/`, and this test replays every interaction against the real API.
If a change here would break one of the apps, this test fails on the API's
own pull request, before anything is deployed.

Provider states ("an event with available seats exists") are set up by a small
HTTP endpoint that creates the data through the public and admin API and
returns the real ids, which Pact puts into the request (`fromProviderState`).
So no state depends on fixed ids, and nothing resets the shared database.

Set PACT_DIR to point somewhere else, and REQUIRE_PACTS=1 to fail rather than
skip when no pact files are found (CI does).
"""

from __future__ import annotations

import itertools
import json
import os
import threading
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest
from sqlalchemy import Engine, text

from app import auth
from app.config import Settings

pact = pytest.importorskip("pact", reason="pact-python is a dev dependency")

ADMIN = {"X-API-Key": "key-admin"}
SUPPORT = {"X-API-Key": "key-support"}
# The consumers' contracts use these keys; 97 is a rival buyer for the sold-seat state.
BUYER, RIVAL = "key-user-98", "key-user-97"

PACT_DIR = Path(os.environ.get("PACT_DIR", Path(__file__).parents[2] / "consumers"))
PACT_FILES = sorted(PACT_DIR.glob("**/pacts/*.json"))


def _new_event(client: httpx.Client, seats: int) -> tuple[int, list[int]]:
    created = client.post(
        "/admin/events",
        headers=ADMIN,
        json={
            "name": "Contract test",
            "venue": "Pact hall",
            "starts_at": datetime(2027, 6, 1, 19, tzinfo=UTC).isoformat(),
            "seats": seats,
            "price_cents": 3500,
        },
    )
    created.raise_for_status()
    event_id = created.json()["id"]
    page = client.get(f"/events/{event_id}/seats", params={"limit": 100})
    page.raise_for_status()
    return event_id, [s["id"] for s in page.json()["items"]]


def _buy(client: httpx.Client, key: str, seat_id: int) -> int:
    placed = client.post("/orders", headers={"X-API-Key": key}, json={"seat_ids": [seat_id]})
    placed.raise_for_status()
    return int(placed.json()["id"])


State = dict[str, int | str]

# The apps' contracts sign in with this password. Each state makes a new
# account, so a wrong-password interaction never locks one used elsewhere.
CONTRACT_PASSWORD = "correct horse battery staple"
_accounts = itertools.count(1)


def _new_email() -> str:
    return f"pact.{next(_accounts)}.{time.monotonic_ns()}@example.test"


def _pending_signup(engine: Engine, email: str) -> str:
    """A sign-up as /auth/signup leaves it, with its email sent: returns the
    token the email carried. Written straight to the table because the token
    is otherwise only in the email."""
    s = Settings.from_env()
    password_hash = auth.Passwords.make(s.password_hash_memory_kib, s.password_hash_time_cost).hash(
        CONTRACT_PASSWORD
    )
    token, digest = auth.new_token()
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO signups (email, name, password_hash, token_hash, expires_at, sent_at) "
                "VALUES (:email, 'Pact Buyer', :pw, :digest, now() + interval '1 hour', now())"
            ),
            {"email": email, "pw": password_hash, "digest": digest},
        )
    return token


def _new_account(client: httpx.Client, engine: Engine) -> dict[str, str]:
    """An account made the way a buyer makes one: sign-up, then the emailed link."""
    email = _new_email()
    confirmed = client.post("/auth/signup/confirm", json={"token": _pending_signup(engine, email)})
    confirmed.raise_for_status()
    return {"email": email, "token": confirmed.json()["token"]}


def states(client: httpx.Client, engine: Engine) -> dict[str, Callable[[], State]]:
    """Each consumer state: create its data, return the ids the pact asks for."""

    def available() -> State:
        event_id, seat_ids = _new_event(client, 4)
        return {"eventId": event_id, "seatId": seat_ids[0]}

    def sold() -> State:
        event_id, seat_ids = _new_event(client, 2)
        _buy(client, RIVAL, seat_ids[0])
        return {"eventId": event_id, "seatId": seat_ids[0]}

    def holds_seats() -> State:
        # The buyer holds the first seat; a rival holds the second.
        event_id, seat_ids = _new_event(client, 4)
        for key, seat_id in [(BUYER, seat_ids[0]), (RIVAL, seat_ids[1])]:
            client.put(
                f"/events/{event_id}/hold", headers={"X-API-Key": key}, json={"seat_ids": [seat_id]}
            ).raise_for_status()
        return {"eventId": event_id, "seatId": seat_ids[0], "rivalSeatId": seat_ids[1]}

    def shop_open() -> State:
        # An event with seats and an add-on, and a merch item.
        event_id, seat_ids = _new_event(client, 4)
        add_on = client.post(
            "/admin/products",
            headers=ADMIN,
            json={
                "event_id": event_id,
                "name": "Parking",
                "category": "parking",
                "price_cents": 1500,
                "stock": 10,
            },
        )
        add_on.raise_for_status()
        merch = client.post(
            "/admin/products",
            headers=ADMIN,
            json={"name": "Poster", "category": "merch", "price_cents": 1200, "stock": 10},
        )
        merch.raise_for_status()
        return {
            "eventId": event_id,
            "seatId": seat_ids[0],
            "productId": add_on.json()["id"],
            "merchId": merch.json()["id"],
        }

    def has_order() -> State:
        _, seat_ids = _new_event(client, 2)
        return {"orderId": _buy(client, BUYER, seat_ids[0])}

    def support_case() -> State:
        # A buyer with an order (a seat and a poster) and a seat on hold, as
        # support would find them from the reference the buyer quotes.
        event_id, seat_ids = _new_event(client, 3)
        poster = client.post(
            "/admin/products",
            headers=ADMIN,
            json={"name": "Poster", "category": "merch", "price_cents": 1200},
        )
        poster.raise_for_status()
        placed = client.post(
            "/orders",
            headers={"X-API-Key": BUYER},
            json={
                "seat_ids": [seat_ids[0]],
                "products": [{"product_id": poster.json()["id"], "quantity": 1}],
            },
        )
        placed.raise_for_status()
        client.put(
            f"/events/{event_id}/hold",
            headers={"X-API-Key": BUYER},
            json={"seat_ids": [seat_ids[1]]},
        ).raise_for_status()
        reference = placed.json()["reference"]
        found = client.get(f"/support/orders/{reference}", headers=SUPPORT)
        found.raise_for_status()
        return {"reference": reference, "buyerId": found.json()["buyer"]["id"]}

    def signed_out() -> State:
        account = _new_account(client, engine)
        client.post(
            "/auth/logout", headers={"Authorization": f"Bearer {account['token']}"}
        ).raise_for_status()
        return account

    def card_checkout_on() -> State:
        # On for everyone while the interaction runs; put back off after it
        # (TEARDOWNS), as the API starts.
        _set_card_checkout(client, True)
        return {}

    return {
        "card checkout is on": card_checkout_on,
        "events exist": lambda: {},  # the seed data has them
        "an event with available seats exists": available,
        "a seat has already been sold": sold,
        "the buyer has an order": has_order,
        "the buyer holds a seat": holds_seats,
        # The seed data has the demo promo codes, such as WELCOME10.
        "the shop has products": shop_open,
        "a buyer has an order and a hold": support_case,
        # Sign-in: a fresh account (its email), or one already signed in (its
        # session token, for "Authorization: Bearer ...").
        "a buyer has an account": lambda: {"email": _new_account(client, engine)["email"]},
        "a buyer is signed in": lambda: _new_account(client, engine),
        "a buyer has signed out": signed_out,
        "no account uses an email": lambda: {"email": _new_email()},
        # Sign-up: the token from a confirmation email that's waiting to be used.
        "a sign-up is waiting on its email": lambda: {
            "token": _pending_signup(engine, _new_email())
        },
    }


def _set_card_checkout(client: httpx.Client, on: bool) -> None:
    client.put(
        "/admin/flags/card_checkout",
        headers=ADMIN,
        json={"enabled": on, "rollout_percent": 100},
    ).raise_for_status()


@pytest.fixture(scope="module")
def state_url(client: httpx.Client, engine: Engine) -> Iterator[str]:
    handlers = states(client, engine)
    # What to undo after an interaction, for states that change more than data.
    teardowns: dict[str, Callable[[], None]] = {
        "card checkout is on": lambda: _set_card_checkout(client, False),
    }
    unknown: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802 - the stdlib's name
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            body: State = {}
            if data.get("action", "setup") == "setup" and data.get("state"):
                handler = handlers.get(data["state"])
                if handler is None:
                    unknown.append(data["state"])
                    self.send_error(500, f"unknown provider state {data['state']!r}")
                    return
                body = handler()
            elif data.get("action") == "teardown" and data.get("state") in teardowns:
                teardowns[data["state"]]()
            payload = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/state"
    finally:
        server.shutdown()
        _set_card_checkout(client, False)
    assert not unknown, f"consumers asked for states this API doesn't set up: {unknown}"


def test_pact_files_are_present() -> None:
    if not PACT_FILES:
        if os.environ.get("REQUIRE_PACTS"):
            pytest.fail(f"no pact files under {PACT_DIR}")
        pytest.skip(f"no pact files under {PACT_DIR} (CI checks out the consumers there)")


@pytest.mark.parametrize("pact_file", PACT_FILES, ids=lambda p: p.stem)
def test_api_honours_consumer_contract(pact_file: Path, base_url: str, state_url: str) -> None:
    (
        pact.Verifier("booking-api", host="127.0.0.1")
        .add_transport(url=base_url)
        .add_source(pact_file)
        .state_handler(state_url, teardown=True, body=True)
        .verify()
    )
