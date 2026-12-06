"""Sign-up with email confirmation (pentest BP-13).

/auth/signup answers the same whether or not the email has an account. The
difference goes to the inbox: a confirmation link for a new address, or a note
that the account exists. A real SMTP server (aiosmtpd) records what's sent.
"""

from __future__ import annotations

import itertools
import re
import time
from collections.abc import Iterator
from email.message import Message
from typing import Any

import httpx
import pytest
from sqlalchemy import Engine, text

from app.mail import Sender
from app.seed import DEMO_PASSWORD
from tests.api.test_email import Inbox, _free_port, body, drain, smtp_server

GOOD = "correct horse battery staple"
TAKEN = "user9@example.test"  # a seeded buyer
_n = itertools.count(1)


def new_email() -> str:
    return f"signup{next(_n)}.{time.monotonic_ns()}@example.test"


@pytest.fixture
def mail(engine: Engine) -> Iterator[tuple[Sender, Inbox]]:
    port = _free_port()
    controller, inbox = smtp_server(port)
    yield (
        Sender(engine, "127.0.0.1", port, confirm_url="https://book.test/confirm#token={token}"),
        inbox,
    )
    controller.stop()


def sign_up(client: httpx.Client, email: str, password: str = GOOD) -> httpx.Response:
    return client.post(
        "/auth/signup", json={"email": email, "password": password, "name": "New Buyer"}
    )


def only_email(inbox: Inbox, address: str) -> Message:
    received = inbox.to(address)
    assert len(received) == 1, [m["Subject"] for m in received]
    return received[0]


def token_in(message: Message) -> str:
    found = re.search(r"#token=([A-Za-z0-9_-]+)", body(message))
    assert found, body(message)
    return found.group(1)


def confirm(client: httpx.Client, token: str) -> httpx.Response:
    return client.post("/auth/signup/confirm", json={"token": token})


def login(client: httpx.Client, email: str, password: str) -> httpx.Response:
    return client.post("/auth/login", json={"email": email, "password": password})


def test_a_new_email_gets_a_link_that_makes_the_account(
    client: httpx.Client, mail: tuple[Sender, Inbox]
) -> None:
    sender, inbox = mail
    email = new_email()
    started = sign_up(client, email)
    assert started.status_code == 202, started.text
    assert login(client, email, GOOD).status_code == 401, "no account until the link is used"

    drain(sender)
    message = only_email(inbox, email)
    assert message["Subject"] == "Confirm your email to finish signing up"
    token = token_in(message)
    assert token in body(message).split("paste this code instead:")[1], "the app's code"

    confirmed = confirm(client, token)
    assert confirmed.status_code == 201, confirmed.text
    session: dict[str, Any] = confirmed.json()
    assert session["user"]["email"] == email and session["user"]["name"] == "New Buyer"
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {session['token']}"})
    assert me.status_code == 200
    assert login(client, email, GOOD).status_code == 200


def test_a_taken_email_gets_the_same_answer_and_a_note_instead(
    client: httpx.Client, mail: tuple[Sender, Inbox]
) -> None:
    sender, inbox = mail
    free = sign_up(client, new_email())
    taken = sign_up(client, TAKEN)
    assert (taken.status_code, taken.json()) == (free.status_code, free.json())

    drain(sender)
    note = only_email(inbox, TAKEN)
    assert note["Subject"] == "You already have an account"
    assert "token" not in body(note) and "http" not in body(note), (
        "no link to make a second account"
    )
    assert login(client, TAKEN, DEMO_PASSWORD).status_code == 200, "the account is unchanged"
    assert login(client, TAKEN, GOOD).status_code == 401


def test_a_link_works_once(client: httpx.Client, mail: tuple[Sender, Inbox]) -> None:
    sender, inbox = mail
    email = new_email()
    sign_up(client, email)
    drain(sender)
    token = token_in(only_email(inbox, email))
    assert confirm(client, token).status_code == 201
    again = confirm(client, token)
    assert again.status_code == 400
    assert "Sign up again" in again.json()["detail"]


def test_a_wrong_or_expired_link_is_refused(
    client: httpx.Client, engine: Engine, mail: tuple[Sender, Inbox]
) -> None:
    sender, inbox = mail
    assert confirm(client, "x" * 43).status_code == 400

    email = new_email()
    sign_up(client, email)
    drain(sender)
    token = token_in(only_email(inbox, email))
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE signups SET expires_at = now() - interval '1 minute' WHERE email = :e"),
            {"e": email},
        )
    assert confirm(client, token).status_code == 400
    assert login(client, email, GOOD).status_code == 401


def test_the_token_is_kept_only_as_a_hash_once_mailed(
    client: httpx.Client, engine: Engine, mail: tuple[Sender, Inbox]
) -> None:
    sender, _ = mail
    email = new_email()
    sign_up(client, email)
    drain(sender)
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT token, token_hash, sent_at FROM signups WHERE email = :e"), {"e": email}
        ).one()
    assert row.token is None and len(row.token_hash) == 64 and row.sent_at is not None


def test_two_sign_ups_for_one_email_make_one_account(
    client: httpx.Client, mail: tuple[Sender, Inbox]
) -> None:
    sender, inbox = mail
    email = new_email()
    sign_up(client, email)
    sign_up(client, email)
    drain(sender)
    first, second = (token_in(m) for m in inbox.to(email))
    assert confirm(client, first).status_code == 201
    late = confirm(client, second)
    assert late.status_code == 409
    assert "Sign in instead" in late.json()["detail"]


def test_password_rules_still_apply(client: httpx.Client) -> None:
    refused = sign_up(client, new_email(), password="short")
    assert refused.status_code == 400
