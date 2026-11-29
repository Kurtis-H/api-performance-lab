"""Cancelling an order: refunds, what goes back on sale, deadlines and races."""

from __future__ import annotations

import itertools
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest

from tests.api.conftest import AUDIT_ADMIN_KEY, CANCEL_ADMIN_KEY, SUPPORT_KEYS

ADMIN = {"X-API-Key": CANCEL_ADMIN_KEY}
SUPPORT = {"X-API-Key": SUPPORT_KEYS[0]}
_codes = itertools.count(1)


def event(client: httpx.Client, seats: int = 4, starts_in: timedelta = timedelta(days=30)):
    """An event starting `starts_in` from now. Returns (event id, seat ids)."""
    created = client.post(
        "/admin/events",
        headers=ADMIN,
        json={
            "name": "Cancel test",
            "venue": "Refund hall",
            "starts_at": (datetime.now(UTC) + starts_in).isoformat(),
            "seats": seats,
            "price_cents": 3000,
        },
    )
    assert created.status_code == 201, created.text
    event_id = created.json()["id"]
    page = client.get(f"/events/{event_id}/seats", params={"limit": 100}).json()
    return event_id, [s["id"] for s in page["items"]]


def product(client: httpx.Client, **fields: Any) -> dict[str, Any]:
    created = client.post(
        "/admin/products",
        headers=ADMIN,
        json={"name": "Cancel item", "category": "merch", "price_cents": 1000, **fields},
    )
    assert created.status_code == 201, created.text
    return dict(created.json())


def promo(client: httpx.Client, **fields: Any) -> str:
    code = f"CANCEL-{next(_codes)}"
    created = client.post("/admin/promo-codes", headers=ADMIN, json={"code": code, **fields})
    assert created.status_code == 201, created.text
    return code


def buy(client: httpx.Client, key: str, **body: Any) -> httpx.Response:
    return client.post("/orders", headers={"X-API-Key": key}, json=body)


def cancel(client: httpx.Client, key: str, order_id: int) -> httpx.Response:
    return client.post(f"/orders/{order_id}/cancel", headers={"X-API-Key": key})


def stock(client: httpx.Client, product_id: int) -> int | None:
    return next(p["stock_left"] for p in client.get("/products").json() if p["id"] == product_id)


def test_a_cancelled_order_is_refunded_and_its_seats_go_back_on_sale(
    client: httpx.Client, users
) -> None:
    me, rival = users.key(), users.key()
    event_id, seats = event(client)
    order = buy(client, me, seat_ids=seats[:2]).json()
    assert order["status"] == "paid" and order["refund_cents"] == 0

    cancelled = cancel(client, me, order["id"])
    assert cancelled.status_code == 200, cancelled.text
    body = cancelled.json()
    assert body["status"] == "cancelled"
    assert body["refund_cents"] == order["total_cents"] == 6000
    assert body["cancelled_at"] is not None
    # It stays in the buyer's history, marked cancelled.
    again = client.get(f"/orders/{order['id']}", headers={"X-API-Key": me}).json()
    assert again["status"] == "cancelled" and again["items"] == order["items"]

    # The seats can be bought again, by anyone.
    assert client.get(f"/events/{event_id}").json()["available_seats"] == 4
    assert buy(client, rival, seat_ids=seats[:2]).status_code == 201


def test_cancelling_twice_is_refused(client: httpx.Client, user: str) -> None:
    _, seats = event(client)
    order = buy(client, user, seat_ids=[seats[0]]).json()
    assert cancel(client, user, order["id"]).status_code == 200
    second = cancel(client, user, order["id"])
    assert second.status_code == 409
    assert second.json()["detail"] == "This order is already cancelled"


def test_stock_and_promo_uses_come_back(client: httpx.Client, users) -> None:
    me, rival = users.key(), users.key()
    shirt = product(client, stock=3, price_cents=2000)
    code = promo(client, percent_off=50, max_uses=1)
    order = buy(client, me, products=[{"product_id": shirt["id"], "quantity": 2}], promo_code=code)
    assert order.status_code == 201, order.text
    assert stock(client, shirt["id"]) == 1
    refused = buy(
        client, rival, products=[{"product_id": shirt["id"], "quantity": 1}], promo_code=code
    )
    assert refused.status_code == 409  # the code is used up

    assert cancel(client, me, order.json()["id"]).status_code == 200
    assert stock(client, shirt["id"]) == 3
    reused = buy(
        client, rival, products=[{"product_id": shirt["id"], "quantity": 1}], promo_code=code
    )
    assert reused.status_code == 201, reused.text


def test_unlimited_stock_stays_unlimited(client: httpx.Client, user: str) -> None:
    tote = product(client)  # no stock limit
    order = buy(client, user, products=[{"product_id": tote["id"], "quantity": 2}]).json()
    assert cancel(client, user, order["id"]).status_code == 200
    assert stock(client, tote["id"]) is None


def test_the_deadline_is_24_hours_before_the_event(client: httpx.Client, users) -> None:
    soon_key, later_key = users.key(), users.key()
    _, soon = event(client, starts_in=timedelta(hours=20))
    starts_later = timedelta(hours=30)
    later_event, later = event(client, starts_in=starts_later)

    too_late = buy(client, soon_key, seat_ids=[soon[0]]).json()
    refused = cancel(client, soon_key, too_late["id"])
    assert refused.status_code == 409
    assert refused.json()["detail"].startswith("Cancellations close 24 hours before the event")

    in_time = buy(client, later_key, seat_ids=[later[0]]).json()
    starts_at = datetime.fromisoformat(client.get(f"/events/{later_event}").json()["starts_at"])
    assert datetime.fromisoformat(in_time["cancel_by"]) == starts_at - timedelta(hours=24)
    assert cancel(client, later_key, in_time["id"]).status_code == 200


def test_merch_only_orders_have_no_deadline(client: httpx.Client, user: str) -> None:
    poster = product(client, stock=5)
    order = buy(client, user, products=[{"product_id": poster["id"], "quantity": 1}]).json()
    assert order["cancel_by"] is None
    assert cancel(client, user, order["id"]).status_code == 200


def test_the_earliest_event_sets_the_deadline(client: httpx.Client, user: str) -> None:
    near_event, near = event(client, starts_in=timedelta(days=3))
    far_event, far = event(client, starts_in=timedelta(days=9))
    order = buy(client, user, seat_ids=[near[0], far[0]]).json()
    near_start = datetime.fromisoformat(client.get(f"/events/{near_event}").json()["starts_at"])
    assert datetime.fromisoformat(order["cancel_by"]) == near_start - timedelta(hours=24)
    # The same deadline everywhere the order is shown.
    listed = client.get("/orders", headers={"X-API-Key": user}).json()["items"][0]
    assert listed["cancel_by"] == order["cancel_by"]
    assert far_event != near_event


def test_you_cant_cancel_someone_elses_order(client: httpx.Client, users) -> None:
    me, other = users.key(), users.key()
    _, seats = event(client)
    order = buy(client, me, seat_ids=[seats[0]]).json()
    assert cancel(client, other, order["id"]).status_code == 404
    assert cancel(client, me, order["id"]).status_code == 200


def test_cancelled_seats_dont_count_toward_the_buyer_limit(client: httpx.Client, user: str) -> None:
    _, seats = event(client, seats=20)
    first = buy(client, user, seat_ids=seats[:10]).json()
    assert buy(client, user, seat_ids=[seats[10]]).status_code == 409  # at the limit
    assert cancel(client, user, first["id"]).status_code == 200
    again = buy(client, user, seat_ids=seats[10:20])
    assert again.status_code == 201, again.text


def test_seats_cant_be_cancelled_out_from_under_their_add_ons(
    client: httpx.Client, user: str
) -> None:
    event_id, seats = event(client)
    parking = product(client, event_id=event_id, category="parking", stock=10)
    tickets = buy(client, user, seat_ids=[seats[0]]).json()
    extras = buy(client, user, products=[{"product_id": parking["id"], "quantity": 1}]).json()

    refused = cancel(client, user, tickets["id"])
    assert refused.status_code == 409
    assert extras["reference"] in refused.json()["detail"]
    assert "Cancel that order first" in refused.json()["detail"]

    # In the order the message asks for, both cancel.
    assert cancel(client, user, extras["id"]).status_code == 200
    assert cancel(client, user, tickets["id"]).status_code == 200


def test_another_seat_at_the_event_keeps_the_add_ons_valid(client: httpx.Client, user: str) -> None:
    event_id, seats = event(client)
    parking = product(client, event_id=event_id, category="parking", stock=10)
    first = buy(client, user, seat_ids=[seats[0]]).json()
    buy(client, user, seat_ids=[seats[1]])
    buy(client, user, products=[{"product_id": parking["id"], "quantity": 1}])
    assert cancel(client, user, first["id"]).status_code == 200


def test_add_ons_need_a_seat_that_wasnt_cancelled(client: httpx.Client, user: str) -> None:
    event_id, seats = event(client)
    drink = product(client, event_id=event_id, category="food")
    order = buy(client, user, seat_ids=[seats[0]]).json()
    assert cancel(client, user, order["id"]).status_code == 200
    alone = buy(client, user, products=[{"product_id": drink["id"], "quantity": 1}])
    assert alone.status_code == 409
    assert alone.json()["detail"].startswith("Add-ons need a seat")


# ------------------------------------------------------------------ support


def test_support_can_cancel_after_the_deadline_with_a_reason(
    client: httpx.Client, user: str
) -> None:
    _, seats = event(client, starts_in=timedelta(hours=6))
    order = buy(client, user, seat_ids=[seats[0]]).json()
    assert cancel(client, user, order["id"]).status_code == 409  # too late for the buyer

    reason = "Buyer is ill; goodwill refund agreed by phone"
    done = client.post(
        f"/support/orders/{order['reference'].lower()}/cancel",
        headers=SUPPORT,
        json={"reason": reason},
    )
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "cancelled"
    assert done.json()["refund_cents"] == order["total_cents"]
    assert done.json()["buyer"]["name"].startswith("User ")

    entries = client.get(
        "/admin/support-audit", headers={"X-API-Key": AUDIT_ADMIN_KEY}, params={"limit": 20}
    ).json()["items"]
    mine = next(
        e for e in entries if e["action"] == "order_cancel" and e["target"] == order["reference"]
    )
    assert (mine["found"], mine["note"]) == (True, reason)


def test_refused_support_cancels_are_audited_too(client: httpx.Client, user: str) -> None:
    _, seats = event(client)
    order = buy(client, user, seat_ids=[seats[0]]).json()
    assert cancel(client, user, order["id"]).status_code == 200
    again = client.post(
        f"/support/orders/{order['reference']}/cancel",
        headers=SUPPORT,
        json={"reason": "Asked twice"},
    )
    assert again.status_code == 409
    entries = client.get(
        "/admin/support-audit", headers={"X-API-Key": AUDIT_ADMIN_KEY}, params={"limit": 20}
    ).json()["items"]
    mine = next(
        e for e in entries if e["action"] == "order_cancel" and e["target"] == order["reference"]
    )
    assert mine["note"] == "Asked twice (refused: This order is already cancelled)"


def test_support_cancels_need_a_reason_and_a_support_key(client: httpx.Client, user: str) -> None:
    _, seats = event(client)
    order = buy(client, user, seat_ids=[seats[0]]).json()
    path = f"/support/orders/{order['reference']}/cancel"
    assert client.post(path, headers=SUPPORT, json={}).status_code == 422
    assert client.post(path, headers=SUPPORT, json={"reason": "no"}).status_code == 422
    as_buyer = client.post(path, headers={"X-API-Key": user}, json={"reason": "My own order"})
    assert as_buyer.status_code == 403
    missing = client.post(
        "/support/orders/BK-2222-2222/cancel", headers=SUPPORT, json={"reason": "Test"}
    )
    assert missing.status_code == 404


# -------------------------------------------------------------------- races


@pytest.mark.catches_double_refund
def test_ten_cancels_at_once_refund_once(client: httpx.Client, user: str) -> None:
    shirt = product(client, stock=10)
    order = buy(client, user, products=[{"product_id": shirt["id"], "quantity": 4}]).json()
    assert stock(client, shirt["id"]) == 6

    start = threading.Barrier(10)

    def attempt(_: int) -> int:
        start.wait()
        return cancel(client, user, order["id"]).status_code

    with ThreadPoolExecutor(max_workers=10) as pool:
        codes = sorted(pool.map(attempt, range(10)))

    assert codes == [200] + [409] * 9
    # Four shirts came back, once: not 8, 12 or 40.
    assert stock(client, shirt["id"]) == 10


def test_a_reason_must_be_plain_text(client: httpx.Client, user: str) -> None:
    # Found by the fuzzer: a NUL byte in the reason made the audit insert fail (500).
    _, seats = event(client)
    order = buy(client, user, seat_ids=[seats[0]]).json()
    path = f"/support/orders/{order['reference']}/cancel"
    bad = client.post(path, headers=SUPPORT, json={"reason": "Refund\x00 please"})
    assert bad.status_code == 422
    fine = client.post(path, headers=SUPPORT, json={"reason": "Refund, please.\nCalled twice."})
    assert fine.status_code == 200, fine.text


def test_cancelling_costs_the_same_queries_however_many_products(
    client: httpx.Client, users
) -> None:
    # Restocking ran one UPDATE per product, so a bigger order cost more
    # queries to cancel. Found while setting the load test's query budgets.
    def cancel_queries(n_products: int) -> int:
        me = users.key()
        shirts = [product(client, stock=50) for _ in range(n_products)]
        order = buy(
            client, me, products=[{"product_id": s["id"], "quantity": 2} for s in shirts]
        ).json()
        cancelled = cancel(client, me, order["id"])
        assert cancelled.status_code == 200, cancelled.text
        assert all(stock(client, s["id"]) == 50 for s in shirts)  # all of it came back
        return int(cancelled.headers["X-DB-Queries"])

    assert cancel_queries(1) == cancel_queries(5)
