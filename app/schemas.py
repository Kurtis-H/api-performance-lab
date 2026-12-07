"""Request and response shapes. Requests reject unknown fields (mass assignment)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field
from pydantic.json_schema import JsonDict

from app.db import DEFAULT_TIME_ZONE


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EventOut(BaseModel):
    id: int
    name: str
    venue: str
    starts_at: datetime
    # The venue's IANA time zone, such as America/Denver: show starts_at in it.
    time_zone: str
    available_seats: int


class EventPage(BaseModel):
    items: list[EventOut]
    total: int
    limit: int | None
    offset: int


class SeatOut(BaseModel):
    id: int
    label: str
    price_cents: int
    status: str
    section: str = Field(description='The price tier the seat is in, such as "Orchestra".')
    row: str = Field(description='The row, such as "A". Rows run on across sections.')
    number: int | None = Field(description="The seat's number in its row.")


class SeatPage(BaseModel):
    items: list[SeatOut]
    limit: int | None
    offset: int


class EventStats(BaseModel):
    event_id: int
    seats_total: int
    seats_sold: int
    revenue_cents: int


# 2**53 is the largest integer every JSON parser holds exactly.
MAX_JSON_INT = 2**53


def _whole_number(value: object) -> object:
    """Accept 3 and 3.0 (JSON Schema treats both as integers); refuse true/false and "3".

    Pydantic's default would quietly turn true into 1 and "3" into 3.
    """
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError("must be a whole number")
    if isinstance(value, float):
        if not value.is_integer():
            raise ValueError("must be a whole number")
        return int(value)
    return value


WholeNumber = BeforeValidator(_whole_number)
SeatId = Annotated[int, Field(ge=1, le=MAX_JSON_INT), WholeNumber]
# Postgres refuses NUL characters in text, so reject them up front.
SafeText = Annotated[str, Field(min_length=1, max_length=200, pattern=r"^[^\x00]+$")]


def _require_text(value: object) -> object:
    # Pydantic would otherwise read a bare number as a Unix timestamp.
    if not isinstance(value, str):
        raise ValueError("must be an ISO 8601 date-time string")
    return value


IsoDateTime = Annotated[datetime, BeforeValidator(_require_text)]


# Where a venue is. The app sells US events (shipping and addresses are US-only),
# so the zones are the US ones, by their IANA names. A closed list keeps the
# OpenAPI schema exact: anything it allows, the API accepts.
TimeZoneName = Literal[
    "America/New_York",
    "America/Chicago",
    "America/Denver",
    "America/Phoenix",
    "America/Los_Angeles",
    "America/Anchorage",
    "Pacific/Honolulu",
]


PromoCodeText = Annotated[str, Field(pattern=r"^[A-Za-z0-9-]{3,20}$")]
# Products and events have Postgres integer ids: anything larger can't exist,
# and sent to the database it would be an error (a 500), not a 404.
MAX_INT_ID = 2**31 - 1
ProductId = Annotated[int, Field(ge=1, le=MAX_INT_ID), WholeNumber]


class ProductLineIn(StrictModel):
    product_id: ProductId
    quantity: Annotated[int, Field(ge=1, le=10), WholeNumber]


CARD_NOTE = (
    "Test cards only, such as 4242 4242 4242 4242 (docs/payments.md lists them all). "
    "Never stored: the order keeps only the brand and last four digits."
)


class CardIn(StrictModel):
    """A card to pay with. Required when card checkout is on for you (the card_checkout flag)."""

    # Checked by the app (app.payments.card_problem) so a refusal can say why
    # in words, as 400. The text limits keep the fuzzer's strings sensible.
    number: str = Field(
        min_length=1,
        max_length=30,
        description=CARD_NOTE + " Spaces and dashes are ignored.",
        examples=["4242 4242 4242 4242"],
    )
    exp_month: Annotated[int, Field(ge=1, le=12), WholeNumber]
    exp_year: Annotated[int, Field(ge=2000, le=2100), WholeNumber]
    cvc: str = Field(
        min_length=1,
        max_length=10,
        description="The security code: 3 digits, or 4 for American Express.",
        examples=["123"],
    )


# Characters that break a line or control a terminal, in ASCII and in Unicode:
# C0 and C1 controls (CR, LF, NEL among them), and Unicode's line and paragraph
# separators. ASCII's alone weren't enough (pentest BP-15): Python's
# splitlines(), label printers and mail clients break a line at U+2028 too.
LINE_BREAKS_AND_CONTROLS = r"\x00-\x1f\x7f-\x9f" + "\u2028\u2029"
# Printable text with something other than spaces in it: an address goes on a
# label and in emails, where a line break or control character could forge a line.
ADDRESS_PATTERN = (
    rf"^[^{LINE_BREAKS_AND_CONTROLS}]*"
    rf"[^\s{LINE_BREAKS_AND_CONTROLS}]"
    rf"[^{LINE_BREAKS_AND_CONTROLS}]*$"
)
AddressText = Annotated[str, Field(min_length=1, max_length=100, pattern=ADDRESS_PATTERN)]


class ShippingAddressIn(StrictModel):
    """Where merch is sent. Required for an order with merch when card checkout is on."""

    name: AddressText
    line1: AddressText = Field(description="Street address.")
    line2: AddressText | None = Field(default=None, description="Apartment, suite and so on.")
    city: Annotated[str, Field(min_length=1, max_length=60, pattern=ADDRESS_PATTERN)]
    state: str = Field(
        min_length=2, max_length=2, description="Two-letter US state code, such as UT."
    )
    postal_code: str = Field(
        min_length=5, max_length=10, description="ZIP code: 12345 or 12345-6789."
    )
    country: Literal["US"] = Field(default="US", description="US addresses only, for now.")


class SeatQuoteIn(StrictModel):
    """Seats, with any products alongside."""

    seat_ids: list[SeatId] = Field(min_length=1, max_length=10)
    products: list[ProductLineIn] = Field(default_factory=list, max_length=10)
    promo_code: PromoCodeText | None = None


class ShopQuoteIn(StrictModel):
    """Products only, such as merch, with no seats."""

    seat_ids: list[SeatId] = Field(default_factory=list, max_length=0)
    products: list[ProductLineIn] = Field(min_length=1, max_length=10)
    promo_code: PromoCodeText | None = None


# A quote is only a price: it takes no card or address.
QuoteIn = SeatQuoteIn | ShopQuoteIn


class SeatOrderIn(SeatQuoteIn):
    """Seats, with any products alongside."""

    payment: CardIn | None = None
    shipping_address: ShippingAddressIn | None = None


class ShopOrderIn(ShopQuoteIn):
    """Products only, such as merch, with no seats."""

    payment: CardIn | None = None
    shipping_address: ShippingAddressIn | None = None


# An order has seats, products or both. Prices always come from the server:
# unknown fields such as price_cents are refused.
OrderIn = SeatOrderIn | ShopOrderIn


class HoldIn(StrictModel):
    seat_ids: list[SeatId] = Field(min_length=1, max_length=10)


class HoldOut(BaseModel):
    event_id: int
    seat_ids: list[int] = Field(description="The seats you hold, in seating order.")
    expires_at: datetime = Field(description="When the hold ends and the seats are free again.")


class WebhookIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(
        min_length=8,
        max_length=500,
        # A host name, an optional port up to 65535, then a path. No IP
        # literals: partners have names, and a name is what TLS checks.
        # Each DNS label is 1 to 63 characters, with no empty ones ("a..b").
        pattern=r"^https?://[A-Za-z0-9][A-Za-z0-9\-]{0,62}(\.[A-Za-z0-9\-]{1,63})*"
        r"(:([1-9][0-9]{0,3}|[1-5][0-9]{4}|6[0-4][0-9]{3}|65[0-4][0-9]{2}|655[0-2][0-9]|6553[0-5]))?"
        r"(/[^\s]*)?$",
        description="https only, to a host name that resolves to public addresses (http "
        "is refused unless the server allows private addresses, for local testing). No IP "
        "address, user name or password.",
    )
    events: list[Literal["order.placed", "order.cancelled"]] = Field(min_length=1, max_length=2)


class WebhookOut(BaseModel):
    id: int
    url: str
    events: list[str]
    active: bool
    created_at: datetime


class WebhookCreated(WebhookOut):
    secret: str = Field(
        description="Verify each delivery's webhook-signature with this. Shown once, now."
    )


class WebhookDeliveryOut(BaseModel):
    id: str = Field(description="The webhook-id header; the same on every retry.")
    event_type: str
    created_at: datetime
    attempts: int
    delivered_at: datetime | None
    gave_up_at: datetime | None
    next_attempt_at: datetime | None
    last_status: int | None
    last_error: str | None


class WaitlistOffer(BaseModel):
    seat_id: int
    seat_label: str = Field(description="Such as R4-12.")
    expires_at: datetime = Field(description="Buy it with POST /orders before then.")


class WaitlistOut(BaseModel):
    event_id: int
    status: Literal["waiting", "offered", "bought", "expired", "left"] = Field(
        description="waiting for a seat; offered one (held for you, see offer); or how "
        "your last place in line ended."
    )
    position: int | None = Field(
        None, description="While waiting: 1 means you're next. Null otherwise."
    )
    offer: WaitlistOffer | None = None


class ProductOut(BaseModel):
    id: int
    event_id: int | None = Field(description="The event this is an add-on for; null for merch.")
    name: str
    description: str
    category: str = Field(description='"parking", "food", "merch" and so on.')
    price_cents: int
    stock_left: int | None = Field(description="How many are left; null means no limit.")
    max_per_order: int


class ProductIn(StrictModel):
    event_id: Annotated[int, Field(ge=1, le=MAX_INT_ID), WholeNumber] | None = None
    name: Annotated[str, Field(min_length=1, max_length=80, pattern=r"^[^\x00]+$")]
    description: Annotated[str, Field(max_length=200, pattern=r"^[^\x00]*$")] = ""
    category: Annotated[str, Field(pattern=r"^[a-z]{3,20}$")]
    price_cents: Price
    stock: Annotated[int, Field(ge=0, le=1_000_000), WholeNumber] | None = None
    max_per_order: Annotated[int, Field(ge=1, le=10), WholeNumber] = 10


class _PromoBase(StrictModel):
    code: Annotated[str, Field(pattern=r"^[A-Z0-9-]{3,20}$")]
    applies_to: Annotated[str, Field(pattern="^(all|seats|products)$")] = "all"
    min_total_cents: Annotated[int, Field(ge=0, le=10_000_000), WholeNumber] = 0
    max_uses: Annotated[int, Field(ge=1, le=1_000_000), WholeNumber] | None = None
    expires_at: IsoDateTime | None = None


class PercentPromoIn(_PromoBase):
    percent_off: Annotated[int, Field(ge=1, le=100), WholeNumber]


class AmountPromoIn(_PromoBase):
    amount_off_cents: Annotated[int, Field(ge=1, le=1_000_000), WholeNumber]


# A promo code takes a percentage or an amount off, never both.
PromoIn = PercentPromoIn | AmountPromoIn


class OrderProductOut(BaseModel):
    product_id: int
    name: str
    quantity: int
    price_cents: int = Field(description="The unit price paid.")


class Quote(BaseModel):
    """What an order would cost, before it's placed."""

    seats_cents: int
    products_cents: int
    subtotal_cents: int
    discount_cents: int
    total_cents: int
    promo_code: str | None


class OrderItemOut(BaseModel):
    seat_id: int
    label: str = Field(description='The seat as buyers know it, such as "R3-12".')
    price_cents: int


class PaymentOut(BaseModel):
    """How an order was paid. Only these two details of a card are ever kept."""

    brand: str = Field(examples=["visa"])
    last4: str = Field(examples=["4242"])


class ShippingAddressOut(BaseModel):
    name: str
    line1: str
    line2: str | None = None
    city: str
    state: str
    postal_code: str
    country: str


class OrderOut(BaseModel):
    id: int
    reference: str = Field(
        description="What the buyer quotes to support, such as BK-7Q4M-2X9C.",
        examples=["BK-7Q4M-2X9C"],
    )
    total_cents: int = Field(description="What was paid: seats and products, less any discount.")
    created_at: datetime
    items: list[OrderItemOut] = Field(description="The seats.")
    products: list[OrderProductOut] = Field(default_factory=list)
    discount_cents: int = 0
    promo_code: str | None = None
    status: Literal["paid", "cancelled"] = "paid"
    cancel_by: datetime | None = Field(
        default=None,
        description="Cancel before this for a full refund: 24 hours before the order's "
        "earliest event. Null when there's no deadline (merch only).",
    )
    cancelled_at: datetime | None = None
    refund_cents: int = Field(default=0, description="Refunded on cancelling: the full total.")
    payment: PaymentOut | None = Field(
        default=None,
        description="The card paid with; null for orders placed without card checkout.",
    )
    shipping_address: ShippingAddressOut | None = Field(
        default=None, description="Where the merch goes; null when nothing is shipped."
    )


class OrderPage(BaseModel):
    items: list[OrderOut]
    limit: int
    offset: int


# ------------------------------------------------------------- support console


class SupportCancelIn(StrictModel):
    reason: str = Field(
        min_length=3,
        max_length=200,
        # Text only: a NUL byte can't be stored (the fuzzer found that one).
        pattern=r"^[^\x00-\x08\x0b\x0c\x0e-\x1f\x7f]*$",
        description="Why support is cancelling, such as what the buyer asked for. Kept in the "
        "audit log.",
    )


class SupportBuyer(BaseModel):
    id: int
    name: str


class SupportOrderOut(OrderOut):
    """An order as support sees it: the buyer's order, plus who the buyer is."""

    buyer: SupportBuyer


class SupportOrderSummary(BaseModel):
    id: int
    reference: str
    total_cents: int
    created_at: datetime
    seat_count: int
    product_count: int = Field(description="Units of products, not lines.")
    promo_code: str | None
    status: Literal["paid", "cancelled"]


class SupportHoldOut(BaseModel):
    event_id: int
    event_name: str
    seat_id: int
    label: str
    expires_at: datetime


class SupportBuyerOut(BaseModel):
    id: int
    name: str
    order_count: int
    orders: list[SupportOrderSummary] = Field(description="The 20 most recent, newest first.")
    holds: list[SupportHoldOut] = Field(description="Holds that haven't expired yet.")


class AuditEntryOut(BaseModel):
    id: int
    actor_id: int
    actor_name: str
    action: str = Field(
        description='"order_lookup", "buyer_lookup", a cancel by support, or "flag_change".'
    )
    target: str = Field(
        description="What was looked up or changed: a reference, a buyer id, a flag."
    )
    found: bool
    note: str | None = Field(
        description="For a cancellation, the reason support gave; "
        "for a flag, what it changed from and to."
    )
    created_at: datetime


class AuditPage(BaseModel):
    items: list[AuditEntryOut]
    limit: int
    offset: int


MAX_SEATS_PER_EVENT = 1000
# Theater row letters: I and O are skipped, as they're easy to misread as 1 and 0.
ROW_LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ"
MAX_SECTIONS = 4
MAX_ROWS_PER_SECTION = 6
MAX_SEATS_PER_ROW = 40
# The bounds are chosen so that every layout the spec allows fits: there are
# enough row letters, and no event goes over the seat limit. That keeps the
# OpenAPI spec the whole contract, with no hidden rules for clients to trip on.
assert len(ROW_LETTERS) >= MAX_SECTIONS * MAX_ROWS_PER_SECTION
assert MAX_SECTIONS * MAX_ROWS_PER_SECTION * MAX_SEATS_PER_ROW <= MAX_SEATS_PER_EVENT

Price = Annotated[int, Field(ge=0, le=1_000_000), WholeNumber]


class SectionIn(StrictModel):
    """One price tier of a venue: a block of rows, all at one price."""

    name: Annotated[str, Field(min_length=1, max_length=40, pattern=r"^[^\x00]+$")]
    rows: Annotated[int, Field(ge=1, le=MAX_ROWS_PER_SECTION), WholeNumber]
    seats_per_row: Annotated[int, Field(ge=1, le=MAX_SEATS_PER_ROW), WholeNumber]
    price_cents: Price


class SimpleEventIn(StrictModel):
    """An event with one block of seats at one price, in row "S"."""

    name: SafeText
    venue: SafeText
    starts_at: IsoDateTime
    time_zone: TimeZoneName = DEFAULT_TIME_ZONE
    seats: Annotated[int, Field(ge=1, le=MAX_SEATS_PER_EVENT), WholeNumber]
    price_cents: Price


class LayoutEventIn(StrictModel):
    """An event with a venue layout: sections front to back, each a price tier.

    Row letters run on across sections, so the second section starts where the
    first ended.
    """

    name: SafeText
    venue: SafeText
    starts_at: IsoDateTime
    time_zone: TimeZoneName = DEFAULT_TIME_ZONE
    sections: Annotated[list[SectionIn], Field(min_length=1, max_length=MAX_SECTIONS)]


# Unknown fields are refused, so a body matches exactly one of the two shapes.
EventIn = SimpleEventIn | LayoutEventIn


class EventCreated(BaseModel):
    id: int
    seats: int


class Problem(BaseModel):
    detail: str


class HealthOut(BaseModel):
    status: str
    bugs: list[str]


class FlagOut(BaseModel):
    name: str
    description: str
    enabled: bool
    # The share of signed-in buyers who get it, when enabled. At 100 everyone
    # does, including visitors who aren't signed in.
    rollout_percent: int


class FlagIn(StrictModel):
    enabled: bool
    rollout_percent: int = Field(ge=0, le=100)


# Surrounding spaces are allowed (they are trimmed); none inside.
# No control characters anywhere: Postgres can't store a NUL byte in text, and
# the contract fuzzing found that one took sign-up and sign-in down with a 500.
EMAIL_PATTERN = r"^[ \t]*[^@\s\x00-\x1f\x7f]+@[^@\s\x00-\x1f\x7f]+\.[^@\s\x00-\x1f\x7f]+[ \t]*$"
NO_CONTROL_CHARACTERS = r"^[^\x00-\x1f\x7f]*$"


class LoginIn(StrictModel):
    email: str = Field(max_length=254, pattern=NO_CONTROL_CHARACTERS)
    # Checked against the stored hash, never against rules: a long password
    # is still refused at 1,000 characters so a request can't make the hash slow.
    password: str = Field(min_length=1, max_length=1000)


# The spec states the length rule a new password must meet. The app checks it
# itself (app.auth.password_problem) so it can answer 400 with a reason a person
# can act on, instead of a 422 validation error.
NEW_PASSWORD: JsonDict = {
    "minLength": 12,
    "maxLength": 128,
    "description": "12 to 128 characters; not a common password and not your email.",
}


class RegisterIn(StrictModel):
    email: str = Field(max_length=254, pattern=EMAIL_PATTERN)
    password: str = Field(min_length=1, max_length=1000, json_schema_extra=NEW_PASSWORD)
    name: str = Field(min_length=1, max_length=100, pattern=rf"^[^{LINE_BREAKS_AND_CONTROLS}]+$")


class SignupOut(BaseModel):
    # The same for every sign-up that passes the password rules, so it doesn't
    # tell whether the email already has an account (pentest BP-13).
    detail: str


class SignupConfirmIn(StrictModel):
    # From the link or the code in the sign-up email.
    token: str = Field(min_length=20, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")


class PasswordChangeIn(StrictModel):
    current_password: str = Field(min_length=1, max_length=1000)
    new_password: str = Field(min_length=1, max_length=1000, json_schema_extra=NEW_PASSWORD)


class AccountOut(BaseModel):
    id: int
    name: str
    email: str | None
    is_support: bool


class SessionOut(BaseModel):
    # Send as "Authorization: Bearer <token>". Shown once; only its hash is kept.
    token: str
    expires_at: datetime
    user: AccountOut


class ChatIn(StrictModel):
    message: str = Field(
        min_length=1,
        max_length=500,
        # At least one character a person can see: not a space, a control,
        # or a zero-width character (a message of only those says nothing).
        pattern=rf"^[^{LINE_BREAKS_AND_CONTROLS}]*"
        rf"[^\s{LINE_BREAKS_AND_CONTROLS}\u200b-\u200d\u2060\ufeff]"
        rf"[^{LINE_BREAKS_AND_CONTROLS}]*$",
        description="One question, on one line.",
        examples=["How long is a hold?"],
    )


class ChatSource(BaseModel):
    id: str = Field(examples=["holds"])
    title: str = Field(examples=["Holding seats"])


class ChatOut(BaseModel):
    """The assistant's reply, already checked by the guardrails."""

    reply: str
    sources: list[ChatSource] = Field(
        description="The help articles the reply could draw on.", default_factory=list
    )
    guarded: bool = Field(
        default=False, description="True when a guardrail changed or replaced the reply."
    )
