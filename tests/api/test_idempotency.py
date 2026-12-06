"""Retrying a checkout never buys twice: the Idempotency-Key header.

A buyer whose connection drops after paying can't tell whether the order went
through, and the app retries. Without a key, that retry is a second order and a
second charge (a double-click on Pay does the same). With the same
Idempotency-Key, the API places the order once and answers every repeat with
that same order.

Rules (docs/idempotency.md):
* same key, same body: the first order, not a new one, and no new charge;
* same key, different body: 409, since the key is reused by mistake;
* same key while the first request is still running: 409, try again shortly;
* a request that fails frees its key, so a retry can still succeed;
* keys belong to one buyer: another buyer's same key is a different order.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import TypeAdapter
from sqlalchemy import Engine, text

from app.config import Settings
from app.flags import reset_to_defaults
from app.keys import hash_key
from app.main import create_app
from app.schemas import OrderIn
from app.seed import user_key
from tests.api.test_flags import seat_and_merch, set_flag
from tests.api.test_payments import HOME, VISA, card, payments_metric

BUYER = user_key(255)
OTHER_BUYER = user_key(256)


@pytest.fixture
def shop(settings: Settings, engine: Engine) -> Iterator[TestClient]:
    """Card checkout on, with a slow payment so repeats overlap the first request."""
    try:
        with TestClient(create_app(settings.with_overrides(payment_delay_ms=300))) as api:
            set_flag(api, "card_checkout", True)
            yield api
    finally:
        with engine.begin() as conn:
            reset_to_defaults(conn)


def buy(api: TestClient, key: str | None, buyer: str = BUYER, **body: Any) -> Any:
    headers = {"X-API-Key": buyer}
    if key is not None:
        headers["Idempotency-Key"] = key
    return api.post("/orders", headers=headers, json=body)


def merch_order(merch: int) -> dict[str, Any]:
    return {
        "products": [{"product_id": merch, "quantity": 1}],
        "payment": VISA,
        "shipping_address": HOME,
    }


def test_a_retry_with_the_same_key_returns_the_first_order(shop: TestClient) -> None:
    _, merch = seat_and_merch(shop)
    approved = payments_metric(shop, "approved")
    first = buy(shop, "retry-1", **merch_order(merch))
    assert first.status_code == 201, first.text
    again = buy(shop, "retry-1", **merch_order(merch))
    assert again.status_code == 201, again.text
    assert again.json()["id"] == first.json()["id"]
    assert again.headers.get("Idempotent-Replayed") == "true"
    assert payments_metric(shop, "approved") == approved + 1  # charged once


def test_a_double_click_places_one_order_and_charges_once(shop: TestClient) -> None:
    """Two identical requests at the same moment: one order; the other is told
    the order is still being placed, or gets that order once it's done."""
    _, merch = seat_and_merch(shop)
    approved = payments_metric(shop, "approved")
    with ThreadPoolExecutor(4) as pool:
        replies = list(pool.map(lambda _: buy(shop, "click-1", **merch_order(merch)), range(4)))
    statuses = sorted(r.status_code for r in replies)
    assert set(statuses) <= {201, 409}, [r.text for r in replies]
    placed = {r.json()["id"] for r in replies if r.status_code == 201}
    assert len(placed) == 1, placed
    assert payments_metric(shop, "approved") == approved + 1
    for r in replies:
        if r.status_code == 409:
            assert "still being placed" in r.json()["detail"]
            assert r.headers.get("Retry-After")


def test_the_same_key_for_a_different_order_is_refused(shop: TestClient) -> None:
    seat, merch = seat_and_merch(shop)
    assert buy(shop, "reuse-1", **merch_order(merch)).status_code == 201
    other = buy(shop, "reuse-1", seat_ids=[seat], payment=VISA)
    assert other.status_code == 409
    assert "different order" in other.json()["detail"]


def test_a_failed_request_frees_its_key(shop: TestClient) -> None:
    _, merch = seat_and_merch(shop)
    declining = {**merch_order(merch), "payment": card("4000000000000002")}
    declined = buy(shop, "after-decline", **declining)
    assert declined.status_code == 402
    # Same key, now with a good card: a decline isn't an order, so this one is placed.
    good = buy(shop, "after-decline", **merch_order(merch))
    assert good.status_code == 201, good.text
    assert "Idempotent-Replayed" not in good.headers


def test_keys_belong_to_one_buyer(shop: TestClient) -> None:
    _, merch = seat_and_merch(shop)
    mine = buy(shop, "shared-key", **merch_order(merch))
    theirs = buy(shop, "shared-key", OTHER_BUYER, **merch_order(merch))
    assert mine.status_code == theirs.status_code == 201
    assert mine.json()["id"] != theirs.json()["id"]


def test_without_a_key_orders_work_as_before(shop: TestClient) -> None:
    """Two separate purchases of the same thing are allowed: only a key marks a repeat."""
    _, merch = seat_and_merch(shop)
    first = buy(shop, None, **merch_order(merch))
    second = buy(shop, None, **merch_order(merch))
    assert first.status_code == second.status_code == 201
    assert first.json()["id"] != second.json()["id"]


@pytest.mark.parametrize("key", ["", "x" * 65, "bad key\n"])
def test_a_malformed_key_is_refused(shop: TestClient, key: str) -> None:
    _, merch = seat_and_merch(shop)
    response = buy(shop, key, **merch_order(merch))
    assert response.status_code == 422  # refused by the documented header pattern
    assert "Idempotency-Key" in response.text


def test_a_claim_left_by_a_killed_request_is_taken_over(shop: TestClient, engine: Engine) -> None:
    """Found by resilience-lab's chaos experiments: a request that dies after
    claiming its key (SIGKILL, or the database gone as it tried to free it)
    left the buyer told "still being placed" for a day. A claim with no order
    that's older than any order can take is now taken over by the retry."""
    _, merch = seat_and_merch(shop)
    with engine.begin() as conn:
        user_id = conn.execute(
            text("SELECT id FROM users WHERE api_key_hash = :h"), {"h": hash_key(BUYER)}
        ).scalar_one()
        conn.execute(
            text(
                "INSERT INTO order_requests (user_id, key, body_hash, created_at) "
                "VALUES (:u, 'abandoned-1', :h, now() - interval '31 seconds')"
            ),
            {"u": user_id, "h": _body_hash(merch_order(merch))},
        )
    approved = payments_metric(shop, "approved")
    retry = buy(shop, "abandoned-1", **merch_order(merch))
    assert retry.status_code == 201, retry.text
    assert "Idempotent-Replayed" not in retry.headers
    assert payments_metric(shop, "approved") == approved + 1
    # And the key now holds that order.
    again = buy(shop, "abandoned-1", **merch_order(merch))
    assert again.json()["id"] == retry.json()["id"]


def test_a_recent_claim_is_still_waited_for(shop: TestClient, engine: Engine) -> None:
    """A claim younger than that may belong to a request still running: 409."""
    _, merch = seat_and_merch(shop)
    with engine.begin() as conn:
        user_id = conn.execute(
            text("SELECT id FROM users WHERE api_key_hash = :h"), {"h": hash_key(BUYER)}
        ).scalar_one()
        conn.execute(
            text(
                "INSERT INTO order_requests (user_id, key, body_hash, created_at) "
                "VALUES (:u, 'running-1', :h, now() - interval '5 seconds')"
            ),
            {"u": user_id, "h": _body_hash(merch_order(merch))},
        )
    response = buy(shop, "running-1", **merch_order(merch))
    assert response.status_code == 409
    assert "still being placed" in response.json()["detail"]


def _body_hash(body: dict[str, Any]) -> str:
    parsed = TypeAdapter(OrderIn).validate_python(body)  # as the route parses it
    return hashlib.sha256(parsed.model_dump_json().encode()).hexdigest()
