"""Who may call what: every route, as every role, checked against one policy.

Broken access control is the most common serious API flaw (OWASP API1 and
API5), and it usually arrives with a new endpoint that nobody listed. So the
policy below has to name every route in the OpenAPI spec, and a route added
without a decision about who may call it fails the first test.

Each call is a probe that can't change anything: bodies carry an unknown
field, which every write route refuses with a 422, and ids point at nothing.
An allowed call proves only that auth let it through (not 401 or 403); what
it then does is for the route's own tests.
"""

from __future__ import annotations

import re
from enum import Enum

import httpx
import pytest
from fastapi.routing import APIRoute

from app.config import Settings
from app.main import create_app
from tests.api.conftest import AUTHZ_ADMIN_KEY, AUTHZ_SUPPORT_KEY


class Access(Enum):
    PUBLIC = "anyone"
    SESSION = "a signed-in session (bearer token)"
    BUYER = "any signed-in user"
    OWNER = "the buyer who owns it"
    SUPPORT = "support staff or admins"
    ADMIN = "admins"


POLICY: dict[tuple[str, str], Access] = {
    # Operations. /metrics carries no buyer data (test_no_pii.py checks that).
    ("GET", "/health"): Access.PUBLIC,
    ("GET", "/ready"): Access.PUBLIC,
    ("GET", "/metrics"): Access.PUBLIC,
    # Browsing.
    ("GET", "/events"): Access.PUBLIC,
    ("GET", "/events/{event_id}"): Access.PUBLIC,
    ("GET", "/events/{event_id}/seats"): Access.PUBLIC,
    ("GET", "/events/{event_id}/products"): Access.PUBLIC,
    ("GET", "/events/{event_id}/stats"): Access.PUBLIC,
    ("GET", "/products"): Access.PUBLIC,
    ("GET", "/flags"): Access.PUBLIC,
    # Signing in.
    ("POST", "/auth/login"): Access.PUBLIC,
    ("POST", "/auth/signup"): Access.PUBLIC,
    ("POST", "/auth/signup/confirm"): Access.PUBLIC,
    ("POST", "/auth/logout"): Access.SESSION,
    ("POST", "/auth/password"): Access.SESSION,
    ("GET", "/auth/me"): Access.BUYER,
    # Buying.
    ("POST", "/quote"): Access.BUYER,
    ("GET", "/orders"): Access.BUYER,
    ("POST", "/orders"): Access.BUYER,
    ("GET", "/orders/{order_id}"): Access.OWNER,
    ("POST", "/orders/{order_id}/cancel"): Access.OWNER,
    ("GET", "/events/{event_id}/hold"): Access.BUYER,
    ("PUT", "/events/{event_id}/hold"): Access.BUYER,
    ("DELETE", "/events/{event_id}/hold"): Access.BUYER,
    ("POST", "/chat"): Access.BUYER,
    ("GET", "/events/{event_id}/waitlist"): Access.BUYER,
    ("PUT", "/events/{event_id}/waitlist"): Access.BUYER,
    ("DELETE", "/events/{event_id}/waitlist"): Access.BUYER,
    # The support console.
    ("GET", "/support/orders/{reference}"): Access.SUPPORT,
    ("POST", "/support/orders/{reference}/cancel"): Access.SUPPORT,
    ("GET", "/support/buyers/{buyer_id}"): Access.SUPPORT,
    # Running the site.
    ("POST", "/admin/events"): Access.ADMIN,
    ("POST", "/admin/products"): Access.ADMIN,
    ("POST", "/admin/promo-codes"): Access.ADMIN,
    ("GET", "/admin/flags"): Access.ADMIN,
    ("PUT", "/admin/flags/{name}"): Access.ADMIN,
    ("GET", "/admin/support-audit"): Access.ADMIN,
    ("POST", "/admin/webhooks"): Access.ADMIN,
    ("GET", "/admin/webhooks"): Access.ADMIN,
    ("DELETE", "/admin/webhooks/{webhook_id}"): Access.ADMIN,
    ("GET", "/admin/webhooks/{webhook_id}/deliveries"): Access.ADMIN,
}

# Ids that point at nothing, so an allowed probe finds nothing to change.
NOTHING = {
    "event_id": "999999",
    "order_id": "999999",
    "reference": "BK-2222-2222",
    "buyer_id": "999999",
    "name": "authz-probe-no-such-flag",
    "webhook_id": "999999",
}
PROBE_BODY = {"authz_probe": True}  # every write model forbids unknown fields

ANONYMOUS: dict[str, str] = {}
WRONG_KEY = {"X-API-Key": "key-nobody"}
WRONG_TOKEN = {"Authorization": "Bearer not-a-real-session"}
SUPPORT = {"X-API-Key": AUTHZ_SUPPORT_KEY}
ADMIN = {"X-API-Key": AUTHZ_ADMIN_KEY}


def _fill(path: str, **ids: str) -> str:
    return re.sub(r"\{(\w+)\}", lambda m: ids.get(m.group(1), NOTHING[m.group(1)]), path)


def _call(
    client: httpx.Client, method: str, path: str, headers: dict[str, str], **ids: str
) -> httpx.Response:
    body = PROBE_BODY if method in {"POST", "PUT", "PATCH"} else None
    return client.request(method, _fill(path, **ids), json=body, headers=headers)


def _routes(access: set[Access]) -> list[tuple[str, str]]:
    return [route for route, rule in POLICY.items() if rule in access]


SIGNED_IN = {Access.BUYER, Access.OWNER, Access.SUPPORT, Access.ADMIN}


def test_every_route_has_a_rule(settings: Settings) -> None:
    # The app's own routes, not the OpenAPI spec: a route left out of the spec
    # (as /metrics and /ready are) is exactly the kind nobody remembers.
    routes = {
        (method, route.path)
        for route in create_app(settings).routes
        if isinstance(route, APIRoute)
        for method in route.methods - {"HEAD", "OPTIONS"}
    }
    unlisted = sorted(routes - POLICY.keys())
    gone = sorted(POLICY.keys() - routes)
    assert not unlisted, f"Decide who may call these, in POLICY: {unlisted}"
    assert not gone, f"These are in POLICY but not in the API any more: {gone}"


@pytest.mark.parametrize(("method", "path"), _routes(SIGNED_IN | {Access.SESSION}))
def test_signing_in_is_required(client: httpx.Client, method: str, path: str) -> None:
    for headers in (ANONYMOUS, WRONG_KEY, WRONG_TOKEN):
        response = _call(client, method, path, headers)
        assert response.status_code == 401, (headers, response.status_code, response.text)


@pytest.mark.parametrize(("method", "path"), _routes({Access.SUPPORT, Access.ADMIN}))
def test_a_buyer_is_refused_staff_routes(
    client: httpx.Client, user: str, method: str, path: str
) -> None:
    response = _call(client, method, path, {"X-API-Key": user})
    assert response.status_code == 403, response.text


@pytest.mark.parametrize(("method", "path"), _routes({Access.ADMIN}))
def test_support_staff_are_refused_admin_routes(
    client: httpx.Client, method: str, path: str
) -> None:
    response = _call(client, method, path, SUPPORT)
    assert response.status_code == 403, response.text


@pytest.mark.parametrize(("method", "path"), _routes({Access.SUPPORT}))
@pytest.mark.parametrize("staff", [SUPPORT, ADMIN], ids=["support", "admin"])
def test_staff_can_reach_the_support_console(
    client: httpx.Client, staff: dict[str, str], method: str, path: str
) -> None:
    response = _call(client, method, path, staff)
    assert response.status_code not in {401, 403}, response.text


@pytest.mark.parametrize(("method", "path"), _routes({Access.ADMIN}))
def test_admins_can_reach_admin_routes(client: httpx.Client, method: str, path: str) -> None:
    response = _call(client, method, path, ADMIN)
    assert response.status_code not in {401, 403}, response.text


@pytest.mark.parametrize(("method", "path"), _routes({Access.BUYER, Access.OWNER, Access.PUBLIC}))
def test_open_and_buyer_routes_let_a_buyer_through(
    client: httpx.Client, user: str, method: str, path: str
) -> None:
    response = _call(client, method, path, {"X-API-Key": user})
    assert response.status_code not in {401, 403}, response.text


@pytest.mark.parametrize(("method", "path"), _routes({Access.PUBLIC}))
def test_public_routes_need_no_sign_in(client: httpx.Client, method: str, path: str) -> None:
    response = _call(client, method, path, ANONYMOUS)
    assert response.status_code not in {401, 403}, response.text


@pytest.mark.parametrize(("method", "path"), _routes({Access.OWNER}))
@pytest.mark.parametrize("who", ["another buyer", "support", "admin"])
def test_only_the_owner_reaches_their_order(
    client: httpx.Client, new_event, users, who: str, method: str, path: str
) -> None:
    """Someone else's order is 404, never 403: an id doesn't confirm an order exists.

    Staff included: they work from the support console, which is audited, not
    from the buyer's own routes.
    """
    _, seats = new_event(seats=1)
    owner = {"X-API-Key": users.key()}
    order = client.post("/orders", headers=owner, json={"seat_ids": seats})
    assert order.status_code == 201, order.text
    order_id = str(order.json()["id"])
    other = {"another buyer": {"X-API-Key": users.key()}, "support": SUPPORT, "admin": ADMIN}[who]

    response = client.request(method, _fill(path, order_id=order_id), json=None, headers=other)
    assert response.status_code == 404, response.text
    # And the order is untouched: still the owner's, still paid.
    mine = client.get(f"/orders/{order_id}", headers=owner).json()
    assert mine["status"] != "cancelled"
