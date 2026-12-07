"""The API's promo pricing against contracts/pricing-cases.json.

The same cases run against the fake backends in booking-web and booking-mobile,
so a component test that passes against a fake means the same price from the
API. A case changes here first; the clients' CI fails until their copy matches.
"""

import json
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import HTTPException

from app import shop
from app.seed import PROMO_CODES

CASES = json.loads((Path(__file__).parents[2] / "contracts" / "pricing-cases.json").read_text())[
    "cases"
]


def _seeded(code: str) -> Any:
    """The seeded code as find_promo would load it: matched case-insensitively,
    refused when unknown or expired."""
    row = next((p for p in PROMO_CODES if p["code"] == code.upper()), None)
    if row is None:
        raise HTTPException(409, "That promo code isn't valid")
    expires = row.get("expires_at")
    if expires is not None and datetime.fromisoformat(str(expires)) <= datetime.now(UTC):
        raise HTTPException(409, "That promo code has expired")
    return SimpleNamespace(
        code=row["code"],
        percent_off=row.get("percent_off"),
        amount_off_cents=row.get("amount_off_cents"),
        applies_to=row.get("applies_to", "all"),
        min_total_cents=row.get("min_total_cents", 0),
    )


def _lines(products_cents: int) -> list[Any]:
    if products_cents == 0:
        return []
    return [SimpleNamespace(cents=products_cents)]


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_pricing_case(case: dict[str, Any]) -> None:
    try:
        promo = None if case["code"] is None else _seeded(case["code"])
        priced = shop.price(case["seats_cents"], _lines(case["products_cents"]), promo)
    except HTTPException as refused:
        assert "error" in case, f"refused: {refused.detail}"
        assert refused.status_code == 409
        assert refused.detail == case["error"]
        return
    assert "error" not in case, f"expected {case['error']!r}, got a price"
    assert priced.discount_cents == case["discount_cents"]


def test_lookup_mirrors_find_promo() -> None:
    # The helper above stands in for shop.find_promo; keep their rules in step.
    import inspect

    source = inspect.getsource(shop.find_promo)
    assert "code.upper()" in source
    assert "That promo code isn't valid" in source
    assert "That promo code has expired" in source


def test_every_seeded_code_has_a_case() -> None:
    covered = {c["code"].upper() for c in CASES if c["code"]}
    assert {p["code"] for p in PROMO_CODES} <= covered
