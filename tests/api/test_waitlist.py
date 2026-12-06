"""The waitlist: released seats go to the buyers waiting, in the order they joined.

Time is moved by back-dating the offer's hold: the API reads every expiry
from the database's own clock, so ageing the row is the same as waiting.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from sqlalchemy import Engine, text

from tests.api.conftest import metric


def h(key: str) -> dict[str, str]:
    return {"X-API-Key": key}


def buy(client: httpx.Client, key: str, seat_ids: list[int]) -> dict:
    response = client.post("/orders", headers=h(key), json={"seat_ids": seat_ids})
    assert response.status_code == 201, response.text
    return response.json()


def join(client: httpx.Client, key: str, event_id: int) -> httpx.Response:
    return client.put(f"/events/{event_id}/waitlist", headers=h(key))


def state(client: httpx.Client, key: str, event_id: int) -> dict:
    response = client.get(f"/events/{event_id}/waitlist", headers=h(key))
    assert response.status_code == 200, response.text
    return response.json()


def time_passes(engine: Engine, event_id: int, seconds: int) -> None:
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE seat_holds SET expires_at = expires_at - make_interval(secs => :s) "
                "WHERE event_id = :e"
            ),
            {"s": seconds, "e": event_id},
        )
        conn.execute(
            text(
                "UPDATE waitlist_entries SET offer_expires_at = "
                "offer_expires_at - make_interval(secs => :s) WHERE event_id = :e"
            ),
            {"s": seconds, "e": event_id},
        )


@pytest.fixture
def sold_out(client: httpx.Client, new_event, users):
    """An event with 2 seats, both sold to one buyer. Returns (event, seats, owner, order ids)."""
    event_id, seats = new_event(seats=2)
    owner = users.key()
    orders = [buy(client, owner, [seat])["id"] for seat in seats]
    return event_id, seats, owner, orders


def test_you_cant_join_while_seats_are_on_sale(client: httpx.Client, new_event, user) -> None:
    event_id, _ = new_event(seats=1)
    response = join(client, user, event_id)
    assert response.status_code == 409
    assert "still on sale" in response.json()["detail"]


def test_buyers_wait_in_the_order_they_joined(client: httpx.Client, sold_out, users) -> None:
    event_id, _, _, _ = sold_out
    first, second = users.key(), users.key()
    first_join = join(client, first, event_id)
    assert first_join.json() == {
        "event_id": event_id,
        "status": "waiting",
        "position": 1,
        "offer": None,
    }
    second_join = join(client, second, event_id)
    assert second_join.json()["position"] == 2
    # Joining again keeps your place.
    again = join(client, first, event_id)
    assert again.json()["position"] == 1


def test_a_cancelled_seat_is_offered_to_the_front_of_the_line(
    client: httpx.Client, engine: Engine, sold_out, users
) -> None:
    event_id, seats, owner, orders = sold_out
    first, second, stranger = users.key(), users.key(), users.key()
    join(client, first, event_id)
    join(client, second, event_id)

    cancelled = client.post(f"/orders/{orders[0]}/cancel", headers=h(owner))
    assert cancelled.status_code == 200

    # Offered by the cancellation itself, before anyone asks: read straight
    # from the database, as anything through the API would settle the line.
    with engine.connect() as conn:
        status = conn.scalar(
            text(
                "SELECT status FROM waitlist_entries w JOIN users u ON u.id = w.user_id "
                "WHERE w.event_id = :e ORDER BY w.joined_at LIMIT 1"
            ),
            {"e": event_id},
        )
    assert status == "offered"

    offer = state(client, first, event_id)
    assert offer["status"] == "offered"
    assert offer["offer"]["seat_id"] == seats[0]
    assert state(client, second, event_id)["position"] == 1
    # Someone not in line can't take it, by holding it or by buying it.
    held = client.put(
        f"/events/{event_id}/hold", headers=h(stranger), json={"seat_ids": [seats[0]]}
    )
    assert held.status_code == 409
    bought = client.post("/orders", headers=h(stranger), json={"seat_ids": [seats[0]]})
    assert bought.status_code == 409

    buy(client, first, [seats[0]])
    assert state(client, first, event_id)["status"] == "bought"


def test_an_offer_not_taken_in_time_goes_to_the_next_buyer(
    client: httpx.Client, engine: Engine, sold_out, users
) -> None:
    event_id, seats, owner, orders = sold_out
    first, second = users.key(), users.key()
    join(client, first, event_id)
    join(client, second, event_id)
    client.post(f"/orders/{orders[0]}/cancel", headers=h(owner))

    time_passes(engine, event_id, 601)

    assert state(client, first, event_id)["status"] == "expired"
    passed_on = state(client, second, event_id)
    assert passed_on["status"] == "offered"
    assert passed_on["offer"]["seat_id"] == seats[0]
    # The first buyer can't buy it any more.
    late = client.post("/orders", headers=h(first), json={"seat_ids": [seats[0]]})
    assert late.status_code == 409


def test_turning_down_an_offer_passes_it_on(client: httpx.Client, sold_out, users) -> None:
    event_id, seats, owner, orders = sold_out
    first, second = users.key(), users.key()
    join(client, first, event_id)
    join(client, second, event_id)
    client.post(f"/orders/{orders[0]}/cancel", headers=h(owner))

    left = client.delete(f"/events/{event_id}/waitlist", headers=h(first))
    assert left.status_code == 204

    assert state(client, first, event_id)["status"] == "left"
    assert state(client, second, event_id)["offer"]["seat_id"] == seats[0]


def test_leaving_and_rejoining_goes_to_the_back(client: httpx.Client, sold_out, users) -> None:
    event_id, _, _, _ = sold_out
    first, second = users.key(), users.key()
    join(client, first, event_id)
    join(client, second, event_id)
    client.delete(f"/events/{event_id}/waitlist", headers=h(first))

    rejoined = join(client, first, event_id)
    assert rejoined.json()["position"] == 2


def test_an_expired_ordinary_hold_reaches_the_line_before_a_stranger(
    client: httpx.Client, engine: Engine, new_event, users
) -> None:
    """A seat held, not bought, comes back when the hold runs out. The line gets it first."""
    event_id, seats = new_event(seats=1)
    holder, waiting, stranger = users.key(), users.key(), users.key()
    held = client.put(f"/events/{event_id}/hold", headers=h(holder), json={"seat_ids": seats})
    assert held.status_code == 200
    joined = join(client, waiting, event_id)
    assert joined.status_code == 200  # the only seat is held

    time_passes(engine, event_id, 1201)

    # The stranger asks first, but the seat goes to the line on the way.
    grab = client.post("/orders", headers=h(stranger), json={"seat_ids": seats})
    assert grab.status_code == 409
    assert state(client, waiting, event_id)["offer"]["seat_id"] == seats[0]


def test_many_cancellations_at_once_go_to_the_line_in_order(
    client: httpx.Client, new_event, users
) -> None:
    """Six seats come back at the same moment: the first six in line get one each."""
    event_id, seats = new_event(seats=6)
    owners = [users.key() for _ in seats]
    orders = [buy(client, owner, [seat])["id"] for owner, seat in zip(owners, seats, strict=True)]
    line = [users.key() for _ in range(9)]
    for key in line:
        joined = join(client, key, event_id)
        assert joined.status_code == 200

    def cancel(i: int) -> int:
        return client.post(f"/orders/{orders[i]}/cancel", headers=h(owners[i])).status_code

    with ThreadPoolExecutor(6) as pool:
        assert list(pool.map(cancel, range(6))) == [200] * 6

    states = [state(client, key, event_id) for key in line]
    assert [s["status"] for s in states] == ["offered"] * 6 + ["waiting"] * 3
    offered = [s["offer"]["seat_id"] for s in states[:6]]
    assert sorted(offered) == sorted(seats)  # every seat once, no one twice
    assert [s["position"] for s in states[6:]] == [1, 2, 3]


def test_offers_are_counted(client: httpx.Client, sold_out, users) -> None:
    event_id, _, owner, orders = sold_out
    before = metric(client, "waitlist_offers_total")
    join(client, users.key(), event_id)
    client.post(f"/orders/{orders[0]}/cancel", headers=h(owner))
    assert metric(client, "waitlist_offers_total") == before + 1
