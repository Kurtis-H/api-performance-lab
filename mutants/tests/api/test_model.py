"""Model-based tests: random sequences of holds, orders and cancels, checked against a model.

Example tests check the cases someone thought of. Here Hypothesis drives two buyers
through random sequences of holding seats, releasing them, buying seats and merch,
and cancelling, and after every step compares the API with a simple model of what
should be true:

* a seat is sold to at most one order, and the API's sold seats are exactly the
  seats in orders that aren't cancelled;
* a seat someone else holds can't be bought or held;
* stock is the starting stock minus what live orders bought, and never negative;
* an order costs its seats plus its merch, and cancelling gives back both, once.

When a rule fails, Hypothesis shrinks the sequence to the shortest one that still
fails and prints it as steps to reproduce. The steps are sequential, so this finds
logic bugs; the race tests elsewhere cover what happens at the same instant.
"""

from __future__ import annotations

import itertools
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime

import httpx
import pytest
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, Phase, settings
from hypothesis import strategies as st
from hypothesis.stateful import (
    Bundle,
    RuleBasedStateMachine,
    consumes,
    invariant,
    multiple,
    precondition,
    rule,
    run_state_machine_as_test,
)

from app.config import Settings
from app.main import create_app
from app.seed import ADMIN_KEY
from tests.api.conftest import SHOP_ADMIN_KEYS, merch_item

SEATS = 6
SEAT_PRICE = 4000
MERCH_PRICE = 1500
MERCH_STOCK = 3
MERCH_MAX = 2
_admins = itertools.cycle(SHOP_ADMIN_KEYS)
BUYER = st.integers(0, 1)  # which of the two buyers
SEAT = st.integers(0, SEATS - 1)  # which seat of the event


@dataclass
class Placed:
    id: int
    buyer: str
    seats: frozenset[int]
    merch: int
    total: int
    cancelled: bool = False


@dataclass
class Model:
    held: dict[str, frozenset[int]] = field(default_factory=dict)
    orders: dict[int, Placed] = field(default_factory=dict)

    def live(self) -> list[Placed]:
        return [o for o in self.orders.values() if not o.cancelled]

    def sold(self) -> set[int]:
        return {s for o in self.live() for s in o.seats}

    def stock(self) -> int:
        return MERCH_STOCK - sum(o.merch for o in self.live())

    def held_by_others(self, buyer: str) -> set[int]:
        return {s for b, seats in self.held.items() if b != buyer for s in seats}


@pytest.fixture(scope="module")
def model_client(settings: Settings, engine) -> Iterator[httpx.Client]:
    """Its own copy of the API, on the shared database, with no rate limit: a model
    run makes thousands of requests from two buyers. Runs in this process, so a test
    can plant a bug in it."""
    with TestClient(create_app(settings.with_overrides(rate_limit_per_minute=0))) as c:
        yield c


def new_event(client: httpx.Client) -> tuple[int, list[int]]:
    created = client.post(
        "/admin/events",
        headers={"X-API-Key": ADMIN_KEY},
        json={
            "name": "Model test event",
            "venue": "Test hall",
            "starts_at": datetime(2027, 6, 1, 19, tzinfo=UTC).isoformat(),
            "seats": SEATS,
            "price_cents": SEAT_PRICE,
        },
    )
    assert created.status_code == 201, created.text
    event_id = created.json()["id"]
    page = client.get(f"/events/{event_id}/seats", params={"limit": 100})
    return event_id, [s["id"] for s in page.json()["items"]]


def booking_machine(client: httpx.Client, users) -> type[RuleBasedStateMachine]:
    # One pair of buyers for every sequence: each sequence gets a new event and
    # product, so what earlier sequences bought doesn't matter.
    buyers = [users.key(), users.key()]

    class Booking(RuleBasedStateMachine):
        orders = Bundle("orders")

        def __init__(self) -> None:
            super().__init__()
            self.event_id, self.seat_ids = new_event(client)
            made = client.post(
                "/admin/products",
                headers={"X-API-Key": next(_admins)},
                json={
                    "name": "Model test poster",
                    "category": "merch",
                    "price_cents": MERCH_PRICE,
                    "stock": MERCH_STOCK,
                    "max_per_order": MERCH_MAX,
                },
            )
            assert made.status_code == 201, made.text
            self.product_id = made.json()["id"]
            self.buyers = buyers
            self.model = Model()

        # ------------------------------------------------------------ helpers

        def call(self, method: str, path: str, buyer: str, **kw) -> httpx.Response:
            return client.request(method, path, headers={"X-API-Key": buyer}, **kw)

        def seats(self, picks: list[int]) -> list[int]:
            return sorted({self.seat_ids[i] for i in picks})

        # -------------------------------------------------------------- rules

        @rule(who=BUYER, picks=st.lists(SEAT, min_size=1, max_size=3))
        def hold(self, who: int, picks: list[int]) -> None:
            buyer, seats = self.buyers[who], self.seats(picks)
            r = self.call("PUT", f"/events/{self.event_id}/hold", buyer, json={"seat_ids": seats})
            blocked = set(seats) & (self.model.sold() | self.model.held_by_others(buyer))
            if blocked:
                why = f"held {seats} though {sorted(blocked)} were taken"
                assert r.status_code == 409, f"{why}: {r.text}"
            else:
                assert r.status_code == 200, r.text
                self.model.held[buyer] = frozenset(seats)  # replaces what the buyer held

        @rule(who=BUYER)
        def release(self, who: int) -> None:
            buyer = self.buyers[who]
            r = self.call("DELETE", f"/events/{self.event_id}/hold", buyer)
            assert r.status_code == 204, r.text
            self.model.held.pop(buyer, None)

        @rule(
            target=orders,
            who=BUYER,
            picks=st.lists(SEAT, max_size=3),
            merch=st.integers(0, MERCH_MAX + 1),
        )
        def buy(self, who: int, picks: list[int], merch: int):
            buyer, seats = self.buyers[who], self.seats(picks)
            if not seats and not merch:
                return multiple()
            body: dict = {"seat_ids": seats}
            if merch:
                body["products"] = [{"product_id": self.product_id, "quantity": merch}]
            r = self.call("POST", "/orders", buyer, json=body)
            taken = set(seats) & (self.model.sold() | self.model.held_by_others(buyer))
            too_many = merch > MERCH_MAX or merch > self.model.stock()
            if taken or too_many:
                why = (
                    f"seats {sorted(taken)} were taken"
                    if taken
                    else f"stock was {self.model.stock()}"
                )
                assert r.status_code == 409, (
                    f"bought {seats} and {merch} posters, but {why}: {r.text}"
                )
                return multiple()
            assert r.status_code == 201, r.text
            body = r.json()
            expected = len(seats) * SEAT_PRICE + merch * MERCH_PRICE
            got = body["total_cents"]
            assert got == expected, f"total {got}, expected {expected}"
            placed = Placed(body["id"], buyer, frozenset(seats), merch, expected)
            self.model.orders[placed.id] = placed
            return placed.id

        @rule(order_id=consumes(orders), by_owner=st.booleans())
        def cancel(self, order_id: int, by_owner: bool) -> None:
            placed = self.model.orders[order_id]
            other = next(b for b in self.buyers if b != placed.buyer)
            r = self.call("POST", f"/orders/{order_id}/cancel", placed.buyer if by_owner else other)
            if not by_owner:
                assert r.status_code == 404, f"another buyer cancelled order {order_id}: {r.text}"
                return
            assert r.status_code == 200, r.text
            placed.cancelled = True

        @precondition(lambda self: any(o.cancelled for o in self.model.orders.values()))
        @rule(data=st.data())
        def cancel_again(self, data) -> None:
            cancelled = [o for o in self.model.orders.values() if o.cancelled]
            placed = data.draw(st.sampled_from(cancelled))
            r = self.call("POST", f"/orders/{placed.id}/cancel", placed.buyer)
            assert r.status_code == 409, f"order {placed.id} was cancelled twice: {r.text}"

        # --------------------------------------------------------- invariants

        @invariant()
        def sold_seats_match_live_orders(self) -> None:
            page = client.get(
                f"/events/{self.event_id}/seats", params={"status": "sold", "limit": 100}
            )
            assert page.status_code == 200, page.text
            sold = {s["id"] for s in page.json()["items"]}
            want = self.model.sold()
            assert sold == want, f"API sold {sorted(sold)}, live orders hold {sorted(want)}"

        @invariant()
        def no_seat_is_in_two_live_orders(self) -> None:
            seats = [s for o in self.model.live() for s in o.seats]
            assert len(seats) == len(set(seats))

        @invariant()
        def stock_is_what_live_orders_left(self) -> None:
            left = merch_item(client, self.product_id)["stock_left"]
            assert left == self.model.stock() >= 0, f"stock {left}, expected {self.model.stock()}"

        @invariant()
        def every_order_says_what_was_bought(self) -> None:
            for placed in self.model.orders.values():
                got = self.call("GET", f"/orders/{placed.id}", placed.buyer)
                assert got.status_code == 200, got.text
                order = got.json()
                assert order["total_cents"] == placed.total
                assert (order.get("cancelled_at") is not None) == placed.cancelled, order

    return Booking


def _settings(examples: int, shrink: bool = True) -> settings:
    phases = [Phase.explicit, Phase.reuse, Phase.generate] + ([Phase.shrink] if shrink else [])
    return settings(
        phases=phases,
        max_examples=examples,
        stateful_step_count=15,
        deadline=None,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
        derandomize=True,  # the same sequences every run: CI stays reproducible
    )


def test_random_holds_orders_and_cancels_keep_the_books_straight(
    model_client: httpx.Client, users
) -> None:
    run_state_machine_as_test(booking_machine(model_client, users), settings=_settings(50))


def _skip(*_args: object, **_kwargs: object) -> None:
    """A check that checks nothing: the planted bug."""


# Each mutant switches off one check in the running API (the test server runs in this
# process). The model was written without looking for any of them; it must catch all.
MUTANTS = {
    "an order ignores another buyer's hold": ("app.routes.orders", "_check_holds"),
    "an order sells a seat that's already sold": ("app.routes.orders", "_check_seats"),
    "a hold takes seats another buyer holds": ("app.routes.holds", "_check_holds"),
    "a hold takes a seat that's already sold": ("app.routes.holds", "_check_seats"),
}


@pytest.mark.parametrize("mutant", MUTANTS)
def test_the_model_catches_planted_logic_bugs(
    mutant: str, model_client: httpx.Client, users, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, name = MUTANTS[mutant]
    monkeypatch.setattr(f"{module}.{name}", _skip)
    with pytest.raises(AssertionError):  # a rule or invariant of the model, not some other error
        # Finding the bug is enough here: shrinking it would take minutes.
        machine = booking_machine(model_client, users)
        run_state_machine_as_test(machine, settings=_settings(50, shrink=False))
