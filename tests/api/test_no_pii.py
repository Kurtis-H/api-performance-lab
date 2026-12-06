"""No card details, passwords, emails or keys in logs, traces or error bodies.

Round 3 portfolio review, A9. A whole session runs through the API: sign-up
and login with a password, a card checkout (approved, declined, malformed),
merch shipped to an address, a support lookup, and requests that fail. Every
log record (at DEBUG, from every logger), every span attribute and event, and
every error response is then searched for the secrets that went in.

A secret only has to appear once to leak, so every match is listed, with where
it was. The last four digits of a card are allowed: that's how a buyer knows
which card was used. Taking away the handler that strips sent values from 422
answers makes this fail on the card number, CVC and digits.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from sqlalchemy import Engine

from app.config import Settings
from app.flags import reset_to_defaults
from app.main import create_app
from app.seed import ADMIN_KEY, SUPPORT_KEY, user_key
from tests.api.test_flags import seat_and_merch, set_flag
from tests.api.test_payments import HOME, card

BUYER = user_key(257)
# A buyer per malformed card: refused cards count toward a lockout (429), and
# a locked-out request never gets far enough to echo anything.
MALFORMED_BUYERS = [user_key(n) for n in range(258, 262)]
CARD = "5555 5555 5555 4444"  # an approved test Mastercard (4242 is quoted in a help message)
CVC = "937"
PASSWORD = "correct horse battery staple 41"
EMAIL = "pii-probe-4417@example.test"
STREET = "4417 Probe Lane"

SECRETS = {
    "card number": re.compile(r"5555\s?5555\s?5555\s?4444"),
    "card middle digits": re.compile(r"5555\s?5555"),
    "CVC": re.compile(rf"\b{CVC}\b"),
    "password": re.compile(re.escape(PASSWORD)),
    "email": re.compile(re.escape(EMAIL)),
    "street": re.compile(re.escape(STREET)),
    "buyer's API key": re.compile("|".join(re.escape(k) for k in [BUYER, *MALFORMED_BUYERS])),
    "admin key": re.compile(re.escape(ADMIN_KEY)),
    "support key": re.compile(re.escape(SUPPORT_KEY)),
}


@pytest.fixture
def traced(settings: Settings, engine: Engine) -> Iterator[tuple[TestClient, InMemorySpanExporter]]:
    exporter = InMemorySpanExporter()
    try:
        with TestClient(create_app(settings, span_exporter=exporter)) as api:
            set_flag(api, "card_checkout", True)
            exporter.clear()
            yield api, exporter
    finally:
        with engine.begin() as conn:
            reset_to_defaults(conn)


def leaks(text: str) -> list[str]:
    return [name for name, pattern in SECRETS.items() if pattern.search(text)]


def test_a_whole_session_leaves_no_secret_in_logs_traces_or_errors(
    traced: tuple[TestClient, InMemorySpanExporter], caplog: pytest.LogCaptureFixture
) -> None:
    api, exporter = traced
    buyer = {"X-API-Key": BUYER}
    errors: list[tuple[str, str]] = []  # (request, body) of every non-2xx answer

    def call(method: str, path: str, **kwargs: object) -> object:
        response = api.request(method, path, **kwargs)  # type: ignore[arg-type]
        if response.status_code >= 400:
            errors.append((f"{method} {path} -> {response.status_code}", response.text))
        return response

    with caplog.at_level(logging.DEBUG):
        seat, merch = seat_and_merch(api)
        address = {**HOME, "line1": STREET}
        good = card(CARD, cvc=CVC)
        # Card checkout: approved, then declined, then malformed in each field.
        call("POST", "/orders", headers=buyer, json={"seat_ids": [seat], "payment": good})
        call(
            "POST",
            "/orders",
            headers=buyer,
            json={
                "products": [{"product_id": merch, "quantity": 1}],
                "payment": card("4000 0000 0000 0002", cvc=CVC),
                "shipping_address": address,
            },
        )
        call(
            "POST",
            "/orders",
            headers=buyer,
            json={
                "products": [{"product_id": merch, "quantity": 1}],
                "payment": good,
                "shipping_address": address,
            },
        )
        for key, broken in zip(
            MALFORMED_BUYERS,
            (
                {**good, "number": CARD[:-1] + "7"},  # fails the Luhn check
                {**good, "cvc": CVC + "x"},
                {**good, "exp_year": 2001},
                {**good, "number": CARD + " 9999"},
            ),
            strict=True,
        ):
            call(
                "POST",
                "/orders",
                headers={"X-API-Key": key},
                json={"seat_ids": [seat], "payment": broken},
            )
        # A promo code and quote with the card fields where they don't belong.
        call("POST", "/quote", headers=buyer, json={"seat_ids": [seat], "payment": good})
        # Sign-up and login with a password; wrong passwords too.
        call("POST", "/auth/signup", json={"email": EMAIL, "password": PASSWORD, "name": "Probe"})
        call("POST", "/auth/signup", json={"email": EMAIL, "password": "short", "name": "Probe"})
        call("POST", "/auth/login", json={"email": EMAIL, "password": PASSWORD + "!"})
        call("POST", "/auth/login", json={"email": "not an email", "password": PASSWORD})
        # Bad keys, in each place a key can go.
        call("GET", "/orders", headers={"X-API-Key": BUYER + "x"})
        call("GET", "/orders", headers={"Authorization": f"Bearer {BUYER}"})
        # Support staff looking things up, and the admin.
        call("GET", "/support/orders/BK-0000-0000", headers={"X-API-Key": SUPPORT_KEY})
        call("GET", "/admin/flags", headers={"X-API-Key": ADMIN_KEY})

    found: list[str] = []
    for record in caplog.records:
        text = record.getMessage() + (
            logging.Formatter().formatException(record.exc_info) if record.exc_info else ""
        )
        found += [f"log {record.name}: {name}" for name in leaks(text)]
    for span in exporter.get_finished_spans():
        attributes = " ".join(f"{k}={v}" for k, v in (span.attributes or {}).items())
        events = " ".join(
            f"{e.name} " + " ".join(f"{k}={v}" for k, v in (e.attributes or {}).items())
            for e in span.events
        )
        found += [
            f"span {span.name}: {name}" for name in leaks(f"{span.name} {attributes} {events}")
        ]
    for request, body in errors:
        found += [f"error body of {request}: {name}" for name in leaks(body)]

    assert len(errors) >= 8, f"control: too few failures exercised: {[r for r, _ in errors]}"
    assert exporter.get_finished_spans(), "control: no spans recorded"
    assert not found, "\n".join(found)


def test_the_probe_would_notice_a_leak() -> None:
    """Control: each secret matches the way it would leak."""
    assert leaks(f"card {CARD} cvc {CVC}") == ["card number", "card middle digits", "CVC"]
    assert leaks("Card(****4444)") == []
    assert leaks(f"login for {EMAIL}") == ["email"]
    assert leaks(f"X-API-Key: {BUYER}") == ["buyer's API key"]
