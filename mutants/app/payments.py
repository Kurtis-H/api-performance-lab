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
from mutmut.mutation.trampoline import wrap_in_trampoline as _mutmut_mutated, MutantDict


from mutmut.mutation.trampoline import get_class_attribute as _mutmut_get_class_attribute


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
mutants_xǁCardǁ__repr____mutmut: MutantDict = {}  # type: ignore # mutmut generated


@dataclass(frozen=True)
class Card:
    """A card as entered: only ever held in memory, for the length of one request."""

    number: str
    exp_month: int
    exp_year: int
    cvc: str

    @_mutmut_mutated(mutants_xǁCardǁ__repr____mutmut)
    def __repr__(self) -> str:
        # Keep the number and code out of tracebacks and debug output.
        return f"Card(****{self.number[-4:]})"

    def xǁCardǁ__repr____mutmut_orig(self) -> str:
        # Keep the number and code out of tracebacks and debug output.
        return f"Card(****{self.number[-4:]})"

    def xǁCardǁ__repr____mutmut_1(self) -> str:
        # Keep the number and code out of tracebacks and debug output.
        return f"Card(****{self.number[+4:]})"

    def xǁCardǁ__repr____mutmut_2(self) -> str:
        # Keep the number and code out of tracebacks and debug output.
        return f"Card(****{self.number[-5:]})"

    __str__ = __repr__

mutants_xǁCardǁ__repr____mutmut['_mutmut_orig'] = _mutmut_get_class_attribute(Card, 'xǁCardǁ__repr____mutmut_orig') # type: ignore # mutmut generated
mutants_xǁCardǁ__repr____mutmut['xǁCardǁ__repr____mutmut_1'] = _mutmut_get_class_attribute(Card, 'xǁCardǁ__repr____mutmut_1') # type: ignore # mutmut generated
mutants_xǁCardǁ__repr____mutmut['xǁCardǁ__repr____mutmut_2'] = _mutmut_get_class_attribute(Card, 'xǁCardǁ__repr____mutmut_2') # type: ignore # mutmut generated


@dataclass(frozen=True)
class Charge:
    """What's kept of a payment."""

    charge_id: str
    brand: str
    last4: str
    amount_cents: int = 0
mutants_x__luhn_ok__mutmut: MutantDict = {}  # type: ignore # mutmut generated


@_mutmut_mutated(mutants_x__luhn_ok__mutmut)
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


def x__luhn_ok__mutmut_orig(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def x__luhn_ok__mutmut_1(digits: str) -> bool:
    total = None
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def x__luhn_ok__mutmut_2(digits: str) -> bool:
    total = 1
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def x__luhn_ok__mutmut_3(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(None):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def x__luhn_ok__mutmut_4(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(None)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def x__luhn_ok__mutmut_5(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = None
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def x__luhn_ok__mutmut_6(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(None)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def x__luhn_ok__mutmut_7(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i / 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def x__luhn_ok__mutmut_8(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 3 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def x__luhn_ok__mutmut_9(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 != 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def x__luhn_ok__mutmut_10(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 2:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def x__luhn_ok__mutmut_11(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d = 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def x__luhn_ok__mutmut_12(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d /= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def x__luhn_ok__mutmut_13(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 3
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def x__luhn_ok__mutmut_14(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d >= 9:
                d -= 9
        total += d
    return total % 10 == 0


def x__luhn_ok__mutmut_15(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 10:
                d -= 9
        total += d
    return total % 10 == 0


def x__luhn_ok__mutmut_16(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d = 9
        total += d
    return total % 10 == 0


def x__luhn_ok__mutmut_17(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d += 9
        total += d
    return total % 10 == 0


def x__luhn_ok__mutmut_18(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 10
        total += d
    return total % 10 == 0


def x__luhn_ok__mutmut_19(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total = d
    return total % 10 == 0


def x__luhn_ok__mutmut_20(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total -= d
    return total % 10 == 0


def x__luhn_ok__mutmut_21(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total / 10 == 0


def x__luhn_ok__mutmut_22(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 11 == 0


def x__luhn_ok__mutmut_23(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 != 0


def x__luhn_ok__mutmut_24(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 1

mutants_x__luhn_ok__mutmut['_mutmut_orig'] = x__luhn_ok__mutmut_orig # type: ignore # mutmut generated
mutants_x__luhn_ok__mutmut['x__luhn_ok__mutmut_1'] = x__luhn_ok__mutmut_1 # type: ignore # mutmut generated
mutants_x__luhn_ok__mutmut['x__luhn_ok__mutmut_2'] = x__luhn_ok__mutmut_2 # type: ignore # mutmut generated
mutants_x__luhn_ok__mutmut['x__luhn_ok__mutmut_3'] = x__luhn_ok__mutmut_3 # type: ignore # mutmut generated
mutants_x__luhn_ok__mutmut['x__luhn_ok__mutmut_4'] = x__luhn_ok__mutmut_4 # type: ignore # mutmut generated
mutants_x__luhn_ok__mutmut['x__luhn_ok__mutmut_5'] = x__luhn_ok__mutmut_5 # type: ignore # mutmut generated
mutants_x__luhn_ok__mutmut['x__luhn_ok__mutmut_6'] = x__luhn_ok__mutmut_6 # type: ignore # mutmut generated
mutants_x__luhn_ok__mutmut['x__luhn_ok__mutmut_7'] = x__luhn_ok__mutmut_7 # type: ignore # mutmut generated
mutants_x__luhn_ok__mutmut['x__luhn_ok__mutmut_8'] = x__luhn_ok__mutmut_8 # type: ignore # mutmut generated
mutants_x__luhn_ok__mutmut['x__luhn_ok__mutmut_9'] = x__luhn_ok__mutmut_9 # type: ignore # mutmut generated
mutants_x__luhn_ok__mutmut['x__luhn_ok__mutmut_10'] = x__luhn_ok__mutmut_10 # type: ignore # mutmut generated
mutants_x__luhn_ok__mutmut['x__luhn_ok__mutmut_11'] = x__luhn_ok__mutmut_11 # type: ignore # mutmut generated
mutants_x__luhn_ok__mutmut['x__luhn_ok__mutmut_12'] = x__luhn_ok__mutmut_12 # type: ignore # mutmut generated
mutants_x__luhn_ok__mutmut['x__luhn_ok__mutmut_13'] = x__luhn_ok__mutmut_13 # type: ignore # mutmut generated
mutants_x__luhn_ok__mutmut['x__luhn_ok__mutmut_14'] = x__luhn_ok__mutmut_14 # type: ignore # mutmut generated
mutants_x__luhn_ok__mutmut['x__luhn_ok__mutmut_15'] = x__luhn_ok__mutmut_15 # type: ignore # mutmut generated
mutants_x__luhn_ok__mutmut['x__luhn_ok__mutmut_16'] = x__luhn_ok__mutmut_16 # type: ignore # mutmut generated
mutants_x__luhn_ok__mutmut['x__luhn_ok__mutmut_17'] = x__luhn_ok__mutmut_17 # type: ignore # mutmut generated
mutants_x__luhn_ok__mutmut['x__luhn_ok__mutmut_18'] = x__luhn_ok__mutmut_18 # type: ignore # mutmut generated
mutants_x__luhn_ok__mutmut['x__luhn_ok__mutmut_19'] = x__luhn_ok__mutmut_19 # type: ignore # mutmut generated
mutants_x__luhn_ok__mutmut['x__luhn_ok__mutmut_20'] = x__luhn_ok__mutmut_20 # type: ignore # mutmut generated
mutants_x__luhn_ok__mutmut['x__luhn_ok__mutmut_21'] = x__luhn_ok__mutmut_21 # type: ignore # mutmut generated
mutants_x__luhn_ok__mutmut['x__luhn_ok__mutmut_22'] = x__luhn_ok__mutmut_22 # type: ignore # mutmut generated
mutants_x__luhn_ok__mutmut['x__luhn_ok__mutmut_23'] = x__luhn_ok__mutmut_23 # type: ignore # mutmut generated
mutants_x__luhn_ok__mutmut['x__luhn_ok__mutmut_24'] = x__luhn_ok__mutmut_24 # type: ignore # mutmut generated
mutants_x_normalize__mutmut: MutantDict = {}  # type: ignore # mutmut generated


@_mutmut_mutated(mutants_x_normalize__mutmut)
def normalize(number: str) -> str:
    """The digits of a card number as typed: spaces and dashes are ignored."""
    return number.replace(" ", "").replace("-", "")


def x_normalize__mutmut_orig(number: str) -> str:
    """The digits of a card number as typed: spaces and dashes are ignored."""
    return number.replace(" ", "").replace("-", "")


def x_normalize__mutmut_1(number: str) -> str:
    """The digits of a card number as typed: spaces and dashes are ignored."""
    return number.replace(" ", "").replace(None, "")


def x_normalize__mutmut_2(number: str) -> str:
    """The digits of a card number as typed: spaces and dashes are ignored."""
    return number.replace(" ", "").replace("-", None)


def x_normalize__mutmut_3(number: str) -> str:
    """The digits of a card number as typed: spaces and dashes are ignored."""
    return number.replace(" ", "").replace("")


def x_normalize__mutmut_4(number: str) -> str:
    """The digits of a card number as typed: spaces and dashes are ignored."""
    return number.replace(" ", "").replace("-", )


def x_normalize__mutmut_5(number: str) -> str:
    """The digits of a card number as typed: spaces and dashes are ignored."""
    return number.replace(None, "").replace("-", "")


def x_normalize__mutmut_6(number: str) -> str:
    """The digits of a card number as typed: spaces and dashes are ignored."""
    return number.replace(" ", None).replace("-", "")


def x_normalize__mutmut_7(number: str) -> str:
    """The digits of a card number as typed: spaces and dashes are ignored."""
    return number.replace("").replace("-", "")


def x_normalize__mutmut_8(number: str) -> str:
    """The digits of a card number as typed: spaces and dashes are ignored."""
    return number.replace(" ", ).replace("-", "")


def x_normalize__mutmut_9(number: str) -> str:
    """The digits of a card number as typed: spaces and dashes are ignored."""
    return number.replace("XX XX", "").replace("-", "")


def x_normalize__mutmut_10(number: str) -> str:
    """The digits of a card number as typed: spaces and dashes are ignored."""
    return number.replace(" ", "XXXX").replace("-", "")


def x_normalize__mutmut_11(number: str) -> str:
    """The digits of a card number as typed: spaces and dashes are ignored."""
    return number.replace(" ", "").replace("XX-XX", "")


def x_normalize__mutmut_12(number: str) -> str:
    """The digits of a card number as typed: spaces and dashes are ignored."""
    return number.replace(" ", "").replace("-", "XXXX")

mutants_x_normalize__mutmut['_mutmut_orig'] = x_normalize__mutmut_orig # type: ignore # mutmut generated
mutants_x_normalize__mutmut['x_normalize__mutmut_1'] = x_normalize__mutmut_1 # type: ignore # mutmut generated
mutants_x_normalize__mutmut['x_normalize__mutmut_2'] = x_normalize__mutmut_2 # type: ignore # mutmut generated
mutants_x_normalize__mutmut['x_normalize__mutmut_3'] = x_normalize__mutmut_3 # type: ignore # mutmut generated
mutants_x_normalize__mutmut['x_normalize__mutmut_4'] = x_normalize__mutmut_4 # type: ignore # mutmut generated
mutants_x_normalize__mutmut['x_normalize__mutmut_5'] = x_normalize__mutmut_5 # type: ignore # mutmut generated
mutants_x_normalize__mutmut['x_normalize__mutmut_6'] = x_normalize__mutmut_6 # type: ignore # mutmut generated
mutants_x_normalize__mutmut['x_normalize__mutmut_7'] = x_normalize__mutmut_7 # type: ignore # mutmut generated
mutants_x_normalize__mutmut['x_normalize__mutmut_8'] = x_normalize__mutmut_8 # type: ignore # mutmut generated
mutants_x_normalize__mutmut['x_normalize__mutmut_9'] = x_normalize__mutmut_9 # type: ignore # mutmut generated
mutants_x_normalize__mutmut['x_normalize__mutmut_10'] = x_normalize__mutmut_10 # type: ignore # mutmut generated
mutants_x_normalize__mutmut['x_normalize__mutmut_11'] = x_normalize__mutmut_11 # type: ignore # mutmut generated
mutants_x_normalize__mutmut['x_normalize__mutmut_12'] = x_normalize__mutmut_12 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut: MutantDict = {}  # type: ignore # mutmut generated


@_mutmut_mutated(mutants_x_card_problem__mutmut)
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


def x_card_problem__mutmut_orig(card: Card, now: datetime | None = None) -> str | None:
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


def x_card_problem__mutmut_1(card: Card, now: datetime | None = None) -> str | None:
    """Why these card details can't be used, in words for a buyer; None if they can.

    Checked before the processor is called, like a real checkout does. The
    messages never repeat what was entered.
    """
    digits = None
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


def x_card_problem__mutmut_2(card: Card, now: datetime | None = None) -> str | None:
    """Why these card details can't be used, in words for a buyer; None if they can.

    Checked before the processor is called, like a real checkout does. The
    messages never repeat what was entered.
    """
    digits = normalize(None)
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


def x_card_problem__mutmut_3(card: Card, now: datetime | None = None) -> str | None:
    """Why these card details can't be used, in words for a buyer; None if they can.

    Checked before the processor is called, like a real checkout does. The
    messages never repeat what was entered.
    """
    digits = normalize(card.number)
    if not digits.isdigit() or not 12 <= len(digits) <= 19 and not digits.isascii():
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


def x_card_problem__mutmut_4(card: Card, now: datetime | None = None) -> str | None:
    """Why these card details can't be used, in words for a buyer; None if they can.

    Checked before the processor is called, like a real checkout does. The
    messages never repeat what was entered.
    """
    digits = normalize(card.number)
    if not digits.isdigit() and not 12 <= len(digits) <= 19 or not digits.isascii():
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


def x_card_problem__mutmut_5(card: Card, now: datetime | None = None) -> str | None:
    """Why these card details can't be used, in words for a buyer; None if they can.

    Checked before the processor is called, like a real checkout does. The
    messages never repeat what was entered.
    """
    digits = normalize(card.number)
    if digits.isdigit() or not 12 <= len(digits) <= 19 or not digits.isascii():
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


def x_card_problem__mutmut_6(card: Card, now: datetime | None = None) -> str | None:
    """Why these card details can't be used, in words for a buyer; None if they can.

    Checked before the processor is called, like a real checkout does. The
    messages never repeat what was entered.
    """
    digits = normalize(card.number)
    if not digits.isdigit() or 12 <= len(digits) <= 19 or not digits.isascii():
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


def x_card_problem__mutmut_7(card: Card, now: datetime | None = None) -> str | None:
    """Why these card details can't be used, in words for a buyer; None if they can.

    Checked before the processor is called, like a real checkout does. The
    messages never repeat what was entered.
    """
    digits = normalize(card.number)
    if not digits.isdigit() or not 13 <= len(digits) <= 19 or not digits.isascii():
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


def x_card_problem__mutmut_8(card: Card, now: datetime | None = None) -> str | None:
    """Why these card details can't be used, in words for a buyer; None if they can.

    Checked before the processor is called, like a real checkout does. The
    messages never repeat what was entered.
    """
    digits = normalize(card.number)
    if not digits.isdigit() or not 12 < len(digits) <= 19 or not digits.isascii():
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


def x_card_problem__mutmut_9(card: Card, now: datetime | None = None) -> str | None:
    """Why these card details can't be used, in words for a buyer; None if they can.

    Checked before the processor is called, like a real checkout does. The
    messages never repeat what was entered.
    """
    digits = normalize(card.number)
    if not digits.isdigit() or not 12 <= len(digits) < 19 or not digits.isascii():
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


def x_card_problem__mutmut_10(card: Card, now: datetime | None = None) -> str | None:
    """Why these card details can't be used, in words for a buyer; None if they can.

    Checked before the processor is called, like a real checkout does. The
    messages never repeat what was entered.
    """
    digits = normalize(card.number)
    if not digits.isdigit() or not 12 <= len(digits) <= 20 or not digits.isascii():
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


def x_card_problem__mutmut_11(card: Card, now: datetime | None = None) -> str | None:
    """Why these card details can't be used, in words for a buyer; None if they can.

    Checked before the processor is called, like a real checkout does. The
    messages never repeat what was entered.
    """
    digits = normalize(card.number)
    if not digits.isdigit() or not 12 <= len(digits) <= 19 or digits.isascii():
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


def x_card_problem__mutmut_12(card: Card, now: datetime | None = None) -> str | None:
    """Why these card details can't be used, in words for a buyer; None if they can.

    Checked before the processor is called, like a real checkout does. The
    messages never repeat what was entered.
    """
    digits = normalize(card.number)
    if not digits.isdigit() or not 12 <= len(digits) <= 19 or not digits.isascii():
        return "XXEnter the card number: 12 to 19 digits.XX"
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


def x_card_problem__mutmut_13(card: Card, now: datetime | None = None) -> str | None:
    """Why these card details can't be used, in words for a buyer; None if they can.

    Checked before the processor is called, like a real checkout does. The
    messages never repeat what was entered.
    """
    digits = normalize(card.number)
    if not digits.isdigit() or not 12 <= len(digits) <= 19 or not digits.isascii():
        return "enter the card number: 12 to 19 digits."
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


def x_card_problem__mutmut_14(card: Card, now: datetime | None = None) -> str | None:
    """Why these card details can't be used, in words for a buyer; None if they can.

    Checked before the processor is called, like a real checkout does. The
    messages never repeat what was entered.
    """
    digits = normalize(card.number)
    if not digits.isdigit() or not 12 <= len(digits) <= 19 or not digits.isascii():
        return "ENTER THE CARD NUMBER: 12 TO 19 DIGITS."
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


def x_card_problem__mutmut_15(card: Card, now: datetime | None = None) -> str | None:
    """Why these card details can't be used, in words for a buyer; None if they can.

    Checked before the processor is called, like a real checkout does. The
    messages never repeat what was entered.
    """
    digits = normalize(card.number)
    if not digits.isdigit() or not 12 <= len(digits) <= 19 or not digits.isascii():
        return "Enter the card number: 12 to 19 digits."
    if _luhn_ok(digits):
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


def x_card_problem__mutmut_16(card: Card, now: datetime | None = None) -> str | None:
    """Why these card details can't be used, in words for a buyer; None if they can.

    Checked before the processor is called, like a real checkout does. The
    messages never repeat what was entered.
    """
    digits = normalize(card.number)
    if not digits.isdigit() or not 12 <= len(digits) <= 19 or not digits.isascii():
        return "Enter the card number: 12 to 19 digits."
    if not _luhn_ok(None):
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


def x_card_problem__mutmut_17(card: Card, now: datetime | None = None) -> str | None:
    """Why these card details can't be used, in words for a buyer; None if they can.

    Checked before the processor is called, like a real checkout does. The
    messages never repeat what was entered.
    """
    digits = normalize(card.number)
    if not digits.isdigit() or not 12 <= len(digits) <= 19 or not digits.isascii():
        return "Enter the card number: 12 to 19 digits."
    if not _luhn_ok(digits):
        return "XXThat card number isn't valid. Check it and try again.XX"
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


def x_card_problem__mutmut_18(card: Card, now: datetime | None = None) -> str | None:
    """Why these card details can't be used, in words for a buyer; None if they can.

    Checked before the processor is called, like a real checkout does. The
    messages never repeat what was entered.
    """
    digits = normalize(card.number)
    if not digits.isdigit() or not 12 <= len(digits) <= 19 or not digits.isascii():
        return "Enter the card number: 12 to 19 digits."
    if not _luhn_ok(digits):
        return "that card number isn't valid. check it and try again."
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


def x_card_problem__mutmut_19(card: Card, now: datetime | None = None) -> str | None:
    """Why these card details can't be used, in words for a buyer; None if they can.

    Checked before the processor is called, like a real checkout does. The
    messages never repeat what was entered.
    """
    digits = normalize(card.number)
    if not digits.isdigit() or not 12 <= len(digits) <= 19 or not digits.isascii():
        return "Enter the card number: 12 to 19 digits."
    if not _luhn_ok(digits):
        return "THAT CARD NUMBER ISN'T VALID. CHECK IT AND TRY AGAIN."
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


def x_card_problem__mutmut_20(card: Card, now: datetime | None = None) -> str | None:
    """Why these card details can't be used, in words for a buyer; None if they can.

    Checked before the processor is called, like a real checkout does. The
    messages never repeat what was entered.
    """
    digits = normalize(card.number)
    if not digits.isdigit() or not 12 <= len(digits) <= 19 or not digits.isascii():
        return "Enter the card number: 12 to 19 digits."
    if not _luhn_ok(digits):
        return "That card number isn't valid. Check it and try again."
    if digits in TEST_CARDS:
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


def x_card_problem__mutmut_21(card: Card, now: datetime | None = None) -> str | None:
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
    now = None
    if (card.exp_year, card.exp_month) < (now.year, now.month):
        return "That card has expired. Check the expiry date."
    if card.exp_year > now.year + 20:
        return "Check the expiry year."
    brand = TEST_CARDS[digits][0]
    wanted = 4 if brand == "amex" else 3
    if not (card.cvc.isdigit() and card.cvc.isascii() and len(card.cvc) == wanted):
        return f"Enter the {wanted}-digit security code."
    return None


def x_card_problem__mutmut_22(card: Card, now: datetime | None = None) -> str | None:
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
    now = now and datetime.now(UTC)
    if (card.exp_year, card.exp_month) < (now.year, now.month):
        return "That card has expired. Check the expiry date."
    if card.exp_year > now.year + 20:
        return "Check the expiry year."
    brand = TEST_CARDS[digits][0]
    wanted = 4 if brand == "amex" else 3
    if not (card.cvc.isdigit() and card.cvc.isascii() and len(card.cvc) == wanted):
        return f"Enter the {wanted}-digit security code."
    return None


def x_card_problem__mutmut_23(card: Card, now: datetime | None = None) -> str | None:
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
    now = now or datetime.now(None)
    if (card.exp_year, card.exp_month) < (now.year, now.month):
        return "That card has expired. Check the expiry date."
    if card.exp_year > now.year + 20:
        return "Check the expiry year."
    brand = TEST_CARDS[digits][0]
    wanted = 4 if brand == "amex" else 3
    if not (card.cvc.isdigit() and card.cvc.isascii() and len(card.cvc) == wanted):
        return f"Enter the {wanted}-digit security code."
    return None


def x_card_problem__mutmut_24(card: Card, now: datetime | None = None) -> str | None:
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
    if (card.exp_year, card.exp_month) <= (now.year, now.month):
        return "That card has expired. Check the expiry date."
    if card.exp_year > now.year + 20:
        return "Check the expiry year."
    brand = TEST_CARDS[digits][0]
    wanted = 4 if brand == "amex" else 3
    if not (card.cvc.isdigit() and card.cvc.isascii() and len(card.cvc) == wanted):
        return f"Enter the {wanted}-digit security code."
    return None


def x_card_problem__mutmut_25(card: Card, now: datetime | None = None) -> str | None:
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
        return "XXThat card has expired. Check the expiry date.XX"
    if card.exp_year > now.year + 20:
        return "Check the expiry year."
    brand = TEST_CARDS[digits][0]
    wanted = 4 if brand == "amex" else 3
    if not (card.cvc.isdigit() and card.cvc.isascii() and len(card.cvc) == wanted):
        return f"Enter the {wanted}-digit security code."
    return None


def x_card_problem__mutmut_26(card: Card, now: datetime | None = None) -> str | None:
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
        return "that card has expired. check the expiry date."
    if card.exp_year > now.year + 20:
        return "Check the expiry year."
    brand = TEST_CARDS[digits][0]
    wanted = 4 if brand == "amex" else 3
    if not (card.cvc.isdigit() and card.cvc.isascii() and len(card.cvc) == wanted):
        return f"Enter the {wanted}-digit security code."
    return None


def x_card_problem__mutmut_27(card: Card, now: datetime | None = None) -> str | None:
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
        return "THAT CARD HAS EXPIRED. CHECK THE EXPIRY DATE."
    if card.exp_year > now.year + 20:
        return "Check the expiry year."
    brand = TEST_CARDS[digits][0]
    wanted = 4 if brand == "amex" else 3
    if not (card.cvc.isdigit() and card.cvc.isascii() and len(card.cvc) == wanted):
        return f"Enter the {wanted}-digit security code."
    return None


def x_card_problem__mutmut_28(card: Card, now: datetime | None = None) -> str | None:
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
    if card.exp_year >= now.year + 20:
        return "Check the expiry year."
    brand = TEST_CARDS[digits][0]
    wanted = 4 if brand == "amex" else 3
    if not (card.cvc.isdigit() and card.cvc.isascii() and len(card.cvc) == wanted):
        return f"Enter the {wanted}-digit security code."
    return None


def x_card_problem__mutmut_29(card: Card, now: datetime | None = None) -> str | None:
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
    if card.exp_year > now.year - 20:
        return "Check the expiry year."
    brand = TEST_CARDS[digits][0]
    wanted = 4 if brand == "amex" else 3
    if not (card.cvc.isdigit() and card.cvc.isascii() and len(card.cvc) == wanted):
        return f"Enter the {wanted}-digit security code."
    return None


def x_card_problem__mutmut_30(card: Card, now: datetime | None = None) -> str | None:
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
    if card.exp_year > now.year + 21:
        return "Check the expiry year."
    brand = TEST_CARDS[digits][0]
    wanted = 4 if brand == "amex" else 3
    if not (card.cvc.isdigit() and card.cvc.isascii() and len(card.cvc) == wanted):
        return f"Enter the {wanted}-digit security code."
    return None


def x_card_problem__mutmut_31(card: Card, now: datetime | None = None) -> str | None:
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
        return "XXCheck the expiry year.XX"
    brand = TEST_CARDS[digits][0]
    wanted = 4 if brand == "amex" else 3
    if not (card.cvc.isdigit() and card.cvc.isascii() and len(card.cvc) == wanted):
        return f"Enter the {wanted}-digit security code."
    return None


def x_card_problem__mutmut_32(card: Card, now: datetime | None = None) -> str | None:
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
        return "check the expiry year."
    brand = TEST_CARDS[digits][0]
    wanted = 4 if brand == "amex" else 3
    if not (card.cvc.isdigit() and card.cvc.isascii() and len(card.cvc) == wanted):
        return f"Enter the {wanted}-digit security code."
    return None


def x_card_problem__mutmut_33(card: Card, now: datetime | None = None) -> str | None:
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
        return "CHECK THE EXPIRY YEAR."
    brand = TEST_CARDS[digits][0]
    wanted = 4 if brand == "amex" else 3
    if not (card.cvc.isdigit() and card.cvc.isascii() and len(card.cvc) == wanted):
        return f"Enter the {wanted}-digit security code."
    return None


def x_card_problem__mutmut_34(card: Card, now: datetime | None = None) -> str | None:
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
    brand = None
    wanted = 4 if brand == "amex" else 3
    if not (card.cvc.isdigit() and card.cvc.isascii() and len(card.cvc) == wanted):
        return f"Enter the {wanted}-digit security code."
    return None


def x_card_problem__mutmut_35(card: Card, now: datetime | None = None) -> str | None:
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
    brand = TEST_CARDS[digits][1]
    wanted = 4 if brand == "amex" else 3
    if not (card.cvc.isdigit() and card.cvc.isascii() and len(card.cvc) == wanted):
        return f"Enter the {wanted}-digit security code."
    return None


def x_card_problem__mutmut_36(card: Card, now: datetime | None = None) -> str | None:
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
    wanted = None
    if not (card.cvc.isdigit() and card.cvc.isascii() and len(card.cvc) == wanted):
        return f"Enter the {wanted}-digit security code."
    return None


def x_card_problem__mutmut_37(card: Card, now: datetime | None = None) -> str | None:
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
    wanted = 4 if (brand == "amex") and False else 3
    if not (card.cvc.isdigit() and card.cvc.isascii() and len(card.cvc) == wanted):
        return f"Enter the {wanted}-digit security code."
    return None


def x_card_problem__mutmut_38(card: Card, now: datetime | None = None) -> str | None:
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
    wanted = 4 if (brand == "amex") or True else 3
    if not (card.cvc.isdigit() and card.cvc.isascii() and len(card.cvc) == wanted):
        return f"Enter the {wanted}-digit security code."
    return None


def x_card_problem__mutmut_39(card: Card, now: datetime | None = None) -> str | None:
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
    wanted = 5 if brand == "amex" else 3
    if not (card.cvc.isdigit() and card.cvc.isascii() and len(card.cvc) == wanted):
        return f"Enter the {wanted}-digit security code."
    return None


def x_card_problem__mutmut_40(card: Card, now: datetime | None = None) -> str | None:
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
    wanted = 4 if brand != "amex" else 3
    if not (card.cvc.isdigit() and card.cvc.isascii() and len(card.cvc) == wanted):
        return f"Enter the {wanted}-digit security code."
    return None


def x_card_problem__mutmut_41(card: Card, now: datetime | None = None) -> str | None:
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
    wanted = 4 if brand == "XXamexXX" else 3
    if not (card.cvc.isdigit() and card.cvc.isascii() and len(card.cvc) == wanted):
        return f"Enter the {wanted}-digit security code."
    return None


def x_card_problem__mutmut_42(card: Card, now: datetime | None = None) -> str | None:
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
    wanted = 4 if brand == "AMEX" else 3
    if not (card.cvc.isdigit() and card.cvc.isascii() and len(card.cvc) == wanted):
        return f"Enter the {wanted}-digit security code."
    return None


def x_card_problem__mutmut_43(card: Card, now: datetime | None = None) -> str | None:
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
    wanted = 4 if brand == "amex" else 4
    if not (card.cvc.isdigit() and card.cvc.isascii() and len(card.cvc) == wanted):
        return f"Enter the {wanted}-digit security code."
    return None


def x_card_problem__mutmut_44(card: Card, now: datetime | None = None) -> str | None:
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
    if (card.cvc.isdigit() and card.cvc.isascii() and len(card.cvc) == wanted):
        return f"Enter the {wanted}-digit security code."
    return None


def x_card_problem__mutmut_45(card: Card, now: datetime | None = None) -> str | None:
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
    if not (card.cvc.isdigit() and card.cvc.isascii() or len(card.cvc) == wanted):
        return f"Enter the {wanted}-digit security code."
    return None


def x_card_problem__mutmut_46(card: Card, now: datetime | None = None) -> str | None:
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
    if not (card.cvc.isdigit() or card.cvc.isascii() and len(card.cvc) == wanted):
        return f"Enter the {wanted}-digit security code."
    return None


def x_card_problem__mutmut_47(card: Card, now: datetime | None = None) -> str | None:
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
    if not (card.cvc.isdigit() and card.cvc.isascii() and len(card.cvc) != wanted):
        return f"Enter the {wanted}-digit security code."
    return None

mutants_x_card_problem__mutmut['_mutmut_orig'] = x_card_problem__mutmut_orig # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_1'] = x_card_problem__mutmut_1 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_2'] = x_card_problem__mutmut_2 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_3'] = x_card_problem__mutmut_3 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_4'] = x_card_problem__mutmut_4 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_5'] = x_card_problem__mutmut_5 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_6'] = x_card_problem__mutmut_6 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_7'] = x_card_problem__mutmut_7 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_8'] = x_card_problem__mutmut_8 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_9'] = x_card_problem__mutmut_9 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_10'] = x_card_problem__mutmut_10 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_11'] = x_card_problem__mutmut_11 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_12'] = x_card_problem__mutmut_12 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_13'] = x_card_problem__mutmut_13 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_14'] = x_card_problem__mutmut_14 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_15'] = x_card_problem__mutmut_15 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_16'] = x_card_problem__mutmut_16 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_17'] = x_card_problem__mutmut_17 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_18'] = x_card_problem__mutmut_18 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_19'] = x_card_problem__mutmut_19 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_20'] = x_card_problem__mutmut_20 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_21'] = x_card_problem__mutmut_21 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_22'] = x_card_problem__mutmut_22 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_23'] = x_card_problem__mutmut_23 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_24'] = x_card_problem__mutmut_24 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_25'] = x_card_problem__mutmut_25 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_26'] = x_card_problem__mutmut_26 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_27'] = x_card_problem__mutmut_27 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_28'] = x_card_problem__mutmut_28 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_29'] = x_card_problem__mutmut_29 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_30'] = x_card_problem__mutmut_30 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_31'] = x_card_problem__mutmut_31 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_32'] = x_card_problem__mutmut_32 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_33'] = x_card_problem__mutmut_33 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_34'] = x_card_problem__mutmut_34 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_35'] = x_card_problem__mutmut_35 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_36'] = x_card_problem__mutmut_36 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_37'] = x_card_problem__mutmut_37 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_38'] = x_card_problem__mutmut_38 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_39'] = x_card_problem__mutmut_39 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_40'] = x_card_problem__mutmut_40 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_41'] = x_card_problem__mutmut_41 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_42'] = x_card_problem__mutmut_42 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_43'] = x_card_problem__mutmut_43 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_44'] = x_card_problem__mutmut_44 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_45'] = x_card_problem__mutmut_45 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_46'] = x_card_problem__mutmut_46 # type: ignore # mutmut generated
mutants_x_card_problem__mutmut['x_card_problem__mutmut_47'] = x_card_problem__mutmut_47 # type: ignore # mutmut generated
mutants_x_charge__mutmut: MutantDict = {}  # type: ignore # mutmut generated


@_mutmut_mutated(mutants_x_charge__mutmut)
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


def x_charge__mutmut_orig(card: Card, amount_cents: int, delay_ms: int = 0) -> Charge:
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


def x_charge__mutmut_1(card: Card, amount_cents: int, delay_ms: int = 1) -> Charge:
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


def x_charge__mutmut_2(card: Card, amount_cents: int, delay_ms: int = 0) -> Charge:
    """Charge a test card, or raise the HTTPException a buyer should see.

    The card must already have passed card_problem(). `delay_ms` stands in for
    the round trip to a real processor.
    """
    if delay_ms:
        time.sleep(None)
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


def x_charge__mutmut_3(card: Card, amount_cents: int, delay_ms: int = 0) -> Charge:
    """Charge a test card, or raise the HTTPException a buyer should see.

    The card must already have passed card_problem(). `delay_ms` stands in for
    the round trip to a real processor.
    """
    if delay_ms:
        time.sleep(delay_ms * 1000)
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


def x_charge__mutmut_4(card: Card, amount_cents: int, delay_ms: int = 0) -> Charge:
    """Charge a test card, or raise the HTTPException a buyer should see.

    The card must already have passed card_problem(). `delay_ms` stands in for
    the round trip to a real processor.
    """
    if delay_ms:
        time.sleep(delay_ms / 1001)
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


def x_charge__mutmut_5(card: Card, amount_cents: int, delay_ms: int = 0) -> Charge:
    """Charge a test card, or raise the HTTPException a buyer should see.

    The card must already have passed card_problem(). `delay_ms` stands in for
    the round trip to a real processor.
    """
    if delay_ms:
        time.sleep(delay_ms / 1000)
    digits = None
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


def x_charge__mutmut_6(card: Card, amount_cents: int, delay_ms: int = 0) -> Charge:
    """Charge a test card, or raise the HTTPException a buyer should see.

    The card must already have passed card_problem(). `delay_ms` stands in for
    the round trip to a real processor.
    """
    if delay_ms:
        time.sleep(delay_ms / 1000)
    digits = normalize(None)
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


def x_charge__mutmut_7(card: Card, amount_cents: int, delay_ms: int = 0) -> Charge:
    """Charge a test card, or raise the HTTPException a buyer should see.

    The card must already have passed card_problem(). `delay_ms` stands in for
    the round trip to a real processor.
    """
    if delay_ms:
        time.sleep(delay_ms / 1000)
    digits = normalize(card.number)
    brand, outcome = None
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


def x_charge__mutmut_8(card: Card, amount_cents: int, delay_ms: int = 0) -> Charge:
    """Charge a test card, or raise the HTTPException a buyer should see.

    The card must already have passed card_problem(). `delay_ms` stands in for
    the round trip to a real processor.
    """
    if delay_ms:
        time.sleep(delay_ms / 1000)
    digits = normalize(card.number)
    brand, outcome = TEST_CARDS[digits]
    PAYMENTS.labels(None).inc()
    if outcome is not Outcome.APPROVED:
        status, message = DECLINES[outcome]
        raise HTTPException(status, message)
    return Charge(
        charge_id=f"ch_test_{secrets.token_hex(12)}",
        brand=brand,
        last4=digits[-4:],
        amount_cents=amount_cents,
    )


def x_charge__mutmut_9(card: Card, amount_cents: int, delay_ms: int = 0) -> Charge:
    """Charge a test card, or raise the HTTPException a buyer should see.

    The card must already have passed card_problem(). `delay_ms` stands in for
    the round trip to a real processor.
    """
    if delay_ms:
        time.sleep(delay_ms / 1000)
    digits = normalize(card.number)
    brand, outcome = TEST_CARDS[digits]
    PAYMENTS.labels(outcome.value).inc()
    if outcome is Outcome.APPROVED:
        status, message = DECLINES[outcome]
        raise HTTPException(status, message)
    return Charge(
        charge_id=f"ch_test_{secrets.token_hex(12)}",
        brand=brand,
        last4=digits[-4:],
        amount_cents=amount_cents,
    )


def x_charge__mutmut_10(card: Card, amount_cents: int, delay_ms: int = 0) -> Charge:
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
        status, message = None
        raise HTTPException(status, message)
    return Charge(
        charge_id=f"ch_test_{secrets.token_hex(12)}",
        brand=brand,
        last4=digits[-4:],
        amount_cents=amount_cents,
    )


def x_charge__mutmut_11(card: Card, amount_cents: int, delay_ms: int = 0) -> Charge:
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
        raise HTTPException(None, message)
    return Charge(
        charge_id=f"ch_test_{secrets.token_hex(12)}",
        brand=brand,
        last4=digits[-4:],
        amount_cents=amount_cents,
    )


def x_charge__mutmut_12(card: Card, amount_cents: int, delay_ms: int = 0) -> Charge:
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
        raise HTTPException(status, None)
    return Charge(
        charge_id=f"ch_test_{secrets.token_hex(12)}",
        brand=brand,
        last4=digits[-4:],
        amount_cents=amount_cents,
    )


def x_charge__mutmut_13(card: Card, amount_cents: int, delay_ms: int = 0) -> Charge:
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
        raise HTTPException(message)
    return Charge(
        charge_id=f"ch_test_{secrets.token_hex(12)}",
        brand=brand,
        last4=digits[-4:],
        amount_cents=amount_cents,
    )


def x_charge__mutmut_14(card: Card, amount_cents: int, delay_ms: int = 0) -> Charge:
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
        raise HTTPException(status, )
    return Charge(
        charge_id=f"ch_test_{secrets.token_hex(12)}",
        brand=brand,
        last4=digits[-4:],
        amount_cents=amount_cents,
    )


def x_charge__mutmut_15(card: Card, amount_cents: int, delay_ms: int = 0) -> Charge:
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
        charge_id=None,
        brand=brand,
        last4=digits[-4:],
        amount_cents=amount_cents,
    )


def x_charge__mutmut_16(card: Card, amount_cents: int, delay_ms: int = 0) -> Charge:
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
        brand=None,
        last4=digits[-4:],
        amount_cents=amount_cents,
    )


def x_charge__mutmut_17(card: Card, amount_cents: int, delay_ms: int = 0) -> Charge:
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
        last4=None,
        amount_cents=amount_cents,
    )


def x_charge__mutmut_18(card: Card, amount_cents: int, delay_ms: int = 0) -> Charge:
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
        amount_cents=None,
    )


def x_charge__mutmut_19(card: Card, amount_cents: int, delay_ms: int = 0) -> Charge:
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
        brand=brand,
        last4=digits[-4:],
        amount_cents=amount_cents,
    )


def x_charge__mutmut_20(card: Card, amount_cents: int, delay_ms: int = 0) -> Charge:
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
        last4=digits[-4:],
        amount_cents=amount_cents,
    )


def x_charge__mutmut_21(card: Card, amount_cents: int, delay_ms: int = 0) -> Charge:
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
        amount_cents=amount_cents,
    )


def x_charge__mutmut_22(card: Card, amount_cents: int, delay_ms: int = 0) -> Charge:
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
        )


def x_charge__mutmut_23(card: Card, amount_cents: int, delay_ms: int = 0) -> Charge:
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
        charge_id=f"ch_test_{secrets.token_hex(None)}",
        brand=brand,
        last4=digits[-4:],
        amount_cents=amount_cents,
    )


def x_charge__mutmut_24(card: Card, amount_cents: int, delay_ms: int = 0) -> Charge:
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
        charge_id=f"ch_test_{secrets.token_hex(13)}",
        brand=brand,
        last4=digits[-4:],
        amount_cents=amount_cents,
    )


def x_charge__mutmut_25(card: Card, amount_cents: int, delay_ms: int = 0) -> Charge:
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
        last4=digits[+4:],
        amount_cents=amount_cents,
    )


def x_charge__mutmut_26(card: Card, amount_cents: int, delay_ms: int = 0) -> Charge:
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
        last4=digits[-5:],
        amount_cents=amount_cents,
    )

mutants_x_charge__mutmut['_mutmut_orig'] = x_charge__mutmut_orig # type: ignore # mutmut generated
mutants_x_charge__mutmut['x_charge__mutmut_1'] = x_charge__mutmut_1 # type: ignore # mutmut generated
mutants_x_charge__mutmut['x_charge__mutmut_2'] = x_charge__mutmut_2 # type: ignore # mutmut generated
mutants_x_charge__mutmut['x_charge__mutmut_3'] = x_charge__mutmut_3 # type: ignore # mutmut generated
mutants_x_charge__mutmut['x_charge__mutmut_4'] = x_charge__mutmut_4 # type: ignore # mutmut generated
mutants_x_charge__mutmut['x_charge__mutmut_5'] = x_charge__mutmut_5 # type: ignore # mutmut generated
mutants_x_charge__mutmut['x_charge__mutmut_6'] = x_charge__mutmut_6 # type: ignore # mutmut generated
mutants_x_charge__mutmut['x_charge__mutmut_7'] = x_charge__mutmut_7 # type: ignore # mutmut generated
mutants_x_charge__mutmut['x_charge__mutmut_8'] = x_charge__mutmut_8 # type: ignore # mutmut generated
mutants_x_charge__mutmut['x_charge__mutmut_9'] = x_charge__mutmut_9 # type: ignore # mutmut generated
mutants_x_charge__mutmut['x_charge__mutmut_10'] = x_charge__mutmut_10 # type: ignore # mutmut generated
mutants_x_charge__mutmut['x_charge__mutmut_11'] = x_charge__mutmut_11 # type: ignore # mutmut generated
mutants_x_charge__mutmut['x_charge__mutmut_12'] = x_charge__mutmut_12 # type: ignore # mutmut generated
mutants_x_charge__mutmut['x_charge__mutmut_13'] = x_charge__mutmut_13 # type: ignore # mutmut generated
mutants_x_charge__mutmut['x_charge__mutmut_14'] = x_charge__mutmut_14 # type: ignore # mutmut generated
mutants_x_charge__mutmut['x_charge__mutmut_15'] = x_charge__mutmut_15 # type: ignore # mutmut generated
mutants_x_charge__mutmut['x_charge__mutmut_16'] = x_charge__mutmut_16 # type: ignore # mutmut generated
mutants_x_charge__mutmut['x_charge__mutmut_17'] = x_charge__mutmut_17 # type: ignore # mutmut generated
mutants_x_charge__mutmut['x_charge__mutmut_18'] = x_charge__mutmut_18 # type: ignore # mutmut generated
mutants_x_charge__mutmut['x_charge__mutmut_19'] = x_charge__mutmut_19 # type: ignore # mutmut generated
mutants_x_charge__mutmut['x_charge__mutmut_20'] = x_charge__mutmut_20 # type: ignore # mutmut generated
mutants_x_charge__mutmut['x_charge__mutmut_21'] = x_charge__mutmut_21 # type: ignore # mutmut generated
mutants_x_charge__mutmut['x_charge__mutmut_22'] = x_charge__mutmut_22 # type: ignore # mutmut generated
mutants_x_charge__mutmut['x_charge__mutmut_23'] = x_charge__mutmut_23 # type: ignore # mutmut generated
mutants_x_charge__mutmut['x_charge__mutmut_24'] = x_charge__mutmut_24 # type: ignore # mutmut generated
mutants_x_charge__mutmut['x_charge__mutmut_25'] = x_charge__mutmut_25 # type: ignore # mutmut generated
mutants_x_charge__mutmut['x_charge__mutmut_26'] = x_charge__mutmut_26 # type: ignore # mutmut generated
mutants_x_void__mutmut: MutantDict = {}  # type: ignore # mutmut generated


@_mutmut_mutated(mutants_x_void__mutmut)
def void(charge: Charge) -> None:
    """Cancel an approved charge whose order then failed, so the buyer isn't
    charged for nothing. A real processor would release the authorization."""
    PAYMENTS.labels("voided").inc()


def x_void__mutmut_orig(charge: Charge) -> None:
    """Cancel an approved charge whose order then failed, so the buyer isn't
    charged for nothing. A real processor would release the authorization."""
    PAYMENTS.labels("voided").inc()


def x_void__mutmut_1(charge: Charge) -> None:
    """Cancel an approved charge whose order then failed, so the buyer isn't
    charged for nothing. A real processor would release the authorization."""
    PAYMENTS.labels(None).inc()


def x_void__mutmut_2(charge: Charge) -> None:
    """Cancel an approved charge whose order then failed, so the buyer isn't
    charged for nothing. A real processor would release the authorization."""
    PAYMENTS.labels("XXvoidedXX").inc()


def x_void__mutmut_3(charge: Charge) -> None:
    """Cancel an approved charge whose order then failed, so the buyer isn't
    charged for nothing. A real processor would release the authorization."""
    PAYMENTS.labels("VOIDED").inc()

mutants_x_void__mutmut['_mutmut_orig'] = x_void__mutmut_orig # type: ignore # mutmut generated
mutants_x_void__mutmut['x_void__mutmut_1'] = x_void__mutmut_1 # type: ignore # mutmut generated
mutants_x_void__mutmut['x_void__mutmut_2'] = x_void__mutmut_2 # type: ignore # mutmut generated
mutants_x_void__mutmut['x_void__mutmut_3'] = x_void__mutmut_3 # type: ignore # mutmut generated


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
