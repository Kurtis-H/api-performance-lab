"""Signing in with an email and password: what an interviewer asks about a login.

Each test is one case from docs/testing-login.md. Tests that change a limit or
a clock run their own app, so the shared server keeps the defaults.
"""

from __future__ import annotations

import hashlib
import itertools
import statistics
import time
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.config import Settings
from app.db import make_engine
from app.main import create_app
from app.seed import DEMO_PASSWORD, SUPPORT_EMAIL, user_key

_n = itertools.count(1)
GOOD = "correct horse battery staple"
LOGIN_FAILED = "Email or password is incorrect"


def new_email() -> str:
    return f"buyer{next(_n)}.{time.monotonic_ns()}@example.test"


_db: Engine | None = None


def emailed_token(email: str) -> str | None:
    """The token in the newest sign-up email to this address, or None if that
    email was the "you already have an account" note. Read from the outbox row:
    the tests run without a mail server, so it's still there."""
    global _db
    _db = _db or make_engine(Settings.from_env().database_url)
    with _db.connect() as conn:
        return conn.execute(
            text(
                "SELECT token FROM signups WHERE email = lower(trim(:e)) ORDER BY id DESC LIMIT 1"
            ),
            {"e": email},
        ).scalar_one_or_none()


def register(api: httpx.Client | TestClient, email: str | None = None, **body: Any) -> Any:
    """Sign up as a buyer does: /auth/signup, then the emailed token. Returns the
    confirmation's response (201 and a session), or the sign-up's if it didn't
    send a link: a refused one, or the 202 for an email that has an account."""
    email = email or new_email()
    started = api.post(
        "/auth/signup", json={"email": email, "password": GOOD, "name": "Test Buyer", **body}
    )
    token = emailed_token(email) if started.status_code == 202 else None
    if token is None:
        return started
    return api.post("/auth/signup/confirm", json={"token": token})


def login(api: httpx.Client | TestClient, email: str, password: str = GOOD) -> Any:
    return api.post("/auth/login", json={"email": email, "password": password})


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def own_app(settings: Settings, engine: Engine) -> Iterator[Any]:
    """An app of its own, with overridden settings."""
    clients: list[TestClient] = []

    def make(**overrides: Any) -> TestClient:
        c = TestClient(create_app(settings.with_overrides(**overrides)))
        c.__enter__()
        clients.append(c)
        return c

    yield make
    for c in clients:
        c.__exit__(None, None, None)


# ------------------------------------------------------------- happy paths


def test_sign_up_signs_you_in(client: httpx.Client) -> None:
    created = register(client)
    assert created.status_code == 201, created.text
    body = created.json()
    me = client.get("/auth/me", headers=bearer(body["token"]))
    assert me.status_code == 200
    assert me.json() == body["user"]
    assert body["user"]["name"] == "Test Buyer" and body["user"]["is_support"] is False


def test_sign_in_with_the_seeded_demo_account(client: httpx.Client) -> None:
    signed_in = login(client, "user7@example.test", DEMO_PASSWORD)
    assert signed_in.status_code == 200, signed_in.text
    body = signed_in.json()
    assert body["user"]["email"] == "user7@example.test"
    assert len(body["token"]) >= 40  # 32 random bytes
    # The session works everywhere a key did: the buyer's own orders.
    assert client.get("/orders", headers=bearer(body["token"])).status_code == 200


def test_email_ignores_case_and_spaces(client: httpx.Client) -> None:
    email = new_email()
    assert register(client, "  " + email.upper() + " ").status_code == 201
    assert login(client, email).status_code == 200
    assert login(client, email.title()).status_code == 200
    # ...and the account was stored once, in lower case: signing up again in
    # another case sends the "already has an account" note, not a link.
    assert register(client, email.capitalize()).status_code == 202
    assert emailed_token(email) is None


def test_a_session_lasts_its_configured_time(client: httpx.Client) -> None:
    body = register(client).json()
    from datetime import UTC, datetime

    left = datetime.fromisoformat(body["expires_at"]) - datetime.now(UTC)
    assert 11.9 * 3600 < left.total_seconds() <= 12 * 3600


def test_passwords_keep_spaces_and_any_characters(client: httpx.Client) -> None:
    email = new_email()
    password = "  été 🎟️ ticket été  "
    assert register(client, email, password=password).status_code == 201
    assert login(client, email, password).status_code == 200
    assert login(client, email, password.strip()).status_code == 401  # spaces count


def test_two_sessions_are_independent(client: httpx.Client) -> None:
    email = new_email()
    first = register(client, email).json()["token"]
    second = login(client, email).json()["token"]
    assert first != second
    assert client.post("/auth/logout", headers=bearer(first)).status_code == 204
    assert client.get("/auth/me", headers=bearer(first)).status_code == 401
    assert client.get("/auth/me", headers=bearer(second)).status_code == 200


def test_support_staff_sign_in_and_reach_the_console_but_not_admin(client: httpx.Client) -> None:
    token = login(client, SUPPORT_EMAIL, DEMO_PASSWORD).json()["token"]
    assert client.get("/auth/me", headers=bearer(token)).json()["is_support"] is True
    assert client.get("/support/buyers/2", headers=bearer(token)).status_code == 200
    assert client.get("/admin/support-audit", headers=bearer(token)).status_code == 403


def test_api_keys_still_work_for_test_tools(client: httpx.Client) -> None:
    assert client.get("/auth/me", headers={"X-API-Key": user_key(3)}).status_code == 200


# --------------------------------------------------------- unhappy paths


@pytest.mark.catches_login_enumeration
def test_a_wrong_email_and_a_wrong_password_look_the_same(client: httpx.Client) -> None:
    email = new_email()
    register(client, email)
    wrong_password = login(client, email, "not the password at all")
    no_account = login(client, new_email())
    assert wrong_password.status_code == no_account.status_code == 401
    assert wrong_password.json() == no_account.json() == {"detail": LOGIN_FAILED}


@pytest.mark.catches_login_enumeration
def test_a_wrong_email_takes_as_long_as_a_wrong_password(client: httpx.Client) -> None:
    # An unknown email still has a password hash checked, so timing doesn't
    # tell who has an account. Medians of 7, and a wide margin for CI noise:
    # without the dummy check, an unknown email answers about 4x faster
    # (6 ms against 24 ms); with it, the medians are within 1 ms.
    email = new_email()
    register(client, email)

    def median_ms(target: str) -> float:
        times = []
        for _ in range(7):
            started = time.perf_counter()
            login(client, target, "not the password at all")
            times.append((time.perf_counter() - started) * 1000)
        return statistics.median(times)

    known, unknown = median_ms(email), median_ms(new_email())
    assert unknown > known * 0.4, (known, unknown)


@pytest.mark.parametrize(
    ("password", "why"),
    [
        ("short pass1", "Use at least 12 characters"),  # 11
        ("x" * 129, "Use at most 128 characters"),
        ("Password1234", "That password is too common; choose another"),
    ],
)
def test_weak_passwords_are_refused_with_the_reason(
    client: httpx.Client, password: str, why: str
) -> None:
    refused = register(client, password=password)
    assert refused.status_code == 400
    assert refused.json() == {"detail": why}


def test_the_email_itself_is_not_a_password(client: httpx.Client) -> None:
    email = new_email()
    refused = register(client, email, password=email.upper())
    assert refused.json() == {"detail": "Don't use your email address as your password"}


def test_length_limits_are_inclusive(client: httpx.Client) -> None:
    assert register(client, password="twelve chars").status_code == 201  # exactly 12
    assert register(client, password="y" * 128).status_code == 201


@pytest.mark.parametrize(
    "body",
    [
        {"email": "user1@example.test"},
        {"password": DEMO_PASSWORD},
        {"email": "user1@example.test", "password": ""},
        {"email": "user1@example.test", "password": DEMO_PASSWORD, "is_admin": True},
        {"email": "user1@example.test", "password": "p" * 1001},
    ],
)
def test_malformed_sign_ins_are_rejected_before_any_check(
    client: httpx.Client, body: dict[str, Any]
) -> None:
    assert client.post("/auth/login", json=body).status_code == 422


@pytest.mark.parametrize("email", ["' OR '1'='1", "user1@example.test'--", "%", "*"])
def test_injection_in_the_email_is_just_a_wrong_email(client: httpx.Client, email: str) -> None:
    answer = login(client, email, DEMO_PASSWORD)
    assert answer.status_code == 401
    assert answer.json() == {"detail": LOGIN_FAILED}


@pytest.mark.parametrize("email", ["user1@example.test\x00", "\x00", "a@b.\x00", "a\n@b.test"])
def test_control_characters_in_an_email_are_rejected_not_a_crash(
    client: httpx.Client, email: str
) -> None:
    # Found by the contract fuzzing: Postgres can't store a NUL byte, so this was a 500.
    assert login(client, email, DEMO_PASSWORD).status_code == 422
    assert register(client, email).status_code == 422


def test_an_email_can_only_be_registered_once(client: httpx.Client) -> None:
    email = new_email()
    assert register(client, email).status_code == 201
    again = register(client, email, password="a different password")
    # The same answer as a new email (BP-13); the inbox gets a note, not a link.
    assert again.status_code == 202 and emailed_token(email) is None
    # The first account's password still works; the second didn't overwrite it.
    assert login(client, email).status_code == 200
    assert login(client, email, "a different password").status_code == 401


def test_a_taken_email_and_a_new_one_get_the_same_answer(client: httpx.Client) -> None:
    """Pentest BP-13: sign-up doesn't say which emails have accounts."""
    taken = new_email()
    assert register(client, taken).status_code == 201
    answers = [
        client.post("/auth/signup", json={"email": e, "password": GOOD, "name": "Probe"})
        for e in (taken, new_email())
    ]
    assert [a.status_code for a in answers] == [202, 202]
    assert answers[0].json() == answers[1].json()
    assert answers[0].headers.get("content-length") == answers[1].headers.get("content-length")


def test_the_old_sign_up_endpoint_is_gone(client: httpx.Client) -> None:
    gone = client.post(
        "/auth/register", json={"email": new_email(), "password": GOOD, "name": "Old App"}
    )
    assert gone.status_code in (404, 405)


def test_a_made_up_or_missing_token_is_401(client: httpx.Client) -> None:
    assert client.get("/auth/me", headers=bearer("made-up")).status_code == 401
    assert client.get("/auth/me").status_code == 401
    assert client.post("/auth/logout").status_code == 401
    assert client.post("/auth/logout", headers=bearer("made-up")).status_code == 401


# --------------------------------------------------------- ending sessions


@pytest.mark.catches_session_survives_logout
def test_signing_out_ends_the_session_on_the_server(client: httpx.Client) -> None:
    token = register(client).json()["token"]
    assert client.post("/auth/logout", headers=bearer(token)).status_code == 204
    # A copy of the token (a shared computer, a log) no longer works.
    after = client.get("/orders", headers=bearer(token))
    assert after.status_code == 401
    assert after.json() == {"detail": "Your session has ended. Please sign in again."}
    assert client.post("/auth/logout", headers=bearer(token)).status_code == 204  # idempotent


def test_a_session_ends_when_it_expires(own_app: Any) -> None:
    api = own_app(session_hours=1 / 3600)  # one second
    token = register(api).json()["token"]
    assert api.get("/auth/me", headers=bearer(token)).status_code == 200
    time.sleep(1.5)
    assert api.get("/auth/me", headers=bearer(token)).status_code == 401


def test_changing_the_password_ends_every_other_session(client: httpx.Client) -> None:
    email = new_email()
    here = register(client, email).json()["token"]
    elsewhere = login(client, email).json()["token"]
    changed = client.post(
        "/auth/password",
        headers=bearer(here),
        json={"current_password": GOOD, "new_password": "a brand new passphrase"},
    )
    assert changed.status_code == 204, changed.text
    assert client.get("/auth/me", headers=bearer(here)).status_code == 200
    assert client.get("/auth/me", headers=bearer(elsewhere)).status_code == 401
    assert login(client, email).status_code == 401
    assert login(client, email, "a brand new passphrase").status_code == 200


def test_changing_the_password_needs_the_current_one_and_the_rules(client: httpx.Client) -> None:
    token = register(client).json()["token"]
    wrong = client.post(
        "/auth/password",
        headers=bearer(token),
        json={"current_password": "not it at all", "new_password": "a brand new passphrase"},
    )
    assert wrong.status_code == 403
    weak = client.post(
        "/auth/password",
        headers=bearer(token),
        json={"current_password": GOOD, "new_password": "short"},
    )
    assert weak.status_code == 400
    # A key can't change a password: it needs a signed-in session.
    keyed = client.post(
        "/auth/password",
        headers={"X-API-Key": user_key(4)},
        json={"current_password": GOOD, "new_password": "a brand new passphrase"},
    )
    assert keyed.status_code == 401


# --------------------------------------------------------- brute force


def test_too_many_wrong_passwords_lock_that_account_for_a_while(own_app: Any) -> None:
    api = own_app(login_failures_per_window=3, login_failure_window_seconds=600)
    email, other = new_email(), new_email()
    register(api, email)
    register(api, other)
    codes = [login(api, email, f"guess number {n}").status_code for n in range(3)]
    assert codes == [401, 401, 401]
    locked = login(api, email)  # even the right password
    assert locked.status_code == 429
    assert int(locked.headers["Retry-After"]) > 0
    # ...and it doesn't confirm a right guess, or lock anyone else out.
    assert locked.json()["detail"] == "Too many failed sign-ins; try again later"
    assert login(api, other).status_code == 200


@pytest.fixture
def from_addresses(settings: Settings) -> Iterator[Any]:
    """One app, and clients for it that connect from different addresses."""
    entered: list[TestClient] = []

    def make(**overrides: Any) -> Any:
        app = create_app(settings.with_overrides(**overrides))
        first = TestClient(app, client=("10.0.0.1", 50000))
        first.__enter__()  # runs the app's startup once
        entered.append(first)

        def at(address: str) -> TestClient:
            return first if address == "10.0.0.1" else TestClient(app, client=(address, 50000))

        return at

    yield make
    for c in entered:
        c.__exit__(None, None, None)


def test_an_attacker_cant_lock_the_owner_out(from_addresses: Any) -> None:
    # Pentest BP-12: the lock used to count per account only, so anyone could
    # lock an owner out with a few wrong guesses. Now it's per account and
    # address: the attacker is locked out, the owner isn't.
    at = from_addresses(login_failures_per_window=3, login_failure_window_seconds=600)
    attacker, owner = at("10.0.0.1"), at("10.0.0.2")
    email = new_email()
    register(owner, email)
    assert [login(attacker, email, f"guess {n}").status_code for n in range(4)] == [
        401,
        401,
        401,
        429,
    ]
    assert login(owner, email).status_code == 200
    assert login(attacker, email).status_code == 429  # still locked, even with the right one


def test_guessing_spread_over_many_addresses_is_still_stopped(from_addresses: Any) -> None:
    # The ceiling per account across addresses. A botnet big enough to reach it
    # locks the owner out too: the trade-off the ceiling is set high (100 an
    # hour) to make expensive.
    at = from_addresses(account_failures_per_hour=4)
    email = new_email()
    register(at("10.0.1.99"), email)
    codes = [login(at(f"10.0.1.{n}"), email, f"guess {n}").status_code for n in range(6)]
    assert codes == [401, 401, 401, 401, 429, 429]


def test_a_wrong_current_password_counts_as_a_guess(own_app: Any) -> None:
    api = own_app(login_failures_per_window=2, login_failure_window_seconds=600)
    token = register(api).json()["token"]
    change = {"current_password": "not it at all", "new_password": "a brand new passphrase"}
    codes = [
        api.post("/auth/password", headers=bearer(token), json=change).status_code for _ in range(3)
    ]
    assert codes == [403, 403, 429]


def test_unknown_emails_are_throttled_too(own_app: Any) -> None:
    # Otherwise the lock itself would tell which emails have accounts.
    api = own_app(login_failures_per_window=2, login_failure_window_seconds=600)
    ghost = new_email()
    codes = [login(api, ghost, "anything goes here").status_code for _ in range(3)]
    assert codes == [401, 401, 429]


def test_one_address_trying_many_accounts_is_throttled(own_app: Any) -> None:
    # Password spraying: one guess at each of many accounts.
    api = own_app(auth_failures_per_minute=4)
    codes = [login(api, new_email(), "Summer2026!!").status_code for _ in range(6)]
    assert codes[:4] == [401] * 4 and codes[4:] == [429, 429]


def test_one_address_can_only_make_so_many_accounts(own_app: Any) -> None:
    api = own_app(signups_per_hour=2)
    codes = [register(api).status_code for _ in range(3)]
    assert codes == [201, 201, 429]


# --------------------------------------------------------- what's stored


def test_only_hashes_are_stored(client: httpx.Client, engine: Engine) -> None:
    email = new_email()
    token = register(client, email).json()["token"]
    with engine.connect() as conn:
        stored = conn.execute(
            text("SELECT password_hash FROM users WHERE email = :e"), {"e": email}
        ).scalar_one()
        sessions = (
            conn.execute(
                text(
                    "SELECT s.token_hash FROM auth_sessions s JOIN users u ON u.id = s.user_id "
                    "WHERE u.email = :e"
                ),
                {"e": email},
            )
            .scalars()
            .all()
        )
    assert stored.startswith("$argon2id$") and GOOD not in stored
    assert sessions == [hashlib.sha256(token.encode()).hexdigest()]


def test_an_old_cheaper_hash_is_upgraded_at_sign_in(own_app: Any, engine: Engine) -> None:
    email = new_email()
    cheap = own_app(password_hash_time_cost=1)
    register(cheap, email)
    stronger = own_app(password_hash_time_cost=3)
    assert login(stronger, email).status_code == 200
    with engine.connect() as conn:
        stored = conn.execute(
            text("SELECT password_hash FROM users WHERE email = :e"), {"e": email}
        ).scalar_one()
    assert ",t=3," in stored


def test_nothing_about_a_session_is_cached(client: httpx.Client) -> None:
    signed_in = login(client, "user8@example.test", DEMO_PASSWORD)
    assert signed_in.headers["Cache-Control"] == "no-store"
    me = client.get("/auth/me", headers=bearer(signed_in.json()["token"]))
    assert me.headers["Cache-Control"] == "no-store"
    assert "password" not in me.text and "hash" not in me.text


def test_ended_sessions_are_deleted_at_the_next_sign_in(
    client: httpx.Client, engine: Engine
) -> None:
    # Pentest-scan B2: every sign-in used to leave a row forever.
    email = new_email()
    first = register(client, email).json()["token"]
    client.post("/auth/logout", headers=bearer(first))
    for _ in range(3):
        client.post("/auth/logout", headers=bearer(login(client, email).json()["token"]))
    login(client, email)
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT count(*) FROM auth_sessions s JOIN users u ON u.id = s.user_id "
                "WHERE u.email = :e"
            ),
            {"e": email},
        ).scalar_one()
    assert rows == 1  # only the live one


def test_a_refused_password_doesnt_use_up_a_sign_up(own_app: Any) -> None:
    # Pentest-scan B4. A taken email still counts (BP-13).
    api = own_app(signups_per_hour=2)
    codes = [register(api, password="too short").status_code for _ in range(5)]
    assert codes == [400] * 5
    taken = new_email()
    assert register(api, taken).status_code == 201
    assert register(api, taken).status_code == 202  # the note; it still counts
    assert register(api).status_code == 429


@pytest.mark.parametrize("name", ["Ada\nLovelace", "Ada Lovelace", "Ada\u0085Lovelace", "Ada\x7f"])
def test_a_name_has_no_line_breaks_or_control_characters(client: httpx.Client, name: str) -> None:
    """The support console shows buyers' names: no line can be forged into one (pentest BP-15)."""
    assert register(client, name=name).status_code == 422
