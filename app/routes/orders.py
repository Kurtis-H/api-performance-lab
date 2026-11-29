"""Buying: orders, quotes and promo codes, and cancelling an order."""

from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Query
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import shop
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
)


def add_routes(app: FastAPI, c: Context) -> None:
    SessionDep = Annotated[Session, Depends(c.get_session)]
    UserDep = Annotated[AuthUser, Depends(c.current_user)]
    _require_flag = c.require_flag
    cancel = c.cancel
    lock_order = c.lock_order
    promo_failures = c.promo_failures
    settings = c.settings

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

    @app.post(
        "/orders",
        status_code=201,
        response_model=OrderOut,
        responses={
            **AUTH_RESPONSES,
            **BAD_BODY,
            403: {"model": Problem, "description": "The shop or promo codes are off for you"},
            404: {"model": Problem, "description": "A seat or product does not exist"},
            409: {
                "model": Problem,
                "description": "A seat is taken, a product is out of stock, a limit is hit, "
                "or the promo code can't be used",
            },
        },
        tags=["orders"],
    )
    @releases_connection
    def create_order(body: OrderIn, user: UserDep, session: SessionDep) -> OrderOut:
        """Buy seats, products or both, with an optional promo code.

        Rows are locked in one order everywhere (seats, the buyer, products,
        then the promo code), so orders and holds can't deadlock.
        """
        seat_ids = sorted(set(body.seat_ids))
        if len(seat_ids) != len(body.seat_ids):
            raise HTTPException(409, "The same seat is listed twice")
        _check_flags(body, user)

        seats: list[Seat] = []
        # When each event starts, for the order's cancellation deadline. It
        # comes with the seats (a join, not a query of its own).
        starts: dict[int, datetime] = {}
        with_start = select(Seat, Event.starts_at).join(Event, Event.id == Seat.event_id)
        if seat_ids and settings.has("race"):
            # Problem: race. Read without locking, check, do slow work, then
            # write unconditionally. Two buyers can both pass the check.
            rows = session.execute(with_start.where(Seat.id.in_(seat_ids))).all()
            seats = [seat for seat, _ in rows]
            starts = {seat.event_id: start for seat, start in rows}
            _check_seats(seats, seat_ids)
            _check_holds(session, user, seat_ids)
            _check_buyer_cap(session, user, seats, settings.max_seats_per_buyer_per_event)
        elif seat_ids:
            # Fix: lock the rows (in id order, so overlapping orders can't
            # deadlock) before checking them. A second buyer waits here and then
            # sees the seat as sold.
            # Only the seats are locked (OF seats), not their event.
            rows = session.execute(
                with_start.where(Seat.id.in_(seat_ids)).order_by(Seat.id).with_for_update(of=Seat)
            ).all()
            seats = [seat for seat, _ in rows]
            starts = {seat.event_id: start for seat, start in rows}
            _check_seats(seats, seat_ids)
            # After the lock, in its own statement: see _check_holds.
            _check_holds(session, user, seat_ids)
            _check_buyer_cap(session, user, seats, settings.max_seats_per_buyer_per_event)

        # The shop costs no queries for an order of seats alone.
        # Problem oversell / promo_race: read without locking (the switches
        # exist to prove the race tests catch it).
        lines = shop.load_products(session, body.products, lock=not settings.has("oversell"))
        shop.check_add_ons(session, user.id, lines, {seat.event_id for seat in seats})
        promo = _find_promo(session, user, body.promo_code, lock=not settings.has("promo_race"))
        priced = shop.price(sum(seat.price_cents for seat in seats), lines, promo)

        _charge_payment(settings)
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

        order = Order(
            user_id=user.id,
            total_cents=priced.total_cents,
            discount_cents=priced.discount_cents,
            promo_code=promo.code if promo else None,
            reference=new_reference(),
        )
        session.add(order)
        session.flush()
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
        # Add-ons for an event the buyer has seats at from an earlier order: the
        # one case that needs its own query for a start time.
        missing = {
            line.product.event_id for line in lines if line.product.event_id is not None
        } - starts.keys()
        if missing:
            for event_id, start in session.execute(
                select(Event.id, Event.starts_at).where(Event.id.in_(missing))
            ):
                starts[event_id] = start
        if settings.has("receipt_in_request") and settings.smtp_host:
            # Problem: receipt_in_request. Email the receipt before the order
            # commits: a mail server that's down or slow now fails or stalls
            # the order, and a receipt goes out even if the commit then fails.
            _send_receipt_now(settings, session, order, seats, lines)
            order.receipt_sent_at = datetime.now(UTC)
        session.commit()
        ORDERS_CREATED.inc()
        return _order_out(
            order,
            OrderParts(
                items=[
                    OrderItemOut(seat_id=s.id, label=s.label, price_cents=s.price_cents)
                    for s in seats
                ],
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
            ),
        )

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
    def quote(body: OrderIn, user: UserDep, session: SessionDep) -> Quote:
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

    def _check_flags(body: OrderIn, user: AuthUser) -> None:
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
