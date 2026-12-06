"""Every response says nosniff and same-origin (found by the ZAP scan, A10).

Without X-Content-Type-Options a browser may guess a response's type from its
bytes; without Cross-Origin-Resource-Policy another site could load a response
as an image or script. Checked on successes, errors and unknown paths alike,
since errors are where injected text usually ends up.
"""

from __future__ import annotations

import httpx
import pytest

from app.seed import user_key


@pytest.mark.parametrize(
    ("method", "path", "key"),
    [
        ("GET", "/health", None),
        ("GET", "/events", None),
        ("GET", "/openapi.json", None),
        ("GET", "/orders", user_key(3)),
        ("GET", "/orders", "not-a-key"),
        ("GET", "/no/such/path", None),
        ("POST", "/orders", user_key(3)),  # an empty body: 422
        ("DELETE", "/events", None),  # 405
    ],
)
def test_every_response_has_the_headers(
    client: httpx.Client, method: str, path: str, key: str | None
) -> None:
    headers = {"X-API-Key": key} if key else {}
    response = client.request(method, path, headers=headers)
    assert response.headers.get("X-Content-Type-Options") == "nosniff", response.status_code
    assert response.headers.get("Cross-Origin-Resource-Policy") == "same-origin"
