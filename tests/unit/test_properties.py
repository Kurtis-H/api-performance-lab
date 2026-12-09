"""Property-based tests (Hypothesis) for the pure rules the API's money, rollout
and layout depend on. Each states a rule that must hold for every input, and
Hypothesis looks for an input that breaks it.
"""

from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from hypothesis import assume, example, given
from hypothesis import strategies as st

from app import flags, mail, payments, shop
from app.api_common import _layout
from app.auth import normalize_email
from app.schemas import MAX_ROWS_PER_SECTION, MAX_SEATS_PER_ROW, MAX_SECTIONS, LayoutEventIn

CENTS = st.integers(min_value=0, max_value=10_000_000)


def _promo(draw: st.DrawFn) -> SimpleNamespace:
    percent = draw(st.booleans())
    return SimpleNamespace(
        code="X",
        percent_off=draw(st.integers(1, 100)) if percent else None,
        amount_off_cents=None if percent else draw(st.integers(1, 1_000_000)),
        applies_to=draw(st.sampled_from(["all", "seats", "products"])),
        min_total_cents=draw(st.integers(0, 10_000_000)),
    )


promos = st.composite(_promo)()


def _lines(products_cents: int) -> list:
    return [SimpleNamespace(cents=products_cents)] if products_cents else []


@given(seats=CENTS, products=CENTS, promo=promos)
def test_a_discount_never_exceeds_its_base_and_totals_never_go_negative(seats, products, promo):
    try:
        priced = shop.price(seats, _lines(products), promo)
    except HTTPException as refused:
        assert refused.status_code == 409
        return
    eligible = {"all": seats + products, "seats": seats, "products": products}[promo.applies_to]
    assert 0 <= priced.discount_cents <= eligible
    assert priced.total_cents == seats + products - priced.discount_cents >= 0
    if promo.percent_off is not None:
        # Rounded down: never more than the percentage promised, and less than a cent short.
        assert priced.discount_cents * 100 <= eligible * promo.percent_off
        assert (priced.discount_cents + 1) * 100 > eligible * promo.percent_off


@given(seats=CENTS, products=CENTS, more=st.integers(1, 100_000), promo=promos)
def test_spending_more_never_earns_a_smaller_discount(seats, products, more, promo):
    def discount(s: int, p: int) -> int | None:
        try:
            return shop.price(s, _lines(p), promo).discount_cents
        except HTTPException:
            return None

    before = discount(seats, products)
    after = discount(seats + more, products)
    assume(before is not None and after is not None)
    assert after >= before


def _exact_dollars(cents: int) -> str:
    whole, rest = divmod(cents, 100)
    return f"${whole:,}.{rest:02d}"


@given(cents=st.integers(0, 10**13))
@example(cents=1005)
def test_money_is_printed_to_the_exact_cent(cents):
    # Receipts and error messages print amounts. Float division can't hold every
    # amount exactly, so the printed one could be a cent off.
    assert shop.dollars(cents) == _exact_dollars(cents)
    assert mail.cents(cents) == _exact_dollars(cents)


@given(
    flag=st.text(min_size=1, max_size=20),
    user=st.integers(1, 10**9),
    lower=st.integers(0, 100),
    raise_by=st.integers(0, 100),
)
def test_raising_a_rollout_never_turns_a_flag_off_for_anyone(flag, user, lower, raise_by):
    higher = min(100, lower + raise_by)
    if flags.is_on(flags.Flag(flag, True, lower), user):
        assert flags.is_on(flags.Flag(flag, True, higher), user)


@given(flag=st.text(min_size=1, max_size=20), user=st.integers(1, 10**9))
def test_a_disabled_flag_is_off_and_zero_percent_is_off(flag, user):
    assert not flags.is_on(flags.Flag(flag, False, 100), user)
    assert not flags.is_on(flags.Flag(flag, True, 0), user)


def test_rollout_buckets_are_roughly_even():
    counts = [0] * 100
    for user in range(1, 20_001):
        counts[flags.bucket("checkout-v2", user)] += 1
    assert min(counts) > 140 and max(counts) < 260  # 200 expected per bucket


@given(
    sections=st.lists(
        st.tuples(st.integers(1, MAX_ROWS_PER_SECTION), st.integers(1, MAX_SEATS_PER_ROW)),
        min_size=1,
        max_size=MAX_SECTIONS,
    )
)
def test_a_layout_has_every_seat_once_with_a_unique_label(sections):
    body = LayoutEventIn.model_validate(
        {
            "name": "Show",
            "venue": "Hall",
            "starts_at": "2030-01-01T19:00:00Z",
            "sections": [
                {"name": f"S{i}", "rows": rows, "seats_per_row": per_row, "price_cents": 1000}
                for i, (rows, per_row) in enumerate(sections)
            ],
        }
    )
    seats = _layout(body)
    assert len(seats) == sum(rows * per_row for rows, per_row in sections)
    labels = [(row, number) for _section, row, number, _price in seats]
    assert len(set(labels)) == len(labels)


def _luhn_number(draw: st.DrawFn) -> str:
    body = draw(st.text("0123456789", min_size=11, max_size=18))
    for check in "0123456789":
        if payments._luhn_ok(body + check):
            return body + check
    raise AssertionError("some check digit always works")


@given(
    number=st.composite(_luhn_number)(),
    position=st.integers(0, 18),
    new=st.sampled_from("0123456789"),
)
def test_any_single_mistyped_digit_fails_the_card_check(number, position, new):
    assume(position < len(number) and number[position] != new)
    typo = number[:position] + new + number[position + 1 :]
    assert not payments._luhn_ok(typo)


@given(email=st.emails())
def test_normalizing_an_email_is_stable(email):
    once = normalize_email(email)
    assert normalize_email(once) == once
    assert normalize_email(f"  {email.upper()} ") == once


@pytest.mark.parametrize("cents", [0, 1, 99, 100, 123_456_789])
def test_exact_dollars_helper(cents):
    assert _exact_dollars(cents) == f"${cents / 100:,.2f}"
