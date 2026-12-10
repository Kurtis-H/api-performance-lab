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
    # Words that mean the question is about something this article doesn't cover,
    # such as resetting a password for the sign-in article.
    not_for: frozenset[str] = frozenset()
    # Two-word phrases that point here, such as "back out".
    phrases: tuple[str, ...] = ()


def _article(
    id: str, title: str, body: str, keywords: str, not_for: str = "", phrases: str = ""
) -> Article:
    return Article(
        id,
        title,
        body,
        frozenset(_stem(k) for k in keywords.split()),
        frozenset(_stem(w) for w in not_for.split()),
        tuple(p.strip() for p in phrases.split(",") if p.strip()),
    )


def _stem(word: str) -> str:
    """A crude stem, enough for a help center: refunds, refunded -> refund; logged -> log."""
    w = word.lower().removesuffix("'s")
    for suffix in ("ing", "ed", "es", "s"):
        if len(w) > len(suffix) + 2 and w.endswith(suffix):
            w = w[: -len(suffix)]
            break
    if len(w) > 3 and w[-1] == w[-2]:  # logged -> logg -> log
        w = w[:-1]
    return w


ARTICLES: tuple[Article, ...] = (
    _article(
        "cancel-refund",
        "Cancelling an order",
        "You can cancel an order yourself for a full refund until 24 hours before its "
        "earliest event, from My orders. An order of merch only can be cancelled at any time. "
        "The refund goes back to how you paid.",
        "cancel cancelling cancellation refund refunds money back return deadline cash",
        phrases="back out, money back",
    ),
    _article(
        "holds",
        "Holding seats",
        "You can hold seats for 10 minutes while you decide, and renew the hold, up to 20 "
        "minutes from your first hold on that event. After that, holds for that event are "
        "paused for 10 minutes.",
        "hold holds holding reserve reserved timer minutes keep let release expire time",
    ),
    _article(
        "seat-limit",
        "How many seats you can buy",
        "Each buyer can have at most 10 seats for one event, counting seats bought and held.",
        "limit maximum max most many cap seats tickets buy",
        not_for="swap change move upgrade transfer parking",
    ),
    _article(
        "promo-codes",
        "Promo codes",
        "One promo code per order. Codes are not case sensitive. After 5 codes that can't be "
        "used, wait 10 minutes before trying another.",
        "promo code codes discount coupon voucher",
        not_for="student senior military group",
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
        not_for="forgot forgotten reset recover lost change",
    ),
)

_WORD = re.compile(r"[a-z]+")


# Words too common to point at one article on their own: "seats" alone could be holds,
# the seat limit or a swap. They count half.
WEAK = frozenset(
    _stem(w)
    for w in ["seats", "tickets", "buy", "back", "keep", "many", "help", "account", "time", "money"]
)
# Enough to answer from an article: one clear keyword, or a close misspelling of one.
# One weak word alone isn't.
THRESHOLD = 0.9


def _close(a: str, b: str) -> bool:
    """One letter added, dropped or changed: hld -> hold, refnd -> refund."""
    if abs(len(a) - len(b)) > 1 or min(len(a), len(b)) < 3:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b, strict=True)) == 1
    short, long_ = sorted((a, b), key=len)
    return any(long_[:i] + long_[i + 1 :] == short for i in range(len(long_)))


def matches(question: str, article: Article) -> dict[str, float]:
    """The question's words that point to this article, with how much each counts."""
    text = question.lower()
    words = {_stem(w) for w in _WORD.findall(text)}
    if words & article.not_for:
        return {}
    found: dict[str, float] = {}
    for w in words:
        if w in article.keywords:
            found[w] = 0.5 if w in WEAK else 1.0
        elif len(w) >= 6 and any(k in w for k in article.keywords if len(k) >= 4):
            found[w] = 1.0  # run together: "promocode"
        elif any(_close(w, k) for k in article.keywords - WEAK if len(k) >= 4):
            found[w] = 0.9  # a typo, of a clear keyword only: "sea" isn't "seat"
    for phrase in article.phrases:
        if phrase in text:
            found[phrase] = 1.0
    return found


def search(question: str, limit: int = 2) -> list[Article]:
    """The articles the question points to most clearly, best first; none below the threshold."""
    scored = [(sum(matches(question, a).values()), a) for a in ARTICLES]
    scored = [(score, a) for score, a in scored if score >= THRESHOLD]
    scored.sort(key=lambda pair: -pair[0])
    return [a for _, a in scored[:limit]]
