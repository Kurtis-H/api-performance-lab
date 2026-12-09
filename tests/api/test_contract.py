"""Contract tests and fuzzing generated from the OpenAPI spec with Schemathesis.

Schemathesis builds requests from the spec (valid ones and deliberately broken
ones) and checks that every response matches what the spec promises: status
codes, content types and body schemas, and never a 5xx.
"""

from __future__ import annotations

import itertools
import os
from collections.abc import Iterator

import httpx
import pytest
import schemathesis
from hypothesis import HealthCheck, settings
from schemathesis.specs.openapi.checks import positive_data_acceptance

from app import payments
from app.seed import user_key
from tests.api.conftest import EXTRA_ADMIN_KEYS, SUPPORT_KEYS


@pytest.fixture(scope="session")
def api_schema(base_url: str):
    return schemathesis.openapi.from_url(f"{base_url}/openapi.json")


schema = schemathesis.pytest.from_fixture("api_schema")


@schemathesis.hook
def filter_query(ctx, query) -> bool:
    # Skip requests that add query parameters the spec never declared. Like most
    # APIs, this one ignores unknown query parameters rather than rejecting them.
    if not query:
        return True
    declared = {param.name for param in ctx.operation.query}
    return set(query) <= declared


# A new password must also not be a common one or the email address. The spec
# states the length rule but can't list every common password, and Schemathesis
# tries "000000000000" first. So on these two operations a 400 is fine when it
# names a password rule (its fuzzed bad bodies trip the length rule too). The
# rules themselves are tested in test_auth.py.
PASSWORD_RULES = {"/auth/signup", "/auth/password"}
RULE_MESSAGES = {
    "Use at least 12 characters",
    "Use at most 128 characters",
    "That password is too common; choose another",
    "Don't use your email address as your password",
}


@schemathesis.check
def password_rejections_name_a_rule(ctx, response, case) -> None:
    # A body that isn't JSON at all gets FastAPI's own 400; that's fine too.
    if case.path in PASSWORD_RULES and response.status_code == 400 and isinstance(case.body, dict):
        assert response.json().get("detail") in RULE_MESSAGES, response.text


# A well-formed sign-up token that was never issued is refused, and the 400
# must say the link is no good, nothing more. Real links are tested in
# test_signup.py.
CONFIRM = "/auth/signup/confirm"


@schemathesis.check
def unknown_tokens_get_the_bad_link_answer(ctx, response, case) -> None:
    if case.path == CONFIRM and response.status_code == 400 and isinstance(case.body, dict):
        assert "That sign-up link is wrong, used or expired" in response.json()["detail"]


# Spread generated requests over many keys so the rate limiter doesn't turn
# most of them into 429s. The users fixture skips 60-99 (see conftest.py).
_user_keys = itertools.cycle([user_key(n) for n in range(60, 100)])
# Not ADMIN_KEY: the new_event fixture and the layout tests lean on it, and
# fuzzing every admin route with it as well can push it past the rate limit.
_admin_keys = itertools.cycle(EXTRA_ADMIN_KEYS)
_support_keys = itertools.cycle(SUPPORT_KEYS[1:])


@schema.parametrize()
@settings(
    max_examples=int(os.environ.get("FUZZ_EXAMPLES", "40")),
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
)
def test_api_matches_its_contract(case) -> None:
    if case.path.startswith("/admin"):
        key = next(_admin_keys)
    elif case.path.startswith("/support"):
        key = next(_support_keys)
    else:
        key = next(_user_keys)
    if case.path in PASSWORD_RULES:
        case.call_and_validate(
            headers={"X-API-Key": key},
            excluded_checks=[positive_data_acceptance],
            additional_checks=[password_rejections_name_a_rule],
        )
    elif case.path == CONFIRM:
        case.call_and_validate(
            headers={"X-API-Key": key},
            excluded_checks=[positive_data_acceptance],
            additional_checks=[unknown_tokens_get_the_bad_link_answer],
        )
    else:
        case.call_and_validate(headers={"X-API-Key": key})


# Card checkout is off on the shared server, as it is on a fresh API, so the
# run above never reaches the card and address checks. This one fuzzes orders
# with it on. A schema-valid card can still be refused (the schema can't
# express the Luhn check or the test-card list), so a 400 is fine when it
# says why, as the password rules are, and no response may repeat the number.
CHECKOUT_MESSAGES = {
    "Add a card to pay with.",
    "Enter the card number: 12 to 19 digits.",
    "That card number isn't valid. Check it and try again.",
    payments.TEST_CARDS_ONLY,
    "That card has expired. Check the expiry date.",
    "Check the expiry year.",
    "Enter the 3-digit security code.",
    "Enter the 4-digit security code.",
    "Enter a two-letter US state code, such as UT.",
    "Enter a ZIP code: 12345 or 12345-6789.",
    "Add a shipping address for the merch.",
    "Only merch is shipped: leave out the shipping address for this order.",
}


@schemathesis.check
def checkout_rejections_say_why(ctx, response, case) -> None:
    # Registered checks run on every operation: this one is about orders only.
    is_order = case.method == "POST" and case.path == "/orders"
    if is_order and response.status_code == 400 and isinstance(case.body, dict):
        assert response.json().get("detail") in CHECKOUT_MESSAGES, response.text


@schemathesis.check
def card_numbers_are_never_echoed(ctx, response, case) -> None:
    body = case.body if isinstance(case.body, dict) else {}
    payment = body.get("payment")
    number = payment.get("number") if isinstance(payment, dict) else None
    if isinstance(number, str):
        digits = payments.normalize(number)
        if len(digits) >= 8:
            assert digits not in response.text and number not in response.text, response.text


@pytest.fixture
def card_checkout_on(client: httpx.Client) -> Iterator[None]:
    def set_to(on: bool) -> None:
        client.put(
            "/admin/flags/card_checkout",
            headers={"X-API-Key": next(_admin_keys)},
            json={"enabled": on, "rollout_percent": 100},
        ).raise_for_status()

    set_to(True)
    try:
        yield
    finally:
        set_to(False)


@schema.include(path="/orders", method="POST").parametrize()
@settings(
    max_examples=60,
    deadline=None,
    suppress_health_check=[
        HealthCheck.too_slow,
        HealthCheck.filter_too_much,
        HealthCheck.function_scoped_fixture,
    ],
)
def test_orders_match_their_contract_with_card_checkout_on(case, card_checkout_on) -> None:
    case.call_and_validate(
        headers={"X-API-Key": next(_user_keys)},
        excluded_checks=[positive_data_acceptance],
        additional_checks=[checkout_rejections_say_why, card_numbers_are_never_echoed],
    )
