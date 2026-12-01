"""The support console: references, lookups, the support role and the audit log."""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import Engine, text

from tests.api.conftest import AUDIT_ADMIN_KEY, SUPPORT_KEYS, all_merch

NewEvent = Callable[..., tuple[int, list[int]]]

SUPPORT = {"X-API-Key": SUPPORT_KEYS[0]}
ADMIN = {"X-API-Key": AUDIT_ADMIN_KEY}
REFERENCE = re.compile(r"^BK-[2-9A-HJKMNP-Z]{4}-[2-9A-HJKMNP-Z]{4}$")


def buy(client: httpx.Client, key: str, **body: object) -> dict:
    placed = client.post("/orders", headers={"X-API-Key": key}, json=body)
    assert placed.status_code == 201, placed.text
    return placed.json()


def buyer_id(client: httpx.Client, key: str) -> int:
    """The id behind a key, as support would find it from an order."""
    order = buy(client, key, products=[{"product_id": merch_id(client), "quantity": 1}])
    found = client.get(f"/support/orders/{order['reference']}", headers=SUPPORT)
    assert found.status_code == 200, found.text
    return int(found.json()["buyer"]["id"])


def merch_id(client: httpx.Client) -> int:
    unlimited = [p for p in all_merch(client, limit=100)[0] if p["stock_left"] is None]
    return int(unlimited[0]["id"])


def audit_log(client: httpx.Client, **params: object) -> list[dict]:
    page = client.get("/admin/support-audit", headers=ADMIN, params={"limit": 100, **params})
    assert page.status_code == 200, page.text
    return list(page.json()["items"])


def test_every_order_gets_a_reference_the_buyer_can_quote(
    client: httpx.Client, user: str, new_event: NewEvent
) -> None:
    _, seats = new_event(seats=2)
    order = buy(client, user, seat_ids=seats)
    assert REFERENCE.match(order["reference"]), order["reference"]
    # The same reference everywhere the buyer sees the order.
    one = client.get(f"/orders/{order['id']}", headers={"X-API-Key": user}).json()
    listed = client.get("/orders", headers={"X-API-Key": user}).json()["items"]
    assert one["reference"] == order["reference"]
    assert listed[0]["reference"] == order["reference"]


def test_references_are_random_not_counted(client: httpx.Client, user: str) -> None:
    product = merch_id(client)
    refs = [
        buy(client, user, products=[{"product_id": product, "quantity": 1}])["reference"]
        for _ in range(8)
    ]
    assert len(set(refs)) == len(refs)
    # Consecutive orders share no obvious pattern: not one position stays the same.
    bodies = [r.replace("-", "")[2:] for r in refs]
    assert all(len({b[i] for b in bodies}) > 1 for i in range(8))


def test_support_finds_an_order_by_its_reference(
    client: httpx.Client, user: str, new_event: NewEvent
) -> None:
    _, seats = new_event(seats=3, price_cents=5000)
    order = buy(
        client,
        user,
        seat_ids=seats[:2],
        products=[{"product_id": merch_id(client), "quantity": 2}],
        promo_code="WELCOME10",
    )

    found = client.get(f"/support/orders/{order['reference']}", headers=SUPPORT)
    assert found.status_code == 200, found.text
    body = found.json()
    # Everything the buyer sees, plus who the buyer is, and nothing else.
    assert {k: v for k, v in body.items() if k != "buyer"} == order
    assert set(body["buyer"]) == {"id", "name"}
    assert body["buyer"]["name"].startswith("User ")
    assert body["promo_code"] == "WELCOME10" and body["discount_cents"] > 0
    assert [p["quantity"] for p in body["products"]] == [2]


@pytest.mark.parametrize(
    "typed", [str.lower, lambda r: r.replace("-", " "), lambda r: r.replace("-", "")]
)
def test_a_reference_is_found_however_it_is_typed(client: httpx.Client, user: str, typed) -> None:
    order = buy(client, user, products=[{"product_id": merch_id(client), "quantity": 1}])
    found = client.get(f"/support/orders/{typed(order['reference'])}", headers=SUPPORT)
    assert found.status_code == 200, found.text
    assert found.json()["id"] == order["id"]


@pytest.mark.parametrize(
    "reference", ["BK-2222-2222", "BK-0000-1111", "not-a-ref", "BK%00X", "%20"]
)
def test_unknown_or_malformed_references_are_404(client: httpx.Client, reference: str) -> None:
    missing = client.get(f"/support/orders/{reference}", headers=SUPPORT)
    assert missing.status_code == 404, missing.text


def test_support_sees_a_buyers_orders_and_live_holds(
    client: httpx.Client, users, new_event: NewEvent, engine: Engine
) -> None:
    key = users.key()
    event_id, seats = new_event(seats=4)
    buy(client, key, seat_ids=[seats[0]])
    held = client.put(
        f"/events/{event_id}/hold", headers={"X-API-Key": key}, json={"seat_ids": seats[1:3]}
    )
    assert held.status_code == 200, held.text
    who = buyer_id(client, key)  # places a second order, of merch

    summary = client.get(f"/support/buyers/{who}", headers=SUPPORT)
    assert summary.status_code == 200, summary.text
    body = summary.json()
    assert body["id"] == who and body["order_count"] == 2
    newest, oldest = body["orders"]
    assert (newest["seat_count"], newest["product_count"]) == (0, 1)
    assert (oldest["seat_count"], oldest["product_count"]) == (1, 0)
    assert [h["seat_id"] for h in body["holds"]] == seats[1:3]
    assert all(h["event_id"] == event_id for h in body["holds"])

    # An expired hold is history, not something support needs to explain.
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE seat_holds SET expires_at = :past WHERE seat_id = :seat"),
            {"past": datetime.now(UTC) - timedelta(seconds=1), "seat": seats[1]},
        )
    later = client.get(f"/support/buyers/{who}", headers=SUPPORT).json()
    assert [h["seat_id"] for h in later["holds"]] == [seats[2]]


def test_staff_accounts_are_not_buyers(client: httpx.Client, engine: Engine) -> None:
    with engine.connect() as conn:
        staff = conn.execute(
            text("SELECT id FROM users WHERE is_admin OR is_support ORDER BY id")
        ).scalars()
        staff_ids = list(staff)
    assert len(staff_ids) > 1
    for staff_id in staff_ids:
        assert client.get(f"/support/buyers/{staff_id}", headers=SUPPORT).status_code == 404


def test_buyers_cant_use_the_console(client: httpx.Client, user: str) -> None:
    order = buy(client, user, products=[{"product_id": merch_id(client), "quantity": 1}])
    mine = {"X-API-Key": user}
    # Not even for their own order: the console shows other people's data.
    assert client.get(f"/support/orders/{order['reference']}", headers=mine).status_code == 403
    assert client.get("/support/buyers/2", headers=mine).status_code == 403
    assert client.get(f"/support/orders/{order['reference']}").status_code == 401


def test_support_staff_get_nothing_beyond_the_console(client: httpx.Client) -> None:
    assert client.get("/admin/support-audit", headers=SUPPORT).status_code == 403
    made = client.post(
        "/admin/events",
        headers=SUPPORT,
        json={"name": "x", "venue": "y", "starts_at": "2027-06-01T19:00:00Z", "seats": 1},
    )
    assert made.status_code == 403
    # Support staff aren't buyers either: their own order list is empty.
    assert client.get("/orders", headers=SUPPORT).json()["items"] == []


@pytest.mark.catches_unaudited_lookup
def test_every_lookup_is_audited_hits_and_misses(client: httpx.Client, user: str) -> None:
    staff = {"X-API-Key": SUPPORT_KEYS[0]}
    order = buy(client, user, products=[{"product_id": merch_id(client), "quantity": 1}])
    before = audit_log(client)
    last_id = before[0]["id"] if before else 0

    hit = client.get(f"/support/orders/{order['reference'].lower()}", headers=staff)
    miss = client.get("/support/orders/BK-2222-2222", headers=staff)
    junk = client.get("/support/orders/bad%00input", headers=staff)
    who = hit.json()["buyer"]["id"]
    buyer = client.get(f"/support/buyers/{who}", headers=staff)
    assert (hit.status_code, miss.status_code, junk.status_code, buyer.status_code) == (
        200,
        404,
        404,
        200,
    )

    new = [e for e in audit_log(client) if e["id"] > last_id]
    mine = [
        (e["action"], e["target"], e["found"])
        for e in reversed(new)
        if e["actor_name"] == "Support 1"
    ]
    assert mine == [
        ("order_lookup", order["reference"], True),  # stored as found, not as typed
        ("order_lookup", "BK-2222-2222", False),
        ("order_lookup", "badinput", False),
        ("buyer_lookup", str(who), True),
    ]


def test_the_audit_log_filters_by_staff_member(client: httpx.Client) -> None:
    other = {"X-API-Key": SUPPORT_KEYS[1]}
    client.get("/support/orders/BK-3333-3333", headers=other)
    entries = audit_log(client)
    actor = next(e["actor_id"] for e in entries if e["actor_name"] == "Support 2")
    only = audit_log(client, actor_id=actor)
    assert only and all(e["actor_id"] == actor for e in only)
    # Newest first.
    assert [e["id"] for e in only] == sorted((e["id"] for e in only), reverse=True)
