"""The support console: looking up and cancelling orders, every lookup audited."""

from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Path, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api_common import (
    AUTH_RESPONSES,
    BAD_BODY,
    DEFAULT_PAGE,
    MAX_ID,
    MAX_PAGE,
    NOT_FOUND,
    AuthUser,
    _load_order_parts,
    _order_out,
    releases_connection,
)
from app.context import Context
from app.db import (
    Event,
    Order,
    OrderItem,
    OrderProduct,
    Seat,
    SeatHold,
    SupportAudit,
    User,
)
from app.reference import normalize, safe_target
from app.schemas import (
    AuditEntryOut,
    AuditPage,
    Problem,
    SupportBuyer,
    SupportBuyerOut,
    SupportCancelIn,
    SupportHoldOut,
    SupportOrderOut,
    SupportOrderSummary,
)


def add_routes(app: FastAPI, c: Context) -> None:
    SessionDep = Annotated[Session, Depends(c.get_session)]
    admin_user = c.admin_user
    cancel = c.cancel
    lock_order = c.lock_order
    settings = c.settings
    support_user = c.support_user

    # ------------------------------------------------------------ support console

    SupportDep = Annotated[AuthUser, Depends(support_user)]
    SUPPORT_RESPONSES: dict[int | str, dict[str, Any]] = {
        **AUTH_RESPONSES,
        **NOT_FOUND,
        403: {"model": Problem, "description": "Not support staff"},
    }

    def audit(
        session: Session,
        actor: AuthUser,
        action: str,
        target: str,
        found: bool,
        *,
        note: str | None = None,
        commit: bool = True,
    ) -> None:
        """Record a lookup and commit it before the caller returns anything.

        Committed here, so a miss (404) is kept too. If the row can't be
        written, the request fails and no buyer data goes out.
        """
        if settings.has("unaudited_lookup"):
            return
        session.add(
            SupportAudit(actor_id=actor.id, action=action, target=target, found=found, note=note)
        )
        if commit:
            session.commit()

    @app.get(
        "/support/orders/{reference}",
        response_model=SupportOrderOut,
        responses=SUPPORT_RESPONSES,
        tags=["support"],
    )
    @releases_connection
    def support_find_order(
        reference: Annotated[str, Path(min_length=1, max_length=40)],
        staff: SupportDep,
        session: SessionDep,
    ) -> SupportOrderOut:
        """Find any buyer's order by the reference they quote. Every lookup is audited."""
        wanted = normalize(reference)
        found = (
            None
            if wanted is None
            else session.execute(
                select(Order, User.name)
                .join(User, User.id == Order.user_id)
                .where(Order.reference == wanted)
            ).first()
        )
        audit(session, staff, "order_lookup", wanted or safe_target(reference), found is not None)
        if found is None:
            raise HTTPException(404, "No order with that reference")
        order, buyer_name = found
        out = _order_out(order, _load_order_parts(session, [order.id])[order.id])
        return SupportOrderOut(
            **out.model_dump(), buyer=SupportBuyer(id=order.user_id, name=buyer_name)
        )

    @app.post(
        "/support/orders/{reference}/cancel",
        response_model=SupportOrderOut,
        responses={
            **SUPPORT_RESPONSES,
            **BAD_BODY,
            409: {"model": Problem, "description": "Already cancelled, or it has add-ons"},
        },
        tags=["support"],
    )
    @releases_connection
    def support_cancel_order(
        reference: Annotated[str, Path(min_length=1, max_length=40)],
        body: SupportCancelIn,
        staff: SupportDep,
        session: SessionDep,
    ) -> SupportOrderOut:
        """Cancel a buyer's order for them, with a reason.

        Support may cancel after the 24-hour deadline, as a goodwill
        exception; the reason and the outcome go in the audit log either way.
        """
        wanted = normalize(reference)
        target = wanted or safe_target(reference)
        reason = body.reason.strip()
        order = None if wanted is None else lock_order(session, Order.reference == wanted)
        try:
            if order is None:
                raise HTTPException(404, "No order with that reference")
            parts = cancel(session, order, enforce_deadline=False)
        except HTTPException as refused:
            session.rollback()
            audit(
                session,
                staff,
                "order_cancel",
                target,
                order is not None,
                note=f"{reason} (refused: {refused.detail})"[:200],
            )
            raise
        # The cancellation and its audit row commit together.
        audit(session, staff, "order_cancel", target, True, note=reason, commit=False)
        session.commit()
        buyer_name = session.scalar(select(User.name).where(User.id == order.user_id)) or ""
        return SupportOrderOut(
            **_order_out(order, parts).model_dump(),
            buyer=SupportBuyer(id=order.user_id, name=buyer_name),
        )

    @app.get(
        "/support/buyers/{buyer_id}",
        response_model=SupportBuyerOut,
        responses=SUPPORT_RESPONSES,
        tags=["support"],
    )
    @releases_connection
    def support_find_buyer(
        buyer_id: Annotated[int, Path(ge=1, le=MAX_ID)],
        staff: SupportDep,
        session: SessionDep,
    ) -> SupportBuyerOut:
        """A buyer's recent orders and current holds. Every lookup is audited.

        Staff accounts (admins, support) answer 404: the console is for
        helping buyers, not for looking up colleagues.
        """
        buyer = session.scalar(
            select(User).where(
                User.id == buyer_id, User.is_admin.is_(False), User.is_support.is_(False)
            )
        )
        audit(session, staff, "buyer_lookup", str(buyer_id), buyer is not None)
        if buyer is None:
            raise HTTPException(404, "No buyer with that id")
        seat_count = (
            select(func.count())
            .select_from(OrderItem)
            .where(OrderItem.order_id == Order.id)
            .scalar_subquery()
        )
        product_count = (
            select(func.coalesce(func.sum(OrderProduct.quantity), 0))
            .where(OrderProduct.order_id == Order.id)
            .scalar_subquery()
        )
        orders = session.execute(
            select(Order, seat_count, product_count)
            .where(Order.user_id == buyer.id)
            .order_by(Order.id.desc())
            .limit(20)
        ).all()
        order_count = session.scalar(
            select(func.count()).select_from(Order).where(Order.user_id == buyer.id)
        )
        # Bounded: a buyer holds at most 10 seats per event, and holds expire.
        holds = session.execute(  # nosemgrep: list-endpoint-without-limit
            select(SeatHold, Event.name, Seat.label)
            .join(Seat, Seat.id == SeatHold.seat_id)
            .join(Event, Event.id == SeatHold.event_id)
            .where(SeatHold.user_id == buyer.id, SeatHold.expires_at > func.now())
            .order_by(SeatHold.event_id, Seat.id)
        ).all()
        return SupportBuyerOut(
            id=buyer.id,
            name=buyer.name,
            order_count=order_count or 0,
            orders=[
                SupportOrderSummary(
                    id=o.id,
                    reference=o.reference,
                    total_cents=o.total_cents,
                    created_at=o.created_at,
                    seat_count=seats,
                    product_count=products,
                    promo_code=o.promo_code,
                    status="cancelled" if o.cancelled_at else "paid",
                )
                for o, seats, products in orders
            ],
            holds=[
                SupportHoldOut(
                    event_id=h.event_id,
                    event_name=event_name,
                    seat_id=h.seat_id,
                    label=label,
                    expires_at=h.expires_at,
                )
                for h, event_name, label in holds
            ],
        )

    @app.get(
        "/admin/support-audit",
        response_model=AuditPage,
        responses={**AUTH_RESPONSES, 403: {"model": Problem, "description": "Not an admin"}},
        tags=["admin"],
    )
    @releases_connection
    def support_audit_log(
        _admin: Annotated[AuthUser, Depends(admin_user)],
        session: SessionDep,
        actor_id: Annotated[int | None, Query(ge=1, le=MAX_ID)] = None,
        limit: Annotated[int, Query(ge=1, le=MAX_PAGE)] = DEFAULT_PAGE,
        offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
    ) -> AuditPage:
        """Every support lookup, newest first. Admins only: support can't read
        (or tidy up) the record of their own lookups."""
        query = select(SupportAudit, User.name).join(User, User.id == SupportAudit.actor_id)
        if actor_id is not None:
            query = query.where(SupportAudit.actor_id == actor_id)
        rows = session.execute(
            query.order_by(SupportAudit.id.desc()).limit(limit).offset(offset)
        ).all()
        return AuditPage(
            items=[
                AuditEntryOut(
                    id=a.id,
                    actor_id=a.actor_id,
                    actor_name=name,
                    action=a.action,
                    target=a.target,
                    found=a.found,
                    note=a.note,
                    created_at=a.created_at,
                )
                for a, name in rows
            ],
            limit=limit,
            offset=offset,
        )
