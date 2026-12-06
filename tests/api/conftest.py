"""Fixtures for API tests: a seeded Postgres database and a live server.

The server runs in a background thread with uvicorn, so tests talk to it over
real HTTP. That matters for the concurrency and stampede tests, which need
requests to actually overlap.

Which problems are switched on comes from PERF_BUGS, same as the app.
"""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime

import httpx
import pytest
import uvicorn
from sqlalchemy import Engine, text

from app.config import Settings
from app.db import init_db, make_engine
from app.keys import hash_key
from app.main import create_app
from app.seed import ADMIN_KEY, reset, seed, user_key

SEED_EVENTS = 20
SEED_SEATS = 50
SEED_USERS = 400
EXTRA_ADMIN_KEYS = [f"key-admin-{n}" for n in range(2, 7)]
# The shop tests set up many products and codes; their own admins keep them
# clear of the rate limit the other tests' admins share.
SHOP_ADMIN_KEYS = [f"key-admin-{n}" for n in range(7, 13)]
# The support tests read the audit log often; their admin keeps clear too.
AUDIT_ADMIN_KEY = "key-admin-13"
# The cancellation tests set up their own events, products and codes.
CANCEL_ADMIN_KEY = "key-admin-14"
# Support staff: one for the support tests, the rest for the fuzzer.
SUPPORT_KEYS = [f"key-support-{n}" for n in range(1, 7)]
# The authorization matrix calls every route as every role; its own staff keep
# clear of the other tests' rate limits.
AUTHZ_ADMIN_KEY = "key-admin-15"
AUTHZ_SUPPORT_KEY = "key-support-7"


class _Users:
    """Hands out user API keys so tests don't share a rate-limit bucket.

    Users 1-59, then 151-249, then 261-399 are handed out here. 60-99 are reserved for
    the contract tests, whose fuzzed promo codes and sign-ins count against
    their buyers' limits; 100-150 for the concurrency test, which needs 50
    buyers of its own; and 250-260 for tests that name their buyer (their own
    app, their own rate limits).
    """

    def __init__(self) -> None:
        self._next = 1
        self._lock = threading.Lock()

    def key(self) -> str:
        with self._lock:
            n = self._next
            self._next += 1
        if n >= 60:
            n += 91  # skip the contract tests' and the concurrency test's buyers
        if n >= 250:
            n += 11  # skip the named buyers, 250-260
        if n >= SEED_USERS:
            raise RuntimeError("Ran out of test users; raise SEED_USERS")
        return user_key(n)


@pytest.fixture(scope="session")
def settings() -> Settings:
    return Settings.from_env().with_overrides(
        rate_limit_per_minute=120,
        payment_delay_ms=50,
        stats_delay_ms=100,
        stats_ttl_seconds=60.0,
        debug_buffer_size=100,
        # Many tests send wrong keys on purpose from the same address; the
        # failed-sign-in throttle has its own test (test_auth_throttle.py).
        auth_failures_per_minute=0,
        # Read the flags once at startup: a flag test that turns the shop off
        # (in its own app) can't reach the shared server and fail other tests.
        flags_refresh_seconds=0,
        # The sign-in tests make many accounts from one address; the sign-up
        # limit has its own test (test_auth.py), with its own app.
        signups_per_hour=0,
        # The webhook tests send to a receiver on localhost, and run the
        # dispatcher themselves, one batch at a time.
        webhook_allow_private=True,
        webhook_interval_seconds=3600,
    )


@pytest.fixture(scope="session")
def engine(settings: Settings) -> Iterator[Engine]:
    eng = make_engine(settings.database_url)
    init_db(
        eng,
        with_seat_index=not settings.has("missing_index"),
        every_start=settings.has("migrations_every_start"),
    )
    reset(eng)
    seed(eng, SEED_EVENTS, SEED_SEATS, SEED_USERS)
    with eng.begin() as conn:
        for key in [
            *EXTRA_ADMIN_KEYS,
            *SHOP_ADMIN_KEYS,
            AUDIT_ADMIN_KEY,
            CANCEL_ADMIN_KEY,
            AUTHZ_ADMIN_KEY,
        ]:
            conn.execute(
                text("INSERT INTO users (name, api_key_hash, is_admin) VALUES ('Admin', :k, true)"),
                {"k": hash_key(key)},
            )
        for n, key in enumerate([*SUPPORT_KEYS, AUTHZ_SUPPORT_KEY], start=1):
            conn.execute(
                text(
                    "INSERT INTO users (name, api_key_hash, is_admin, is_support) "
                    "VALUES (:name, :k, false, true)"
                ),
                {"name": f"Support {n}", "k": hash_key(key)},
            )
    yield eng
    eng.dispose()


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="session")
def base_url(settings: Settings, engine: Engine) -> Iterator[str]:
    app = create_app(settings)
    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 15
    while not server.started:
        if time.monotonic() > deadline or not thread.is_alive():
            raise RuntimeError("Test server did not start")
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=10)


@pytest.fixture(scope="session")
def client(base_url: str) -> Iterator[httpx.Client]:
    with httpx.Client(base_url=base_url, timeout=30) as c:
        yield c


@pytest.fixture(scope="session")
def users() -> _Users:
    return _Users()


@pytest.fixture
def user(users: _Users) -> str:
    """A fresh user's API key."""
    return users.key()


@pytest.fixture
def admin_headers() -> dict[str, str]:
    return {"X-API-Key": ADMIN_KEY}


@pytest.fixture
def new_event(
    client: httpx.Client, admin_headers: dict[str, str]
) -> Callable[..., tuple[int, list[int]]]:
    """Create an event through the admin API. Returns (event id, seat ids)."""

    def make(seats: int = 5, price_cents: int = 4000) -> tuple[int, list[int]]:
        created = client.post(
            "/admin/events",
            headers=admin_headers,
            json={
                "name": "Test event",
                "venue": "Test hall",
                "starts_at": datetime(2027, 6, 1, 19, tzinfo=UTC).isoformat(),
                "seats": seats,
                "price_cents": price_cents,
            },
        )
        assert created.status_code == 201, created.text
        event_id = created.json()["id"]
        page = client.get(f"/events/{event_id}/seats", params={"limit": 100})
        assert page.status_code == 200, page.text
        return event_id, [s["id"] for s in page.json()["items"]]

    return make


def metric(client: httpx.Client, name: str) -> float:
    """Read one unlabelled sample from /metrics."""
    for line in client.get("/metrics").text.splitlines():
        if line.startswith(name + " "):
            return float(line.split()[1])
    raise KeyError(name)


def all_merch(client: httpx.Client, limit: int = 2) -> tuple[list[dict], int]:
    """Every merch item, following the Link header page by page, and how many pages it took."""
    items: list[dict] = []
    params: dict[str, int] = {"limit": limit}
    for pages in range(1, 1000):
        page = client.get("/products", params=params)
        assert page.status_code == 200, page.text
        items += page.json()
        link = page.headers.get("link")
        if not link:
            return items, pages
        next_url = httpx.URL(link.split(";")[0].strip("<>"))
        assert next_url.path == "/products" and 'rel="next"' in link
        params = {k: int(v) for k, v in next_url.params.items()}
    raise AssertionError("never reached the last page")


def merch_item(client: httpx.Client, product_id: int) -> dict:
    """One merch item as GET /products lists it, wherever it falls in the pages."""
    items, _ = all_merch(client, limit=100)
    return next(p for p in items if p["id"] == product_id)
