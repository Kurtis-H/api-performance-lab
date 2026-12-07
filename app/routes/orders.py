"""Buying: orders, quotes and promo codes, and cancelling an order."""

import hashlib
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Response
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import payments, shop, webhooks
from app import waitlist as waitlist_core
from app.api_common import (
    AUTH_RESPONSES,
    BAD_BODY,
    DEFAULT_PAGE,
    MAX_PAGE,
    NOT_FOUND,
    ORDERS_CREATED,
    PROMO_GUESSES_BLOCKED,
    PROMO_USES,
    AuthUser,
    OrderId,
    OrderParts,
    _charge_payment,
    _check_buyer_cap,
    _check_holds,
    _check_seats,
    _load_order_parts,
    _order_out,
    _send_receipt_now,
    releases_connection,
)
from app.context import Context
from app.db import (
    Event,
    Order,
    OrderItem,
    OrderProduct,
    OrderRequest,
    Seat,
)
from app.ratelimit import RateLimiter
from app.reference import new_reference
from app.schemas import (
    OrderIn,
    OrderItemOut,
    OrderOut,
    OrderPage,
    OrderProductOut,
    Problem,
    Quote,
    QuoteIn,
    ShippingAddressIn,
)


def add_routes(app: FastAPI, c: Context) -> None:
    SessionDep = Annotated[Session, Depends(c.get_session)]
    UserDep = Annotated[AuthUser, Depends(c.current_user)]
    _require_flag = c.require_flag
    cancel = c.cancel
    lock_order = c.lock_order
    promo_failures = c.promo_failures
    card_failures = c.card_failures
    flag_on = c.flag_on
    settings = c.settings

    def _cards_allowed(user: AuthUser) -> None:
        """Refuse every card for a while once a buyer has had too many refused:
        card testing, where a list of stolen numbers is tried one by one. Checked
        before the card is, so a good number after the limit isn't confirmed.

        Every card attempt takes a token up front, and gets it back unless the
        card is refused (_give_back). Peeking first and counting refusals after
        the processor answers let attempts in flight together all through: the
        k6 checkout test found 8 cards checked against a limit of 5."""
        blocked = card_failures.check(str(user.id))
        if blocked is not None:
            payments.PAYMENTS.labels("blocked").inc()
            raise HTTPException(
                429,
                "Too many cards were refused. Please wait before trying another.",
                headers={"Retry-After": RateLimiter.retry_after_header(blocked)},
            )

    def _refuse_card(status: int, message: str) -> HTTPException:
        # The attempt's token was taken in _cards_allowed: it stays taken.
        return HTTPException(status, message)

    def _give_back(user: AuthUser) -> None:
        card_failures.give_back(str(user.id))

    def _checkout(body: OrderIn, user: AuthUser) -> Checkout:
        """The card and address to use, checked in memory before any query.

        With card checkout on for this buyer, a card is required. With it off,
        sending one is refused like any other switched-off feature.
        """
        if not flag_on("card_checkout", user):
            if body.payment is not None or body.shipping_address is not None:
                _require_flag("card_checkout", user)
            return Checkout(card=None, address=None)
        if body.payment is None:
            raise HTTPException(400, "Add a card to pay with.")
        _cards_allowed(user)
        card = payments.Card(
            number=body.payment.number,
            exp_month=body.payment.exp_month,
            exp_year=body.payment.exp_year,
            cvc=body.payment.cvc,
        )
        problem = payments.card_problem(card)
        if problem is not None:
            payments.PAYMENTS.labels("invalid").inc()
            raise _refuse_card(400, problem)
        address = _address(body.shipping_address) if body.shipping_address else None
        return Checkout(card=card, address=address)

    def _pay(checkout: Checkout, user: AuthUser, amount_cents: int) -> payments.Charge | None:
        """Take the payment. Returns the charge, or None when there's nothing to
        charge: no card checkout (the stand-in delay runs instead) or a $0 order
        (a 100% promo code), which processors refuse to charge."""
        if checkout.card is None:
            _charge_payment(settings)  # the stand-in for orders without card checkout
            return None
        if amount_cents > 0:
            charge = payments.charge(checkout.card, amount_cents, settings.payment_delay_ms)
        else:
            charge = None
        _give_back(user)  # approved, or nothing to charge: the attempt doesn't count
        return charge

    def _promo_allowed(user: AuthUser, code: str | None) -> None:
        """Refuse every promo code for a while once a buyer has had too many
        refused (pentest BP-10). Checked before the code is looked up, so a
        correct guess after the limit isn't confirmed."""
        if code is None:
            return
        blocked = promo_failures.peek(str(user.id))
        if blocked is not None:
            PROMO_GUESSES_BLOCKED.inc()
            raise HTTPException(
                429,
                "Too many promo codes tried. Please wait before trying another.",
                headers={"Retry-After": RateLimiter.retry_after_header(blocked)},
            )

    def _find_promo(session: Session, user: AuthUser, code: str | None, *, lock: bool) -> Any:
        _promo_allowed(user, code)
        try:
            return shop.find_promo(session, code, lock=lock)
        except HTTPException as refused:
            # Unknown, expired or used up: each one counts toward the limit.
            if refused.status_code == 409:
                promo_failures.check(str(user.id))
            raise

    def _claim(
        session: Session, user: AuthUser, key: str, body: OrderIn
    ) -> tuple[Order | None, datetime | None]:
        """Claim an Idempotency-Key for this order, in its own commit.

        Returns (None, claimed_at) when this request now holds the key (go
        ahead and place the order), or (the order, None) when the key already
        placed one. Raises 409 while another request with the key is running,
        or when the key came with another body.

        A claim with no order that's older than CLAIM_ABANDONED belonged to a
        request that died before it could finish or free it (the process was
        killed, or the database went away as it tried): nothing takes that
        long, so it's taken over. Found by resilience-lab's chaos experiments:
        buyers were otherwise told "still being placed" for a day. claimed_at
        tells this claim from a later takeover of the same key.
        """
        digest = hashlib.sha256(body.model_dump_json().encode()).hexdigest()
        # A day is plenty for a retry; older keys of this buyer's are dropped here.
        session.execute(
            delete(OrderRequest).where(
                OrderRequest.user_id == user.id,
                OrderRequest.created_at < func.now() - IDEMPOTENCY_KEPT,
            )
        )
        claimed = session.execute(
            insert(OrderRequest)
            .values(user_id=user.id, key=key, body_hash=digest)
            .on_conflict_do_nothing()
            .returning(OrderRequest.created_at)
        ).first()
        if claimed is None:
            # Take over an abandoned claim with the same body; the row lock
            # lets only one request do it.
            claimed = session.execute(
                update(OrderRequest)
                .where(
                    OrderRequest.user_id == user.id,
                    OrderRequest.key == key,
                    OrderRequest.body_hash == digest,
                    OrderRequest.order_id.is_(None),
                    OrderRequest.created_at < func.now() - CLAIM_ABANDONED,
                )
                .values(created_at=func.clock_timestamp())
                .returning(OrderRequest.created_at)
            ).first()
        session.commit()  # a second request with this key now waits for, then sees, this row
        if claimed is not None:
            return None, claimed.created_at
        earlier = session.get(OrderRequest, (user.id, key))
        if earlier is None:  # the first request failed and freed it just now
            raise HTTPException(
                409,
                "This order is still being placed. Check your orders before trying again.",
                headers={"Retry-After": "1"},
            )
        if earlier.body_hash != digest:
            raise HTTPException(409, "This Idempotency-Key was already used for a different order.")
        if earlier.order_id is None:
            raise HTTPException(
                409,
                "This order is still being placed. Check your orders before trying again.",
                headers={"Retry-After": "1"},
            )
        return session.get(Order, earlier.order_id), None

    def _free(
        session: Session, user: AuthUser, key: str | None, claimed_at: datetime | None
    ) -> None:
        """The request failed: free its key so a retry can place the order.

        Only this request's claim: if it was taken over meanwhile, that's
        another request's to keep.
        """
        if key is None or claimed_at is None:
            return
        session.rollback()
        session.execute(
            delete(OrderRequest).where(
                OrderRequest.user_id == user.id,
                OrderRequest.key == key,
                OrderRequest.order_id.is_(None),
                OrderRequest.created_at == claimed_at,
            )
        )
        session.commit()

    def _settle_waitlists(session: Session, seat_ids: list[int]) -> None:
        for event_id in waitlist_core.lines_for_seats(session, seat_ids):
            waitlist_core.advance(session, event_id, settings.waitlist_offer_seconds)

    def _take_seats(
        session: Session, user: AuthUser, seat_ids: list[int]
    ) -> tuple[list[Seat], dict[int, datetime]]:
        """Lock and check the order's seats. Returns them, and when each one's event
        starts (for the cancellation deadline; a join, not a query of its own)."""
        if not seat_ids:
            return [], {}
        with_start = select(Seat, Event.starts_at).join(Event, Event.id == Seat.event_id)
        # A seat back on sale goes to the waitlist before this buyer
        # can take it (app/waitlist.py), unless this buyer is next.
        _settle_waitlists(session, seat_ids)
        if settings.has("race"):
            # Problem: race. Read without locking, check, do slow work, then
            # write unconditionally. Two buyers can both pass the check.
            query = with_start.where(Seat.id.in_(seat_ids))
        else:
            # Fix: lock the rows (in id order, so overlapping orders can't
            # deadlock) before checking them. A second buyer waits here and then
            # sees the seat as sold. Only the seats are locked (OF seats), not
            # their event.
            query = (
                with_start.where(Seat.id.in_(seat_ids)).order_by(Seat.id).with_for_update(of=Seat)
            )
        rows = session.execute(query).all()
        seats = [seat for seat, _ in rows]
        starts = {seat.event_id: start for seat, start in rows}
        _check_seats(seats, seat_ids)
        # After the lock, in its own statement: see _check_holds.
        _check_holds(session, user, seat_ids)
        _check_buyer_cap(session, user, seats, settings.max_seats_per_buyer_per_event)
        return seats, starts

    def _relock_and_recheck(
        session: Session,
        user: AuthUser,
        body: OrderIn,
        seats_cents: int,
        lines: list[shop.Line],
        promo: Any,
        priced: Any,
    ) -> tuple[list[shop.Line], Any]:
        """After paying: lock the stock and the code, briefly, and price again. A
        changed price fails the order (the caller voids the charge)."""
        # Problem oversell / promo_race: skip the lock, so the payment sits
        # between the check and the write (the switches exist to prove the
        # race tests catch it).
        if lines and not settings.has("oversell"):
            lines = shop.load_products(session, body.products, lock=True)
        if promo is not None and not settings.has("promo_race"):
            promo = _find_promo(session, user, body.promo_code, lock=True)
        if shop.price(seats_cents, lines, promo).total_cents != priced.total_cents:
            raise HTTPException(
                409,
                "The price changed while you were paying. You weren't charged: "
                "check your basket and try again.",
            )
        return lines, promo

    def _mark_sold(
        session: Session, seat_ids: list[int], seats: list[Seat], lines: list[shop.Line], promo: Any
    ) -> None:
        """Take the seats, the stock and one use of the code."""
        if seat_ids and settings.has("race"):
            session.execute(update(Seat).where(Seat.id.in_(seat_ids)).values(status="sold"))
        else:
            for seat in seats:
                seat.status = "sold"
        for line in lines:
            if line.product.stock is not None:
                line.product.stock -= line.quantity
        if promo is not None:
            promo.uses += 1
            PROMO_USES.inc()

    def _record_order(
        session: Session, user: AuthUser, key: str, claimed_at: datetime | None, order: Order
    ) -> None:
        """Point the idempotency claim at the new order, if this request still owns it."""
        recorded = session.execute(
            update(OrderRequest)
            .where(
                OrderRequest.user_id == user.id,
                OrderRequest.key == key,
                OrderRequest.created_at == claimed_at,
            )
            .values(order_id=order.id)
            .returning(OrderRequest.key)
        ).first()
        if recorded is None:
            # This request ran so long its claim was taken over: the
            # other request owns the purchase now, so this one stops.
            raise HTTPException(
                409,
                "This order is still being placed. Check your orders before trying again.",
                headers={"Retry-After": "1"},
            )

    @app.post(
        "/orders",
        status_code=201,
        response_model=OrderOut,
        responses={
            **AUTH_RESPONSES,
            400: {
                "model": Problem,
                "description": "Body is not valid JSON, or the card or shipping address "
                "can't be used (the reason is given)",
            },
            402: {"model": Problem, "description": "The card was declined"},
            403: {
                "model": Problem,
                "description": "The shop, promo codes or card checkout are off for you",
            },
            404: {"model": Problem, "description": "A seat or product does not exist"},
            409: {
                "model": Problem,
                "description": "A seat is taken, a product is out of stock, a limit is hit, "
                "the promo code can't be used, or the Idempotency-Key is still being "
                "used or was used for a different order",
            },
            429: {"model": Problem, "description": "Too many cards or promo codes refused"},
            502: {
                "model": Problem,
                "description": "The payment service failed; nothing was charged",
            },
        },
        tags=["orders"],
    )
    @releases_connection
    def create_order(
        body: OrderIn,
        user: UserDep,
        session: SessionDep,
        response: Response,
        idempotency_key: Annotated[
            str | None,
            Header(
                alias="Idempotency-Key",
                pattern=IDEMPOTENCY_KEY,
                description="Any unique string per order, such as a UUID: 1 to 64 "
                "letters, digits, dashes or underscores. Makes retrying safe.",
            ),
        ] = None,
    ) -> OrderOut:
        """Buy seats, products or both, with an optional promo code.

        Send an Idempotency-Key (any unique string, up to 64 characters) to make
        retrying safe: the same key with the same body gives back the first
        order instead of placing and charging a second one (docs/idempotency.md).

        With card checkout on for you (the card_checkout flag), pay with a test
        card, and give a shipping address when the order has merch. Only test
        cards are taken (docs/payments.md); the card's number, expiry and
        security code are never stored.

        Rows are locked in one order everywhere (seats, the buyer, products,
        then the promo code), so orders and holds can't deadlock.
        """
        seat_ids = sorted(set(body.seat_ids))
        if len(seat_ids) != len(body.seat_ids):
            raise HTTPException(409, "The same seat is listed twice")
        _check_flags(body, user)
        claimed_at: datetime | None = None
        if idempotency_key is not None:
            placed, claimed_at = _claim(session, user, idempotency_key, body)
            if placed is not None:
                response.headers["Idempotent-Replayed"] = "true"
                return _order_out(placed, _load_order_parts(session, [placed.id])[placed.id])
        try:
            checkout = _checkout(body, user)
        except HTTPException:
            _free(session, user, idempotency_key, claimed_at)
            raise
        # A card attempt holds one of the buyer's tokens until it's settled:
        # given back unless the card is refused (see _cards_allowed).
        owed = checkout.card is not None
        charge: payments.Charge | None = None
        try:
            seats, starts = _take_seats(session, user, seat_ids)

            # The shop costs no queries for an order of seats alone. Products and
            # the promo code are priced from plain reads and paid for before
            # their rows are locked: the payment is slow, and holding stock and
            # promo locks through it made buyers of the same product wait in
            # line, one payment at a time (k6: at most 17 orders a second for
            # one product, p95 1.85 s). Seats stay locked through it: they're
            # unique, so the only buyer kept waiting is one who'd lose the seat
            # anyway, and they aren't charged.
            seats_cents = sum(seat.price_cents for seat in seats)
            lines = shop.load_products(session, body.products, lock=False)
            shop.check_add_ons(session, user.id, lines, {seat.event_id for seat in seats})
            promo = _find_promo(session, user, body.promo_code, lock=False)
            priced = shop.price(seats_cents, lines, promo)
            if checkout.card is not None:
                _check_shipping(checkout, lines)

            charge = _pay(checkout, user, priced.total_cents)
            owed = False  # settled: approved or nothing to charge (a decline raised)

            lines, promo = _relock_and_recheck(
                session, user, body, seats_cents, lines, promo, priced
            )
            _mark_sold(session, seat_ids, seats, lines, promo)
            order = _new_order(user, priced, promo, charge, checkout)
            session.add(order)
            session.flush()
            if idempotency_key is not None:
                _record_order(session, user, idempotency_key, claimed_at, order)
            _add_lines(session, order, seats, lines)
            _add_missing_starts(session, lines, starts)
            if settings.has("receipt_in_request") and settings.smtp_host:
                # Problem: receipt_in_request. Email the receipt before the order
                # commits: a mail server that's down or slow now fails or stalls
                # the order, and a receipt goes out even if the commit then fails.
                _send_receipt_now(settings, session, order, seats, lines)
                order.receipt_sent_at = datetime.now(UTC)
            webhooks.enqueue(
                session, "order.placed", webhooks.order_data(order, len(seats), len(lines))
            )
            session.commit()
            ORDERS_CREATED.inc()
            return _order_out(order, _new_order_parts(seats, lines, starts))
        except Exception as failed:
            # Undo what this request did outside the database, then the claim.
            if charge is not None:
                payments.void(charge)  # the order failed after the card was charged
            # Only a decline (402) keeps the token; any other failure gives it back.
            if owed and not (isinstance(failed, HTTPException) and failed.status_code == 402):
                _give_back(user)
            _free(session, user, idempotency_key, claimed_at)
            raise

    @app.post(
        "/quote",
        response_model=Quote,
        responses={
            **AUTH_RESPONSES,
            **BAD_BODY,
            403: {"model": Problem, "description": "The shop or promo codes are off for you"},
            404: {"model": Problem, "description": "A seat or product does not exist"},
            409: {
                "model": Problem,
                "description": "A limit is hit or the promo code can't be used",
            },
        },
        tags=["orders"],
    )
    @releases_connection
    def quote(body: QuoteIn, user: UserDep, session: SessionDep) -> Quote:
        """What this order would cost, with the promo code applied, without placing it.

        Checks products, stock and the promo code the way an order does. Seats
        only have to exist: whether they're still free is settled when you buy.
        """
        _check_flags(body, user)
        seat_ids = sorted(set(body.seat_ids))
        seats = list(session.scalars(select(Seat).where(Seat.id.in_(seat_ids)))) if seat_ids else []
        if len(seats) != len(body.seat_ids):
            raise HTTPException(404, "One or more seats do not exist")
        lines = shop.load_products(session, body.products, lock=False)
        shop.check_add_ons(session, user.id, lines, {seat.event_id for seat in seats})
        promo = _find_promo(session, user, body.promo_code, lock=False)
        priced = shop.price(sum(seat.price_cents for seat in seats), lines, promo)
        return Quote(
            seats_cents=priced.seats_cents,
            products_cents=priced.products_cents,
            subtotal_cents=priced.subtotal_cents,
            discount_cents=priced.discount_cents,
            total_cents=priced.total_cents,
            promo_code=promo.code if promo else None,
        )

    def _check_flags(body: OrderIn | QuoteIn, user: AuthUser) -> None:
        # Checked in memory, before any query: refused orders cost nothing.
        if settings.has("unenforced_flag"):
            # Problem: unenforced_flag. The flags are reported to the website,
            # which hides what's off, but the API doesn't check them.
            return
        if body.products:
            _require_flag("shop", user)
        if body.promo_code:
            _require_flag("promo_codes", user)

    @app.get("/orders", response_model=OrderPage, responses=AUTH_RESPONSES, tags=["orders"])
    @releases_connection
    def list_orders(
        user: UserDep,
        session: SessionDep,
        limit: Annotated[int, Query(ge=1, le=MAX_PAGE)] = DEFAULT_PAGE,
        offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
    ) -> OrderPage:
        orders = list(
            session.execute(
                select(Order)
                .where(Order.user_id == user.id)
                .order_by(Order.id.desc())
                .limit(limit)
                .offset(offset)
            ).scalars()
        )
        parts = _load_order_parts(session, [o.id for o in orders])
        return OrderPage(
            items=[_order_out(o, parts[o.id]) for o in orders], limit=limit, offset=offset
        )

    @app.get(
        "/orders/{order_id}",
        response_model=OrderOut,
        responses={**AUTH_RESPONSES, **NOT_FOUND},
        tags=["orders"],
    )
    @releases_connection
    def get_order(order_id: OrderId, user: UserDep, session: SessionDep) -> OrderOut:
        # Scoped to the caller, so someone else's order id is a plain 404
        # (OWASP API1, broken object level authorization).
        order = session.scalar(select(Order).where(Order.id == order_id, Order.user_id == user.id))
        if order is None:
            raise HTTPException(404, "Order not found")
        return _order_out(order, _load_order_parts(session, [order.id])[order.id])

    @app.post(
        "/orders/{order_id}/cancel",
        response_model=OrderOut,
        responses={
            **AUTH_RESPONSES,
            **NOT_FOUND,
            409: {"model": Problem, "description": "Already cancelled, or too late to cancel"},
        },
        tags=["orders"],
    )
    @releases_connection
    def cancel_order(order_id: OrderId, user: UserDep, session: SessionDep) -> OrderOut:
        """Cancel your order for a full refund, up to 24 hours before its earliest event.

        Its seats go back on sale, its products back in stock, and its promo
        code use is given back. An order of merch only has no deadline.
        """
        order = lock_order(session, Order.id == order_id, Order.user_id == user.id)
        if order is None:
            raise HTTPException(404, "Order not found")
        parts = cancel(session, order, enforce_deadline=True)
        session.commit()
        return _order_out(order, parts)


@dataclass(frozen=True)
class Checkout:
    card: payments.Card | None
    address: ShippingAddressIn | None


ZIP = re.compile(r"^\d{5}(-\d{4})?$")


# What a key may be: what clients use in practice (UUIDs, random tokens).
IDEMPOTENCY_KEY = r"^[A-Za-z0-9_-]{1,64}$"
IDEMPOTENCY_KEPT = timedelta(days=1)
# Longer than any order can take (statement timeout 10 s, lock timeout 3 s, a
# card charge), so a claim this old with no order is from a request that died.
CLAIM_ABANDONED = timedelta(seconds=30)


def _address(given: ShippingAddressIn) -> ShippingAddressIn:
    """The address tidied (spaces trimmed, state in capitals), or 400 saying what's wrong."""
    state = given.state.strip().upper()
    if state not in payments.US_STATES:
        raise HTTPException(400, "Enter a two-letter US state code, such as UT.")
    postal = given.postal_code.strip()
    if not ZIP.match(postal):
        raise HTTPException(400, "Enter a ZIP code: 12345 or 12345-6789.")
    return ShippingAddressIn(
        name=given.name.strip(),
        line1=given.line1.strip(),
        line2=(given.line2.strip() or None) if given.line2 else None,
        city=given.city.strip(),
        state=state,
        postal_code=postal,
        country=given.country,
    )


def _check_shipping(checkout: Checkout, lines: list[shop.Line]) -> None:
    """Merch is shipped, so it needs an address; tickets and add-ons aren't."""
    ships = any(line.product.event_id is None for line in lines)
    if ships and checkout.address is None:
        raise HTTPException(400, "Add a shipping address for the merch.")
    if not ships and checkout.address is not None:
        raise HTTPException(
            400, "Only merch is shipped: leave out the shipping address for this order."
        )


def _new_order(
    user: AuthUser, priced: Any, promo: Any, charge: payments.Charge | None, checkout: Checkout
) -> Order:
    """The order row: totals, the code, the card's brand and last four, the address."""
    order = Order(
        user_id=user.id,
        total_cents=priced.total_cents,
        discount_cents=priced.discount_cents,
        promo_code=promo.code if promo else None,
        reference=new_reference(),
    )
    if charge is not None:
        order.payment_brand = charge.brand
        order.payment_last4 = charge.last4
        order.payment_charge_id = charge.charge_id
    if checkout.address is not None:
        a = checkout.address
        order.ship_name, order.ship_line1, order.ship_line2 = a.name, a.line1, a.line2
        order.ship_city, order.ship_state = a.city, a.state
        order.ship_postal_code, order.ship_country = a.postal_code, a.country
    return order


def _add_lines(session: Session, order: Order, seats: list[Seat], lines: list[shop.Line]) -> None:
    """One row per seat and per product, at the price paid."""
    session.add_all(
        OrderItem(order_id=order.id, seat_id=s.id, price_cents=s.price_cents) for s in seats
    )
    session.add_all(
        OrderProduct(
            order_id=order.id,
            product_id=line.product.id,
            quantity=line.quantity,
            price_cents=line.product.price_cents,
        )
        for line in lines
    )


def _add_missing_starts(
    session: Session, lines: list[shop.Line], starts: dict[int, datetime]
) -> None:
    """Add-ons for an event the buyer has seats at from an earlier order: the one
    case that needs its own query for a start time."""
    missing = {
        line.product.event_id for line in lines if line.product.event_id is not None
    } - starts.keys()
    if missing:
        for event_id, start in session.execute(
            select(Event.id, Event.starts_at).where(Event.id.in_(missing))
        ):
            starts[event_id] = start


def _new_order_parts(
    seats: list[Seat], lines: list[shop.Line], starts: dict[int, datetime]
) -> OrderParts:
    return OrderParts(
        items=[OrderItemOut(seat_id=s.id, label=s.label, price_cents=s.price_cents) for s in seats],
        products=[
            OrderProductOut(
                product_id=line.product.id,
                name=line.product.name,
                quantity=line.quantity,
                price_cents=line.product.price_cents,
            )
            for line in lines
        ],
        starts=list(starts.values()),
    )
