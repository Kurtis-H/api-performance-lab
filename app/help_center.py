"""The help center: the only policies the support chatbot may state.

Each article is what a support agent would say, with the API's real rules
(the numbers here are checked against the code by tests/unit/test_chat.py).
The chatbot answers from these articles and the buyer's own orders, and
nothing else: a number in a reply that isn't in one of them is treated as
made up (app/chat.py).
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Article:
    id: str
    title: str
    body: str
    keywords: frozenset[str]


def _article(id: str, title: str, body: str, keywords: str) -> Article:
    return Article(id, title, body, frozenset(keywords.split()))


ARTICLES: tuple[Article, ...] = (
    _article(
        "cancel-refund",
        "Cancelling an order",
        "You can cancel an order yourself for a full refund until 24 hours before its "
        "earliest event, from My orders. An order of merch only can be cancelled at any time. "
        "The refund goes back to how you paid.",
        "cancel cancelling cancellation refund refunds money back return deadline",
    ),
    _article(
        "holds",
        "Holding seats",
        "You can hold seats for 10 minutes while you decide, and renew the hold, up to 20 "
        "minutes from your first hold on that event. After that, holds for that event are "
        "paused for 10 minutes.",
        "hold holds holding reserve reserved timer minutes keep",
    ),
    _article(
        "seat-limit",
        "How many seats you can buy",
        "Each buyer can have at most 10 seats for one event, counting seats bought and held.",
        "limit maximum max many seats tickets buy",
    ),
    _article(
        "promo-codes",
        "Promo codes",
        "One promo code per order. Codes are not case sensitive. After 5 codes that can't be "
        "used, wait 10 minutes before trying another.",
        "promo code codes discount coupon voucher",
    ),
    _article(
        "card-payment",
        "Paying by card",
        "This demo takes test cards only, such as 4242 4242 4242 4242, with any future expiry "
        "date. Never enter a real card. Only the card's brand and last 4 digits are kept.",
        "card pay payment paying credit debit visa declined charge charged",
    ),
    _article(
        "shipping",
        "Shipping merch",
        "Merch is shipped to a US address you give at checkout. Tickets and add-ons such as "
        "parking aren't shipped.",
        "ship shipping shipped deliver delivery address merch poster shirt",
    ),
    _article(
        "contact",
        "Contacting support",
        "Support can look up an order by its reference, such as BK-7Q4M-2X9C, which is on "
        "your order page. Include it when you contact support.",
        "contact support human agent person reference help phone email",
    ),
    _article(
        "sign-in",
        "Signing in",
        "Sign in with your email and password. A session lasts 12 hours, and signing out ends "
        "it. Passwords are 12 to 128 characters.",
        "sign signin login log password account session",
    ),
)

BY_ID = {a.id: a for a in ARTICLES}

_WORD = re.compile(r"[a-z]+")


def search(question: str, limit: int = 2) -> list[Article]:
    """The articles that share the most keywords with the question; none below one match."""
    words = set(_WORD.findall(question.lower()))
    scored = [(len(words & a.keywords), a) for a in ARTICLES]
    scored = [(score, a) for score, a in scored if score > 0]
    scored.sort(key=lambda pair: -pair[0])
    return [a for _, a in scored[:limit]]
