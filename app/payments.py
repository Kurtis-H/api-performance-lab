"""A fake card processor, for the demo checkout.

It behaves like a real one from the API's side (approvals, declines, a
processor outage, a delay) but only knows test card numbers: the published
ones card processors document for testing, such as 4242 4242 4242 4242. Any
other number is refused before anything else happens, so a real card is
never charged and never kept.

What the API keeps of a card: its brand, its last four digits and the charge
id. Never the full number, the expiry or the security code: not in the
database, not in a log, not in an error message (see docs/payments.md).
"""

from __future__ import annotations

import secrets
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import Enum

from fastapi import HTTPException
from prometheus_client import Counter

PAYMENTS = Counter("payments_total", "Card payments by outcome", ["outcome"])


class Outcome(Enum):
    APPROVED = "approved"
    DECLINED = "declined"
    INSUFFICIENT_FUNDS = "insufficient_funds"
    INCORRECT_CVC = "incorrect_cvc"
    EXPIRED = "expired_card"
    PROCESSOR_ERROR = "processor_error"


# The test cards this processor knows, and what each one does. The numbers
# follow the convention most processors use in their test modes.
TEST_CARDS: dict[str, tuple[str, Outcome]] = {
    "4242424242424242": ("visa", Outcome.APPROVED),
    "5555555555554444": ("mastercard", Outcome.APPROVED),
    "378282246310005": ("amex", Outcome.APPROVED),
    "6011111111111117": ("discover", Outcome.APPROVED),
    "4000000000000002": ("visa", Outcome.DECLINED),
    "4000000000009995": ("visa", Outcome.INSUFFICIENT_FUNDS),
    "4000000000000127": ("visa", Outcome.INCORRECT_CVC),
    "4000000000000069": ("visa", Outcome.EXPIRED),
    "4000000000000119": ("visa", Outcome.PROCESSOR_ERROR),
}

# What a buyer is told, and the status the API answers with. A decline is 402
# Payment Required: the request was fine, the card wasn't.
DECLINES: dict[Outcome, tuple[int, str]] = {
    Outcome.DECLINED: (402, "Your card was declined. Try another card."),
    Outcome.INSUFFICIENT_FUNDS: (402, "Your card has insufficient funds. Try another card."),
    Outcome.INCORRECT_CVC: (402, "The security code is incorrect. Check it and try again."),
    Outcome.EXPIRED: (402, "Your card has expired. Try another card."),
    Outcome.PROCESSOR_ERROR: (
        502,
        "The payment service had a problem and you were not charged. Please try again.",
    ),
}

TEST_CARDS_ONLY = (
    "This demo only takes test cards, such as 4242 4242 4242 4242. Never enter a real card."
)


@dataclass(frozen=True)
class Card:
    """A card as entered: only ever held in memory, for the length of one request."""

    number: str
    exp_month: int
    exp_year: int
    cvc: str

    def __repr__(self) -> str:
        # Keep the number and code out of tracebacks and debug output.
        return f"Card(****{self.number[-4:]})"

    __str__ = __repr__


@dataclass(frozen=True)
class Charge:
    """What's kept of a payment."""

    charge_id: str
    brand: str
    last4: str
    amount_cents: int = 0


def _luhn_ok(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def normalize(number: str) -> str:
    """The digits of a card number as typed: spaces and dashes are ignored."""
    return number.replace(" ", "").replace("-", "")


def card_problem(card: Card, now: datetime | None = None) -> str | None:
    """Why these card details can't be used, in words for a buyer; None if they can.

    Checked before the processor is called, like a real checkout does. The
    messages never repeat what was entered.
    """
    digits = normalize(card.number)
    if not digits.isdigit() or not 12 <= len(digits) <= 19 or not digits.isascii():
        return "Enter the card number: 12 to 19 digits."
    if not _luhn_ok(digits):
        return "That card number isn't valid. Check it and try again."
    if digits not in TEST_CARDS:
        return TEST_CARDS_ONLY
    now = now or datetime.now(UTC)
    if (card.exp_year, card.exp_month) < (now.year, now.month):
        return "That card has expired. Check the expiry date."
    if card.exp_year > now.year + 20:
        return "Check the expiry year."
    brand = TEST_CARDS[digits][0]
    wanted = 4 if brand == "amex" else 3
    if not (card.cvc.isdigit() and card.cvc.isascii() and len(card.cvc) == wanted):
        return f"Enter the {wanted}-digit security code."
    return None


def charge(card: Card, amount_cents: int, delay_ms: int = 0) -> Charge:
    """Charge a test card, or raise the HTTPException a buyer should see.

    The card must already have passed card_problem(). `delay_ms` stands in for
    the round trip to a real processor.
    """
    if delay_ms:
        time.sleep(delay_ms / 1000)
    digits = normalize(card.number)
    brand, outcome = TEST_CARDS[digits]
    PAYMENTS.labels(outcome.value).inc()
    if outcome is not Outcome.APPROVED:
        status, message = DECLINES[outcome]
        raise HTTPException(status, message)
    return Charge(
        charge_id=f"ch_test_{secrets.token_hex(12)}",
        brand=brand,
        last4=digits[-4:],
        amount_cents=amount_cents,
    )


def void(charge: Charge) -> None:
    """Cancel an approved charge whose order then failed, so the buyer isn't
    charged for nothing. A real processor would release the authorization."""
    PAYMENTS.labels("voided").inc()


# US states, DC and the territories the US Postal Service delivers to.
US_STATES = frozenset(
    {
        "AL",
        "AK",
        "AZ",
        "AR",
        "CA",
        "CO",
        "CT",
        "DE",
        "DC",
        "FL",
        "GA",
        "HI",
        "ID",
        "IL",
        "IN",
        "IA",
        "KS",
        "KY",
        "LA",
        "ME",
        "MD",
        "MA",
        "MI",
        "MN",
        "MS",
        "MO",
        "MT",
        "NE",
        "NV",
        "NH",
        "NJ",
        "NM",
        "NY",
        "NC",
        "ND",
        "OH",
        "OK",
        "OR",
        "PA",
        "RI",
        "SC",
        "SD",
        "TN",
        "TX",
        "UT",
        "VT",
        "VA",
        "WA",
        "WV",
        "WI",
        "WY",
        "PR",
        "GU",
        "VI",
        "AS",
        "MP",
    }
)
