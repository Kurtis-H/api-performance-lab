"""The fake card processor's rules, without the API around them."""

from __future__ import annotations

import re
from datetime import UTC, datetime

import pytest
from fastapi import HTTPException

from app.payments import TEST_CARDS, Card, Outcome, _luhn_ok, card_problem, charge

NOV_2026 = datetime(2026, 11, 29, tzinfo=UTC)


def visa(**changes: object) -> Card:
    fields: dict[str, object] = {
        "number": "4242424242424242",
        "exp_month": 12,
        "exp_year": 2030,
        "cvc": "123",
    }
    fields.update(changes)
    return Card(**fields)  # type: ignore[arg-type]


def test_every_test_card_passes_the_luhn_check() -> None:
    assert all(_luhn_ok(number) for number in TEST_CARDS)
    assert not _luhn_ok("4242424242424241")


def test_a_card_expiring_this_month_still_works() -> None:
    assert card_problem(visa(exp_month=11, exp_year=2026), now=NOV_2026) is None
    assert card_problem(visa(exp_month=10, exp_year=2026), now=NOV_2026) is not None


def test_twenty_years_out_is_the_furthest_expiry() -> None:
    assert card_problem(visa(exp_year=2046), now=NOV_2026) is None
    assert card_problem(visa(exp_year=2047), now=NOV_2026) == "Check the expiry year."


def test_the_card_never_shows_its_number() -> None:
    shown = repr(visa()) + str(visa())
    assert "4242424242424242" not in shown and "123" not in shown
    assert "****4242" in shown
    # Found by mutation testing: showing the last 12 digits instead of the last
    # 4 passed the checks above. No more than 4 digits of the number, ever.
    assert repr(visa()) == "Card(****4242)"
    assert not re.search(r"\d{5,}", shown)


def test_an_approval_keeps_only_the_brand_and_last_four() -> None:
    result = charge(visa(), 1000)
    assert (result.brand, result.last4) == ("visa", "4242")
    assert result.charge_id.startswith("ch_test_") and "4242" not in result.charge_id


@pytest.mark.parametrize(
    "number", [n for n, (_, outcome) in TEST_CARDS.items() if outcome is not Outcome.APPROVED]
)
def test_every_decline_card_is_refused(number: str) -> None:
    with pytest.raises(HTTPException) as refused:
        charge(visa(number=number), 1000)
    assert refused.value.status_code in (402, 502)
