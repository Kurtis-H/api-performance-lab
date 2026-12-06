"""Feature flags over the API: reporting, admin changes, rollout and enforcement.

Each test that changes a flag does it in its own app, and the flags are put
back afterwards. The shared test server reads them once at startup, so it
never sees the change.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app import flags as feature_flags
from app.config import Settings
from app.flags import bucket, reset_to_defaults
from app.keys import hash_key
from app.main import create_app
from app.seed import ADMIN_KEY

ADMIN = {"X-API-Key": ADMIN_KEY}


@pytest.fixture
def own_app(settings: Settings, engine: Engine) -> Iterator[TestClient]:
    try:
        with TestClient(create_app(settings)) as api:
            yield api
    finally:
        with engine.begin() as conn:
            reset_to_defaults(conn)


def set_flag(api: TestClient | httpx.Client, name: str, enabled: bool, percent: int = 100) -> Any:
    response = api.put(
        f"/admin/flags/{name}", headers=ADMIN, json={"enabled": enabled, "rollout_percent": percent}
    )
    assert response.status_code == 200, response.text
    return response.json()


def user_id(engine: Engine, key: str) -> int:
    with engine.connect() as conn:
        return int(
            conn.execute(
                text("SELECT id FROM users WHERE api_key_hash = :h"), {"h": hash_key(key)}
            ).scalar_one()
        )


def seat_and_merch(client: httpx.Client) -> tuple[int, int]:
    event = client.post(
        "/admin/events",
        headers=ADMIN,
        json={
            "name": "Flag test",
            "venue": "Flag hall",
            "starts_at": "2027-06-01T19:00:00+00:00",
            "seats": 3,
            "price_cents": 2000,
        },
    ).json()
    seat = client.get(f"/events/{event['id']}/seats").json()["items"][0]["id"]
    merch = client.post(
        "/admin/products",
        headers=ADMIN,
        json={"name": "Flag shirt", "category": "merch", "price_cents": 1500},
    ).json()
    return seat, merch["id"]


def test_flags_start_on_except_card_checkout(client: httpx.Client) -> None:
    # Card checkout needs clients that send a card, so it's rolled out by an
    # admin rather than on for everyone the moment the API ships.
    assert client.get("/flags").json() == {
        "shop": True,
        "promo_codes": True,
        "card_checkout": False,
    }
    listed = client.get("/admin/flags", headers=ADMIN).json()
    assert [(f["name"], f["enabled"], f["rollout_percent"]) for f in listed] == [
        ("shop", True, 100),
        ("promo_codes", True, 100),
        ("card_checkout", False, 100),
    ]


def test_only_admins_change_flags_and_only_real_ones(client: httpx.Client, user: str) -> None:
    body = {"enabled": False, "rollout_percent": 100}
    assert client.put("/admin/flags/shop", json=body).status_code == 401
    assert (
        client.put("/admin/flags/shop", headers={"X-API-Key": user}, json=body).status_code == 403
    )
    assert client.put("/admin/flags/new_thing", headers=ADMIN, json=body).status_code == 404
    for bad in (
        {"enabled": True, "rollout_percent": 101},
        {"enabled": True, "rollout_percent": -1},
        {"enabled": True, "rollout_percent": 50, "description": "mine"},  # unknown field
    ):
        assert client.put("/admin/flags/shop", headers=ADMIN, json=bad).status_code == 422
    assert client.get("/flags").json()["shop"] is True  # none of that changed anything


def test_a_wrong_key_on_flags_is_401_not_a_visitor(client: httpx.Client) -> None:
    assert client.get("/flags", headers={"X-API-Key": "key-user-999999"}).status_code == 401


@pytest.mark.catches_unenforced_flag
def test_with_the_shop_off_products_cant_be_bought_but_seats_can(
    own_app: TestClient, client: httpx.Client, user: str
) -> None:
    seat, shirt = seat_and_merch(client)
    me = {"X-API-Key": user}
    set_flag(own_app, "shop", False)
    assert own_app.get("/flags", headers=me).json()["shop"] is False

    product_order = {"seat_ids": [], "products": [{"product_id": shirt, "quantity": 1}]}
    refused = own_app.post("/orders", headers=me, json=product_order)
    assert refused.status_code == 403
    assert "Buying products" in refused.json()["detail"]
    # Refused in memory: the only query is the key lookup.
    assert refused.headers["X-DB-Queries"] == "1"
    assert own_app.post("/quote", headers=me, json=product_order).status_code == 403

    seats_only = own_app.post("/orders", headers=me, json={"seat_ids": [seat]})
    assert seats_only.status_code == 201, seats_only.text


@pytest.mark.catches_unenforced_flag
def test_with_promo_codes_off_a_code_is_refused(
    own_app: TestClient, client: httpx.Client, user: str
) -> None:
    seat, _ = seat_and_merch(client)
    set_flag(own_app, "promo_codes", False)
    order = own_app.post(
        "/orders", headers={"X-API-Key": user}, json={"seat_ids": [seat], "promo_code": "ANY"}
    )
    assert order.status_code == 403
    assert "promo codes" in order.json()["detail"]


def test_a_rollout_is_on_for_exactly_the_buyers_in_it(
    own_app: TestClient, users: Any, engine: Engine
) -> None:
    keys = [users.key() for _ in range(20)]
    set_flag(own_app, "shop", True, 50)
    for key in keys:
        expected = bucket("shop", user_id(engine, key)) < 50
        answers = {
            own_app.get("/flags", headers={"X-API-Key": key}).json()["shop"] for _ in range(3)
        }
        assert answers == {expected}, key  # the right answer, every time
    assert own_app.get("/flags").json()["shop"] is False  # visitors wait for 100%


def test_another_process_sees_a_change_within_its_refresh(
    settings: Settings, own_app: TestClient
) -> None:
    other = create_app(settings.with_overrides(flags_refresh_seconds=0.2))
    with TestClient(other) as second:
        assert second.get("/flags").json()["shop"] is True
        set_flag(own_app, "shop", False)  # changed through the first process
        deadline = time.monotonic() + 3
        while second.get("/flags").json()["shop"] and time.monotonic() < deadline:
            time.sleep(0.1)
        assert second.get("/flags").json()["shop"] is False


def test_every_flag_change_is_recorded_with_who_and_what(
    own_app: TestClient, engine: Engine
) -> None:
    # Pentest BP-11: a flag change that switches off the shop for everyone
    # left no record of who made it.
    set_flag(own_app, "shop", True, 30)
    set_flag(own_app, "shop", False)
    log = own_app.get("/admin/support-audit", headers=ADMIN, params={"limit": 2}).json()["items"]
    assert [(e["action"], e["target"], e["note"], e["actor_name"]) for e in log] == [
        ("flag_change", "shop", "on for 30% to off", "Admin"),
        ("flag_change", "shop", "on for 100% to on for 30%", "Admin"),
    ]


def test_a_refused_flag_change_changes_nothing_and_records_nothing(
    own_app: TestClient, user: str
) -> None:
    before = own_app.get("/admin/support-audit", headers=ADMIN, params={"limit": 1}).json()
    body = {"enabled": False, "rollout_percent": 100}
    assert (
        own_app.put("/admin/flags/shop", headers={"X-API-Key": user}, json=body).status_code == 403
    )
    assert own_app.get("/flags").json()["shop"] is True
    assert own_app.get("/admin/support-audit", headers=ADMIN, params={"limit": 1}).json() == before


def test_a_refresh_of_zero_loads_the_flags_once_and_never_polls(engine: Engine) -> None:
    """FLAGS_REFRESH_SECONDS=0 turns refreshing off; it must not mean "as fast as possible".

    With `interval >= 0` a refresh thread would start and reload the flags from the
    database in a tight loop. Test impact analysis found that nothing caught it.
    """
    store = feature_flags.Flags(engine, 0)
    loads = 0
    real_load = store.load

    def counted() -> None:
        nonlocal loads
        loads += 1
        real_load()

    store.load = counted  # type: ignore[method-assign]
    store.start()
    try:
        time.sleep(0.3)
        assert loads == 1
        assert store.get("shop").name == "shop"  # the one load worked
    finally:
        store.stop()
