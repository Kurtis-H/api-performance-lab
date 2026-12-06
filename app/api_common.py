"""Building blocks the routes share: limits, metrics, response shapes, and the
helpers that turn database rows into API responses."""

import functools
import smtplib
import time
from collections import Counter as Tally
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Annotated, Any, ParamSpec, TypeVar

from fastapi import HTTPException, Path, Query
from prometheus_client import Counter, Gauge, Histogram
from sqlalchemy import exc as sa_exc
from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased

from app import mail
from app.config import Settings
from app.db import (
    Event,
    Order,
    OrderItem,
    OrderProduct,
    Product,
    Seat,
    SeatHold,
    User,
)
from app.rules import CANCEL_WINDOW
from app.schemas import (
    MAX_JSON_INT,
    ROW_LETTERS,
    EventIn,
    EventOut,
    OrderItemOut,
    OrderOut,
    OrderProductOut,
    PaymentOut,
    Problem,
    ProductOut,
    ShippingAddressOut,
    SimpleEventIn,
)

MAX_PAGE = 100
DEFAULT_PAGE = 20
MAX_ID = 2**31 - 1  # ids are Postgres integers; larger values would be a 500

# ------------------------------------------------------------------- metrics
# Module level so creating several apps in one process (tests) doesn't
# register the same metric twice.

HTTP_REQUESTS = Counter("http_requests_total", "HTTP requests", ["method", "route", "status"])
HTTP_LATENCY = Histogram(
    "http_request_duration_seconds",
    "Request latency",
    ["method", "route"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)
DB_QUERIES = Histogram(
    "db_queries_per_request",
    "SQL statements run per request",
    ["route"],
    buckets=(1, 2, 3, 5, 10, 20, 50, 100, 250),
)
STATS_RECOMPUTES = Counter("stats_recomputes_total", "Times the event stats report was computed")
DEBUG_BUFFER_ENTRIES = Gauge("debug_buffer_entries", "Seat maps held in the debug buffer")
ORDERS_CREATED = Counter("orders_created_total", "Orders placed")
ORDER_CONFLICTS = Counter("order_conflicts_total", "Orders refused because a seat was taken")
RATE_LIMITED = Counter("rate_limited_total", "Requests refused by the rate limiter")
AUTH_THROTTLED = Counter(
    "auth_throttled_total", "Requests refused after too many failed authentications"
)
LOGIN_FAILURES = Counter("login_failures_total", "Sign-ins refused for a wrong email or password")
BUYER_CAP_HIT = Counter("buyer_cap_refusals_total", "Orders refused by the per-buyer seat cap")
PROMO_USES = Counter("promo_uses_total", "Orders placed with a promo code")
REFUNDS = Counter("refunds_total", "Orders cancelled and refunded")
HOLD_LIMIT_HIT = Counter("hold_limit_refusals_total", "Holds refused by the hold time limit")
PROMO_GUESSES_BLOCKED = Counter(
    "promo_guesses_blocked_total", "Promo codes refused because too many were tried"
)
HOLDS_PLACED = Counter("holds_placed_total", "Seat holds placed or replaced")
HOLD_CONFLICTS = Counter(
    "hold_conflicts_total", "Holds and orders refused because another buyer held a seat"
)
DB_UNAVAILABLE = Counter(
    "db_unavailable_total", "Requests answered 503 because the database failed or timed out"
)

# Database failures that say nothing about the request itself: the database
# is unreachable, dropped the connection, or hit a time limit (resilience-lab
# RL-01, RL-02). They're answered 503 with Retry-After, not 500.
DATABASE_UNAVAILABLE_ERRORS = (
    sa_exc.OperationalError,
    sa_exc.InterfaceError,
    sa_exc.DisconnectionError,
    sa_exc.TimeoutError,
)
DB_RETRY_AFTER_SECONDS = 5

AUTH_RESPONSES: dict[int | str, dict[str, Any]] = {
    401: {
        "model": Problem,
        "description": "Not signed in, an ended session, or an unknown API key",
    },
    429: {"model": Problem, "description": "Rate limit exceeded"},
}
NOT_FOUND: dict[int | str, dict[str, Any]] = {404: {"model": Problem}}
# Available seats of one event: for sale, minus those someone holds (an
# unexpired hold on a seat still for sale). Holds are few, so subtracting them
# is cheap, and counting the seats stays an index-only scan.
AVAILABLE_ON_EVENT = (
    "SELECT (SELECT count(*) FROM seats WHERE event_id = :id AND status = 'available') - "
    "(SELECT count(*) FROM seat_holds h JOIN seats hs ON hs.id = h.seat_id "
    " AND hs.status = 'available' WHERE h.event_id = :id AND h.expires_at > now())"
)
HELD_BY_ANOTHER = "One or more seats are held by another buyer"

BAD_BODY: dict[int | str, dict[str, Any]] = {
    400: {"model": Problem, "description": "Body is not valid JSON"}
}

EventId = Annotated[int, Path(ge=1, le=MAX_ID)]
OrderId = Annotated[int, Path(ge=1, le=MAX_JSON_INT)]
WebhookId = Annotated[int, Path(ge=1, le=MAX_ID)]


@dataclass(frozen=True)
class AuthUser:
    id: int
    is_admin: bool
    is_support: bool = False


P = ParamSpec("P")
R = TypeVar("R")


def releases_connection(endpoint: Callable[P, R]) -> Callable[P, R]:
    """Close the request's session the moment the endpoint returns.

    FastAPI runs sync endpoints and the cleanup of sync dependencies as
    separate jobs on a shared 40-thread pool. If the session were only closed
    in the dependency's cleanup, a finished request would keep its database
    connection while queueing for a thread to run that cleanup. Under a spike
    every thread ends up waiting for a connection and every connection is held
    by a request waiting for a thread: the pool deadlocks until it times out.
    The spike test found this (see docs/findings.md). Rule: never
    hold a connection while waiting for a thread.
    """

    @functools.wraps(endpoint)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            return endpoint(*args, **kwargs)
        finally:
            session = kwargs.get("session")
            if isinstance(session, Session):
                session.close()

    return wrapper


@dataclass(frozen=True)
class Paging:
    limit: int | None
    offset: int


def make_paging_dependency(enforce_limit: bool) -> Callable[..., Paging]:
    if enforce_limit:

        def paging(
            limit: Annotated[int, Query(ge=1, le=MAX_PAGE)] = DEFAULT_PAGE,
            offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
        ) -> Paging:
            return Paging(limit, offset)

    else:
        # Problem: no_page_limit. Any limit is accepted and leaving it out
        # returns every row.
        def paging(  # type: ignore[misc]
            limit: Annotated[int | None, Query(ge=1)] = None,
            offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
        ) -> Paging:
            return Paging(limit, offset)

    return paging


# ------------------------------------------------------------------ helpers


def _layout(body: EventIn) -> list[tuple[str, str, int, int]]:
    """Every seat of a new event as (section, row, number, price), in seating order.

    Simple events are one row "S" in section "General" (labels S-1, S-2, ...).
    Layouts take row letters in order across sections, front to back.
    """
    if isinstance(body, SimpleEventIn):
        return [("General", "S", n, body.price_cents) for n in range(1, body.seats + 1)]
    seats = []
    letters = iter(ROW_LETTERS)
    for section in body.sections:
        for _ in range(section.rows):
            row = next(letters)
            seats += [
                (section.name, row, n, section.price_cents)
                for n in range(1, section.seats_per_row + 1)
            ]
    return seats


def _event_out(event: Event, available: int) -> EventOut:
    return EventOut(
        id=event.id,
        name=event.name,
        venue=event.venue,
        starts_at=event.starts_at,
        time_zone=event.time_zone,
        available_seats=available,
    )


def _require_event(session: Session, event_id: int) -> Event:
    event = session.get(Event, event_id)
    if event is None:
        raise HTTPException(404, "Event not found")
    return event


def _check_seats(seats: list[Seat], wanted: list[int]) -> None:
    if len(seats) != len(wanted):
        raise HTTPException(404, "One or more seats do not exist")
    if any(seat.status != "available" for seat in seats):
        ORDER_CONFLICTS.inc()
        raise HTTPException(409, "One or more seats are already taken")


def _product_out(product: Product) -> ProductOut:
    return ProductOut(
        id=product.id,
        event_id=product.event_id,
        name=product.name,
        description=product.description,
        category=product.category,
        price_cents=product.price_cents,
        stock_left=product.stock,
        max_per_order=product.max_per_order,
    )


@dataclass
class OrderParts:
    """What's in an order, and when its events start (for the cancel deadline)."""

    items: list[OrderItemOut] = field(default_factory=list)
    products: list[OrderProductOut] = field(default_factory=list)
    starts: list[datetime] = field(default_factory=list)

    @property
    def cancel_by(self) -> datetime | None:
        return min(self.starts) - CANCEL_WINDOW if self.starts else None


def _order_out(order: Order, parts: OrderParts) -> OrderOut:
    return OrderOut(
        id=order.id,
        reference=order.reference,
        total_cents=order.total_cents,
        created_at=order.created_at,
        items=parts.items,
        products=parts.products,
        discount_cents=order.discount_cents,
        promo_code=order.promo_code,
        status="cancelled" if order.cancelled_at else "paid",
        cancel_by=parts.cancel_by,
        cancelled_at=order.cancelled_at,
        refund_cents=order.refund_cents,
        payment=(
            PaymentOut(brand=order.payment_brand, last4=order.payment_last4)
            if order.payment_brand and order.payment_last4
            else None
        ),
        shipping_address=(
            ShippingAddressOut(
                name=order.ship_name,
                line1=order.ship_line1 or "",
                line2=order.ship_line2,
                city=order.ship_city or "",
                state=order.ship_state or "",
                postal_code=order.ship_postal_code or "",
                country=order.ship_country or "US",
            )
            if order.ship_name
            else None
        ),
    )


def _load_order_parts(session: Session, order_ids: list[int]) -> dict[int, OrderParts]:
    """Every order's seats and products, with their events' start times.

    Two queries however many orders and items (no query per item), each
    joined to the events for the start times.
    """
    parts = {order_id: OrderParts() for order_id in order_ids}
    if not order_ids:
        return parts
    for item, label, starts_at in session.execute(
        select(OrderItem, Seat.label, Event.starts_at)
        .join(Seat, Seat.id == OrderItem.seat_id)
        .join(Event, Event.id == Seat.event_id)
        .where(OrderItem.order_id.in_(order_ids))
        .order_by(OrderItem.id)
    ):
        part = parts[item.order_id]
        part.items.append(
            OrderItemOut(seat_id=item.seat_id, label=label, price_cents=item.price_cents)
        )
        part.starts.append(starts_at)
    for line, name, starts_at in session.execute(
        select(OrderProduct, Product.name, Event.starts_at)
        .join(Product, Product.id == OrderProduct.product_id)
        .outerjoin(Event, Event.id == Product.event_id)
        .where(OrderProduct.order_id.in_(order_ids))
        .order_by(OrderProduct.id)
    ):
        part = parts[line.order_id]
        part.products.append(
            OrderProductOut(
                product_id=line.product_id,
                name=name,
                quantity=line.quantity,
                price_cents=line.price_cents,
            )
        )
        if starts_at is not None:
            part.starts.append(starts_at)
    return parts


def _check_no_orphan_add_ons(session: Session, order: Order, parts: OrderParts) -> None:
    """Cancelling someone's only seats at an event would leave their parking or
    drinks for it, bought in another order, with no ticket. Refuse, and say
    which order to cancel first."""
    if not parts.items:
        return

    def active_others(o: Any) -> Any:
        return (o.user_id == order.user_id) & o.cancelled_at.is_(None) & (o.id != order.id)

    other_orders = active_others(Order)
    # Its own alias, so it isn't tied to the outer query's order.
    seat_order = aliased(Order)
    seat_elsewhere = (
        select(OrderItem.id)
        .join(seat_order, seat_order.id == OrderItem.order_id)
        .join(Seat, Seat.id == OrderItem.seat_id)
        .where(active_others(seat_order), Seat.event_id == Product.event_id)
        .exists()
    )
    events_here = (
        select(Seat.event_id)
        .join(OrderItem, OrderItem.seat_id == Seat.id)
        .where(OrderItem.order_id == order.id)
    )
    blocking = session.execute(
        select(Order.reference, Event.name)
        .join(OrderProduct, OrderProduct.order_id == Order.id)
        .join(Product, Product.id == OrderProduct.product_id)
        .join(Event, Event.id == Product.event_id)
        .where(other_orders, Product.event_id.in_(events_here), ~seat_elsewhere)
        .limit(1)
    ).first()
    if blocking is not None:
        reference, event_name = blocking
        raise HTTPException(
            409,
            f"Order {reference} has add-ons for {event_name}, which need a seat. "
            "Cancel that order first.",
        )


def _send_receipt_now(
    settings: Settings, session: Session, order: Order, seats: list[Seat], lines: list[Any]
) -> None:
    """The receipt_in_request problem: send synchronously, inside the order."""
    to = session.scalar(select(User.email).where(User.id == order.user_id))
    if not to:
        return
    message = mail.receipt(
        to,
        order.reference,
        [mail.Line(f"Seat {s.label}", s.price_cents) for s in seats]
        + [
            mail.Line(
                f"{line.product.name} x {line.quantity}", line.product.price_cents * line.quantity
            )
            for line in lines
        ],
        order.discount_cents,
        order.promo_code,
        order.total_cents,
        None,
    )
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=5) as smtp:
        smtp.send_message(message)


def _refund_payment(settings: Settings) -> None:
    """Stand-in for a refund through the payment provider."""
    if settings.payment_delay_ms:
        time.sleep(settings.payment_delay_ms / 1000)


def _check_holds(session: Session, user: AuthUser, seat_ids: list[int]) -> None:
    """Refuse seats someone else holds. Call after locking the seats.

    This must be its own statement, not a join in the locking query: under
    READ COMMITTED, a query that waits for a row lock re-checks only the locked
    rows, so a hold another buyer committed while we waited would be missed
    and both buyers could get the seat.
    """
    taken = session.scalar(
        select(func.count())
        .select_from(SeatHold)
        .where(
            SeatHold.seat_id.in_(seat_ids),
            SeatHold.user_id != user.id,
            SeatHold.expires_at > func.now(),
        )
    )
    if taken:
        HOLD_CONFLICTS.inc()
        raise HTTPException(409, HELD_BY_ANOTHER)


def _check_buyer_cap(session: Session, user: AuthUser, seats: list[Seat], cap: int) -> None:
    """One buyer may hold at most `cap` seats per event, across orders (pentest BP-02).

    The buyer's row is locked first, so two of their orders running at once
    can't both pass the count. Seats are already locked, always before the
    buyer, so the lock order is the same for every order and can't deadlock.
    """
    if not cap:
        return
    session.execute(select(User.id).where(User.id == user.id).with_for_update())
    wanted = Tally(seat.event_id for seat in seats)
    rows = session.execute(
        select(Seat.event_id, func.count())
        .join(OrderItem, OrderItem.seat_id == Seat.id)
        .join(Order, Order.id == OrderItem.order_id)
        .where(
            Order.user_id == user.id,
            Order.cancelled_at.is_(None),
            Seat.event_id.in_(list(wanted)),
        )
        .group_by(Seat.event_id)
    )
    held = {event: count for event, count in rows}
    if any(held.get(event, 0) + count > cap for event, count in wanted.items()):
        BUYER_CAP_HIT.inc()
        raise HTTPException(409, f"You can hold at most {cap} seats for one event")


def _charge_payment(settings: Settings) -> None:
    """Stand-in for a call to a payment provider."""
    if settings.payment_delay_ms:
        time.sleep(settings.payment_delay_ms / 1000)
