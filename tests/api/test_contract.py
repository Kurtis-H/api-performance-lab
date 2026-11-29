"""Contract tests and fuzzing generated from the OpenAPI spec with Schemathesis.

Schemathesis builds requests from the spec (valid ones and deliberately broken
ones) and checks that every response matches what the spec promises: status
codes, content types and body schemas, and never a 5xx.
"""

from __future__ import annotations

import itertools

import pytest
import schemathesis
from hypothesis import HealthCheck, settings
from schemathesis.specs.openapi.checks import positive_data_acceptance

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
PASSWORD_RULES = {"/auth/register", "/auth/password"}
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


# Spread generated requests over many keys so the rate limiter doesn't turn
# most of them into 429s. The users fixture skips 60-99 (see conftest.py).
_user_keys = itertools.cycle([user_key(n) for n in range(60, 100)])
# Not ADMIN_KEY: the new_event fixture and the layout tests lean on it, and
# fuzzing every admin route with it as well can push it past the rate limit.
_admin_keys = itertools.cycle(EXTRA_ADMIN_KEYS)
_support_keys = itertools.cycle(SUPPORT_KEYS[1:])


@schema.parametrize()
@settings(
    max_examples=40,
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
    else:
        case.call_and_validate(headers={"X-API-Key": key})
