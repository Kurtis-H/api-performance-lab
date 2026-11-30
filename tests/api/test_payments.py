"""Card checkout: paying with a test card, and a shipping address for merch.

Each test runs in its own app with the card_checkout flag switched on (the
shared test server has it off, as a fresh API does), and puts the flags back
afterwards. Its own app also means its own card-refusal limit.

Besides what a buyer sees, these check what must never happen: a card number
stored, echoed back, or charged when the order fails.
"""

from __future__ import annotations

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

import app.payments as payments
import app.routes.orders as orders_routes
from app.config import Settings
from app.flags import reset_to_defaults
from app.main import create_app
from app.payments import _luhn_ok
from app.seed import ADMIN_KEY, user_key
from tests.api.test_flags import seat_and_merch, set_flag
from tests.api.test_shop import new_promo

ADMIN = {"X-API-Key": ADMIN_KEY}
# Buyers of these tests' own: each test runs in its own app, with its own limits,
# so the same two buyers serve them all without taking from the shared pool.
BUYER = user_key(253)
OTHER_BUYER = user_key(254)
VISA = {"number": "4242 4242 4242 4242", "exp_month": 12, "exp_year": 2030, "cvc": "123"}
HOME = {
    "name": "Ada Lovelace",
    "line1": "1 Main St",
    "city": "Eagle Mountain",
    "state": "UT",
    "postal_code": "84005",
}


@pytest.fixture
def user() -> str:
    return BUYER


@pytest.fixture
def shop(settings: Settings, engine: Engine) -> Iterator[TestClient]:
    """An app of its own with card checkout on for everyone."""
    try:
        with TestClient(create_app(settings)) as api:
            set_flag(api, "card_checkout", True)
            yield api
    finally:
        with engine.begin() as conn:
            reset_to_defaults(conn)


def card(number: str, **changes: Any) -> dict[str, Any]:
    return {**VISA, "number": number, **changes}


def buy(api: TestClient, user: str, **body: Any) -> Any:
    return api.post("/orders", headers={"X-API-Key": user}, json=body)


def order_count(engine: Engine) -> int:
    with engine.connect() as conn:
        return int(conn.execute(text("SELECT count(*) FROM orders")).scalar_one())


def a_number_not_on_the_list() -> str:
    """A well-formed (Luhn-valid) Visa number this processor doesn't know."""
    base = "411111111111110"
    for last in "0123456789":
        if _luhn_ok(base + last) and base + last != "4111111111111111":
            return base + last
    return "4111111111111111"


# ---------------------------------------------------------------- happy path


def test_paying_for_seats_with_a_test_card(shop: TestClient, user: str) -> None:
    seat, _ = seat_and_merch(shop)
    response = buy(shop, user, seat_ids=[seat], payment=VISA)
    assert response.status_code == 201, response.text
    order = response.json()
    assert order["payment"] == {"brand": "visa", "last4": "4242"}
    assert order["shipping_address"] is None
    # And the order shows it later, too.
    again = shop.get(f"/orders/{order['id']}", headers={"X-API-Key": user}).json()
    assert again["payment"] == {"brand": "visa", "last4": "4242"}


@pytest.mark.parametrize(
    ("number", "cvc", "brand", "last4"),
    [
        ("5555 5555 5555 4444", "123", "mastercard", "4444"),
        ("3782-822463-10005", "1234", "amex", "0005"),
        ("6011111111111117", "123", "discover", "1117"),
    ],
)
def test_each_approved_test_card_works(
    shop: TestClient, user: str, number: str, cvc: str, brand: str, last4: str
) -> None:
    seat, _ = seat_and_merch(shop)
    response = buy(shop, user, seat_ids=[seat], payment=card(number, cvc=cvc))
    assert response.status_code == 201, response.text
    assert response.json()["payment"] == {"brand": brand, "last4": last4}


def test_merch_is_shipped_to_the_address_given(shop: TestClient, user: str) -> None:
    _, merch = seat_and_merch(shop)
    address = {**HOME, "line1": "  1 Main St  ", "line2": "Apt 2", "state": "ut"}
    response = buy(shop, user, products=[{"product_id": merch, "quantity": 1}], payment=VISA,
                   shipping_address=address)  # fmt: skip
    assert response.status_code == 201, response.text
    assert response.json()["shipping_address"] == {
        **HOME,
        "line2": "Apt 2",
        "country": "US",
    }


def test_a_cancelled_card_order_keeps_how_it_was_paid(shop: TestClient, user: str) -> None:
    seat, _ = seat_and_merch(shop)
    order = buy(shop, user, seat_ids=[seat], payment=VISA).json()
    cancelled = shop.post(f"/orders/{order['id']}/cancel", headers={"X-API-Key": user})
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["refund_cents"] == order["total_cents"]
    assert cancelled.json()["payment"] == {"brand": "visa", "last4": "4242"}


# ----------------------------------------------------------------- declines


@pytest.mark.parametrize(
    ("number", "status", "says"),
    [
        ("4000000000000002", 402, "declined"),
        ("4000000000009995", 402, "insufficient funds"),
        ("4000000000000127", 402, "security code is incorrect"),
        ("4000000000000069", 402, "expired"),
        ("4000000000000119", 502, "not charged"),
    ],
)
def test_a_refused_card_places_no_order_and_sells_no_seat(
    shop: TestClient, user: str, engine: Engine, number: str, status: int, says: str
) -> None:
    seat, _ = seat_and_merch(shop)
    before = order_count(engine)
    response = buy(shop, user, seat_ids=[seat], payment=card(number))
    assert response.status_code == status, response.text
    assert says in response.json()["detail"]
    assert order_count(engine) == before
    # The seat is still for sale: buy it with a good card.
    assert buy(shop, user, seat_ids=[seat], payment=VISA).status_code == 201


# ----------------------------------------------------------- what's checked


@pytest.mark.parametrize(
    ("payment", "says"),
    [
        (card("4242 4242 4242 4241"), "isn't valid"),  # fails the Luhn check
        (card("4242"), "12 to 19 digits"),
        (card("4242 4242 4242 424x"), "12 to 19 digits"),
        (card("４２４２４２４２４２４２４２４２"), "12 to 19 digits"),  # full-width digits
        (card(a_number_not_on_the_list()), "only takes test cards"),
        (card("4242424242424242", exp_year=2020), "expired"),
        (card("4242424242424242", exp_year=2100), "expiry year"),
        (card("4242424242424242", cvc="12"), "3-digit"),
        (card("4242424242424242", cvc="1234"), "3-digit"),
        (card("378282246310005", cvc="123"), "4-digit"),
    ],
)
def test_card_details_are_checked_and_the_reason_given(
    shop: TestClient, user: str, payment: dict[str, Any], says: str
) -> None:
    seat, _ = seat_and_merch(shop)
    response = buy(shop, user, seat_ids=[seat], payment=payment)
    assert response.status_code == 400, response.text
    assert says in response.json()["detail"]


def test_a_card_is_required_when_card_checkout_is_on(shop: TestClient, user: str) -> None:
    seat, _ = seat_and_merch(shop)
    response = buy(shop, user, seat_ids=[seat])
    assert response.status_code == 400
    assert response.json()["detail"] == "Add a card to pay with."


@pytest.mark.parametrize(
    ("changes", "says"),
    [
        ({"state": "ZZ"}, "state code"),
        ({"postal_code": "8400A"}, "ZIP code"),
        ({"postal_code": "84005-12"}, "ZIP code"),
    ],
)
def test_shipping_addresses_are_checked(
    shop: TestClient, user: str, changes: dict[str, str], says: str
) -> None:
    _, merch = seat_and_merch(shop)
    response = buy(shop, user, products=[{"product_id": merch, "quantity": 1}], payment=VISA,
                   shipping_address={**HOME, **changes})  # fmt: skip
    assert response.status_code == 400, response.text
    assert says in response.json()["detail"]


@pytest.mark.parametrize("field", ["name", "line1", "city"])
@pytest.mark.parametrize(
    "value",
    [
        "   ",
        "1 Main St\nX-Injected: yes",
        "a\x00b",
        # Unicode's own line breaks (pentest BP-15): splitlines() splits at each.
        "1 Main St\u2028Deliver to: 9 Other Rd",
        "1 Main St\u2029Deliver to: 9 Other Rd",
        "1 Main St\u0085Deliver to: 9 Other Rd",
        "1 Main St\x7f",
    ],
    ids=["blank", "newline", "nul", "line-separator", "paragraph-separator", "next-line", "delete"],
)
def test_address_lines_take_no_blanks_or_control_characters(
    shop: TestClient, user: str, field: str, value: str
) -> None:
    _, merch = seat_and_merch(shop)
    response = buy(shop, user, products=[{"product_id": merch, "quantity": 1}], payment=VISA,
                   shipping_address={**HOME, field: value})  # fmt: skip
    assert response.status_code == 422, response.text


def test_merch_needs_an_address_and_tickets_take_none(shop: TestClient, user: str) -> None:
    seat, merch = seat_and_merch(shop)
    no_address = buy(shop, user, products=[{"product_id": merch, "quantity": 1}], payment=VISA)
    assert no_address.status_code == 400
    assert no_address.json()["detail"] == "Add a shipping address for the merch."
    seats_with_address = buy(shop, user, seat_ids=[seat], payment=VISA, shipping_address=HOME)
    assert seats_with_address.status_code == 400
    assert "Only merch is shipped" in seats_with_address.json()["detail"]


def test_a_quote_takes_no_card(shop: TestClient, user: str) -> None:
    """A quote is only a price, so its schema has no card: sending one is refused."""
    seat, _ = seat_and_merch(shop)
    body = {"seat_ids": [seat], "payment": VISA}
    response = shop.post("/quote", headers={"X-API-Key": user}, json=body)
    assert response.status_code == 422
    assert "4242" not in response.text


# ------------------------------------------------------------------ security


def test_the_card_number_is_never_stored(shop: TestClient, user: str, engine: Engine) -> None:
    seat, _ = seat_and_merch(shop)
    order = buy(shop, user, seat_ids=[seat], payment=VISA).json()
    with engine.connect() as conn:
        row = (
            conn.execute(text("SELECT * FROM orders WHERE id = :id"), {"id": order["id"]})
            .mappings()
            .one()
        )
        # Everything in every table, as text: no column anywhere holds the number or the code.
        dump = (
            conn.execute(
                text(
                    "SELECT string_agg(t::text, ' ') FROM ("
                    "SELECT row_to_json(o)::text AS t FROM orders o UNION ALL "
                    "SELECT row_to_json(a)::text FROM support_audit a) all_rows"
                )
            ).scalar_one()
            or ""
        )
    assert row["payment_last4"] == "4242" and row["payment_brand"] == "visa"
    assert row["payment_charge_id"].startswith("ch_test_")
    assert "4242424242424242" not in dump
    assert "4242 4242 4242 4242" not in dump
    assert '"exp_year"' not in dump


def test_a_refused_card_is_not_repeated_back(shop: TestClient, user: str) -> None:
    seat, _ = seat_and_merch(shop)
    number = "4000000000000002"
    for payment in (card(number), card(a_number_not_on_the_list()), card("4242 4242 4242 4241")):
        response = buy(shop, user, seat_ids=[seat], payment=payment)
        assert response.status_code in (400, 402)
        digits = payment["number"].replace(" ", "")
        assert digits not in response.text and digits[-8:] not in response.text


def test_an_invalid_body_does_not_echo_what_was_sent(shop: TestClient, user: str) -> None:
    """FastAPI's 422 repeats the bad value by default; this API's doesn't."""
    seat, _ = seat_and_merch(shop)
    secret = "4242424242424242" * 2  # too long: a 422, not a 400
    response = buy(shop, user, seat_ids=[seat], payment=card(secret, cvc="98765432109"))
    assert response.status_code == 422
    assert "4242424242424242" not in response.text and "98765432109" not in response.text
    assert response.json()["detail"][0]["loc"][-1] in ("number", "cvc")
    # The same holds for passwords.
    long_password = "hunter2-" * 200
    signin = shop.post("/auth/login", json={"email": "x@example.test", "password": long_password})
    assert signin.status_code == 422 and "hunter2" not in signin.text


def test_card_testing_is_cut_off(shop: TestClient, user: str) -> None:
    """After 5 refused cards, every card is refused for a while, even a good one,
    so a list of stolen numbers can't be checked one by one."""
    seat, _ = seat_and_merch(shop)
    for _ in range(5):
        assert buy(shop, user, seat_ids=[seat], payment=card("4000000000000002")).status_code == 402
    blocked = buy(shop, user, seat_ids=[seat], payment=VISA)
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) > 0
    assert "4242" not in blocked.text


def test_card_testing_limits_are_per_buyer(shop: TestClient, user: str) -> None:
    other_user = OTHER_BUYER
    seat, _ = seat_and_merch(shop)
    for _ in range(5):
        buy(shop, user, seat_ids=[seat], payment=card("4000000000000002"))
    assert buy(shop, user, seat_ids=[seat], payment=VISA).status_code == 429
    assert buy(shop, other_user, seat_ids=[seat], payment=VISA).status_code == 201


# ------------------------------------------------------------- flag is off


def test_with_card_checkout_off_orders_work_as_before(client: Any, user: str) -> None:
    """The shared server, like a fresh API, has card checkout off."""
    seat, _ = seat_and_merch(client)
    order = client.post("/orders", headers={"X-API-Key": user}, json={"seat_ids": [seat]})
    assert order.status_code == 201, order.text
    assert order.json()["payment"] is None
    with_card = client.post(
        "/orders", headers={"X-API-Key": user}, json={"seat_ids": [seat], "payment": VISA}
    )
    assert with_card.status_code == 403
    assert "isn't available to you yet" in with_card.json()["detail"]


def test_card_testing_limit_holds_when_cards_are_tried_at_once(
    settings: Settings, engine: Engine
) -> None:
    """Found by the k6 checkout test: counting refusals after the processor
    answered let attempts in flight together through, 8 against a limit of 5.
    Each attempt now holds a token from the start."""
    slow = replace(settings, payment_delay_ms=200)
    try:
        with TestClient(create_app(slow)) as api:
            set_flag(api, "card_checkout", True)
            seat, _ = seat_and_merch(api)
            body = {"seat_ids": [seat], "payment": card("4000000000000002")}
            with ThreadPoolExecutor(max_workers=12) as pool:
                statuses = list(
                    pool.map(
                        lambda _: (
                            api.post("/orders", headers={"X-API-Key": BUYER}, json=body).status_code
                        ),
                        range(12),
                    )
                )
    finally:
        with engine.begin() as conn:
            reset_to_defaults(conn)
    assert statuses.count(402) <= 5, statuses
    assert statuses.count(429) >= 7, statuses


def test_good_cards_and_other_failures_do_not_count_toward_the_limit(
    shop: TestClient, user: str
) -> None:
    seat, merch = seat_and_merch(shop)
    no_address = {"products": [{"product_id": merch, "quantity": 1}], "payment": VISA}
    for _ in range(8):
        # Approved, or refused for something other than the card: neither counts.
        assert buy(shop, user, **no_address).status_code == 400
        assert buy(shop, user, products=[{"product_id": merch, "quantity": 1}], payment=VISA,
                   shipping_address=HOME).status_code == 201  # fmt: skip
    assert buy(shop, user, seat_ids=[seat], payment=VISA).status_code == 201


@pytest.mark.parametrize("line1", ["Café 12, Rue d'Été", "東京都千代田区 1-2-3", "Apt 2 · Unit B"])
def test_addresses_in_any_script_are_taken(shop: TestClient, user: str, line1: str) -> None:
    _, merch = seat_and_merch(shop)
    response = buy(shop, user, products=[{"product_id": merch, "quantity": 1}], payment=VISA,
                   shipping_address={**HOME, "line1": line1})  # fmt: skip
    assert response.status_code == 201, response.text
    assert response.json()["shipping_address"]["line1"] == line1


# ------------------------------------------- payment timing, voids and $0 orders


def payments_metric(api: TestClient, outcome: str) -> float:
    for row in api.get("/metrics").text.splitlines():
        if row.startswith(f'payments_total{{outcome="{outcome}"}} '):
            return float(row.split()[1])
    return 0.0


def test_an_order_that_fails_after_the_charge_is_voided(
    shop: TestClient, user: str, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    seat, _ = seat_and_merch(shop)
    before_orders, before_voids = order_count(engine), payments_metric(shop, "voided")

    def broken_reference() -> str:
        raise RuntimeError("database went away after the card was charged")

    monkeypatch.setattr(orders_routes, "new_reference", broken_reference)
    with TestClient(shop.app, raise_server_exceptions=False) as api:
        response = buy(api, user, seat_ids=[seat], payment=VISA)
    assert response.status_code == 500
    assert order_count(engine) == before_orders
    assert payments_metric(shop, "voided") == before_voids + 1


def test_a_free_order_charges_nothing(shop: TestClient, user: str) -> None:
    seat, _ = seat_and_merch(shop)
    approved_before = payments_metric(shop, "approved")
    code = new_promo(shop, percent_off=100)  # type: ignore[arg-type]
    response = buy(shop, user, seat_ids=[seat], promo_code=code, payment=VISA)
    assert response.status_code == 201, response.text
    order = response.json()
    assert order["total_cents"] == 0
    assert order["payment"] is None  # processors refuse $0 charges: none was made
    assert payments_metric(shop, "approved") == approved_before


def test_a_price_that_changes_while_paying_is_refused_and_voided(
    shop: TestClient, user: str, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, merch = seat_and_merch(shop)
    real_charge = payments.charge

    def charge_while_an_admin_reprices(*args: Any, **kwargs: Any) -> Any:
        with engine.begin() as conn:
            # Fails instead of waiting if the order holds the product's lock
            # while paying, which is the behavior this test rules out.
            conn.execute(text("SET LOCAL lock_timeout = '2s'"))
            reprice = text("UPDATE products SET price_cents = 9999 WHERE id = :id")
            conn.execute(reprice, {"id": merch})
        return real_charge(*args, **kwargs)

    monkeypatch.setattr(payments, "charge", charge_while_an_admin_reprices)
    voids = payments_metric(shop, "voided")
    response = buy(shop, user, products=[{"product_id": merch, "quantity": 1}], payment=VISA,
                   shipping_address=HOME)  # fmt: skip
    assert response.status_code == 409
    assert "price changed" in response.json()["detail"]
    assert payments_metric(shop, "voided") == voids + 1


def test_buyers_of_one_product_do_not_wait_for_each_others_payments(
    settings: Settings, users: Any
) -> None:
    """The payment used to happen with the product's row locked, so buyers of the
    same product paid one at a time: with a 200 ms payment, 8 orders took 1.6 s
    or more. Now the lock is taken after paying."""
    slow = settings.with_overrides(payment_delay_ms=200)
    with TestClient(create_app(slow)) as api:
        merch = api.post(
            "/admin/products",
            headers=ADMIN,
            json={"name": "Popular poster", "category": "merch", "price_cents": 1000},
        ).json()["id"]
        keys = [users.key() for _ in range(8)]
        import time

        started = time.monotonic()
        with ThreadPoolExecutor(8) as pool:
            statuses = list(
                pool.map(
                    lambda key: (
                        buy(api, key, products=[{"product_id": merch, "quantity": 1}]).status_code
                    ),
                    keys,
                )
            )
        elapsed = time.monotonic() - started
    assert statuses == [201] * 8
    assert elapsed < 1.0, f"8 orders took {elapsed:.2f}s: payments are waiting on each other"
