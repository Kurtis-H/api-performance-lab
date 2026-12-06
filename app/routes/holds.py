"""Seat holds: holding seats for a while, with a time limit (pentest BP-09)."""

import math
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Response
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app import waitlist as waitlist_core
from app.api_common import (
    AUTH_RESPONSES,
    BAD_BODY,
    HELD_BY_ANOTHER,
    HOLD_LIMIT_HIT,
    HOLDS_PLACED,
    NOT_FOUND,
    AuthUser,
    EventId,
    _check_buyer_cap,
    _check_holds,
    _check_seats,
    _require_event,
    releases_connection,
)
from app.context import Context
from app.db import (
    Seat,
    SeatHold,
)
from app.ratelimit import RateLimiter
from app.schemas import (
    HoldIn,
    HoldOut,
    Problem,
)


def add_routes(app: FastAPI, c: Context) -> None:
    SessionDep = Annotated[Session, Depends(c.get_session)]
    UserDep = Annotated[AuthUser, Depends(c.current_user)]
    settings = c.settings

    def _hold_window(session: Session, user: AuthUser, event_id: int) -> datetime | None:
        """The latest a hold of this buyer's on this event may last (pentest BP-09).

        The window starts at their first hold and lasts hold_max_seconds,
        however often they renew; then they can't hold seats for this event
        until the cooling-off time has passed too, when a new window starts.
        The buyer's row is already locked (by the buyer cap), so two of their
        requests can't both start a window. None when the limit is off.
        """
        if not settings.hold_max_seconds:
            return None
        started, now = session.execute(
            text(
                "INSERT INTO hold_windows (user_id, event_id, started_at) "
                "VALUES (:user, :event, now()) "
                "ON CONFLICT (user_id, event_id) DO UPDATE SET started_at = CASE "
                "  WHEN hold_windows.started_at + make_interval(secs => :max + :cool) <= now() "
                "  THEN now() ELSE hold_windows.started_at END "
                "RETURNING started_at, now()"
            ),
            {
                "user": user.id,
                "event": event_id,
                "max": settings.hold_max_seconds,
                "cool": settings.hold_cooldown_seconds,
            },
        ).one()
        ends = started + timedelta(seconds=settings.hold_max_seconds)
        if now >= ends:
            HOLD_LIMIT_HIT.inc()
            again = ends + timedelta(seconds=settings.hold_cooldown_seconds)
            wait = (again - now).total_seconds()
            minutes = settings.hold_max_seconds // 60
            raise HTTPException(
                409,
                f"You've held seats for this event for {minutes} minutes. Buy them now, "
                f"or hold seats again in {max(1, math.ceil(wait / 60))} minutes.",
                headers={"Retry-After": RateLimiter.retry_after_header(wait)},
            )
        return ends

    @app.put(
        "/events/{event_id}/hold",
        response_model=HoldOut,
        responses={
            **AUTH_RESPONSES,
            **BAD_BODY,
            404: {"model": Problem, "description": "The event or a seat does not exist"},
            409: {
                "model": Problem,
                "description": "A seat is sold or held by someone else, or over the buyer limit",
            },
        },
        tags=["holds"],
    )
    @releases_connection
    def hold_seats(event_id: EventId, body: HoldIn, user: UserDep, session: SessionDep) -> HoldOut:
        """Hold these seats for a while, so no one else can buy them.

        Replaces any seats you already hold for this event, and restarts the
        timer. Buy them with POST /orders before the hold expires.
        """
        _require_event(session, event_id)
        # A seat back on sale goes to the waitlist first (app/waitlist.py).
        if waitlist_core.has_line(session, [event_id]):
            waitlist_core.advance(session, event_id, settings.waitlist_offer_seconds)
        seat_ids = sorted(set(body.seat_ids))
        if len(seat_ids) != len(body.seat_ids):
            raise HTTPException(409, "The same seat is listed twice")
        if settings.has("hold_race"):
            # Problem: hold_race. Read the holds in the same statement that locks
            # the seats, saving a query. Under READ COMMITTED the statement that
            # waited for the lock still sees the holds from before it waited.
            rows = session.execute(
                select(Seat, SeatHold.user_id, SeatHold.expires_at)
                .outerjoin(SeatHold, SeatHold.seat_id == Seat.id)
                .where(Seat.id.in_(seat_ids), Seat.event_id == event_id)
                .order_by(Seat.id)
                .with_for_update(of=Seat)
            ).all()
            seats = [row[0] for row in rows]
            _check_seats(seats, seat_ids)
            now = datetime.now(UTC)
            if any(u not in (None, user.id) and e > now for _, u, e in rows):
                raise HTTPException(409, HELD_BY_ANOTHER)
        else:
            # Fix: lock the seats (in id order, like orders, so holds and
            # orders can't deadlock), then check holds in a statement of its own.
            seats = list(
                session.execute(
                    select(Seat)
                    .where(Seat.id.in_(seat_ids), Seat.event_id == event_id)
                    .order_by(Seat.id)
                    .with_for_update()
                ).scalars()
            )
            _check_seats(seats, seat_ids)
            _check_holds(session, user, seat_ids)
        _check_buyer_cap(session, user, seats, settings.max_seats_per_buyer_per_event)
        hold_until = _hold_window(session, user, event_id)
        # Any hold rows left on these seats are expired or ours.
        session.execute(
            delete(SeatHold).where(
                (SeatHold.user_id == user.id) & (SeatHold.event_id == event_id)
                | SeatHold.seat_id.in_(seat_ids)
            )
        )
        expires_at = session.scalars(
            text(
                "INSERT INTO seat_holds (seat_id, event_id, user_id, expires_at) "
                "SELECT unnest(CAST(:ids AS bigint[])), :event, :user, "
                "       LEAST(now() + make_interval(secs => :secs), "
                "             COALESCE(CAST(:until AS timestamptz), 'infinity')) "
                "RETURNING expires_at"
            ),
            {
                "ids": seat_ids,
                "event": event_id,
                "user": user.id,
                "secs": settings.hold_seconds,
                "until": hold_until,
            },
        ).first()
        session.commit()
        HOLDS_PLACED.inc()
        assert expires_at is not None
        return HoldOut(event_id=event_id, seat_ids=seat_ids, expires_at=expires_at)

    @app.get(
        "/events/{event_id}/hold",
        response_model=HoldOut,
        responses={**AUTH_RESPONSES, 404: {"model": Problem, "description": "No seats held"}},
        tags=["holds"],
    )
    @releases_connection
    def get_hold(event_id: EventId, user: UserDep, session: SessionDep) -> HoldOut:
        """The seats you hold for this event, and when the hold ends."""
        _require_event(session, event_id)
        # Bounded: one buyer's hold on one event, at most 10 seats.
        rows = session.execute(  # nosemgrep: list-endpoint-without-limit
            select(SeatHold.seat_id, SeatHold.expires_at)
            .join(Seat, Seat.id == SeatHold.seat_id)
            .where(
                SeatHold.user_id == user.id,
                SeatHold.event_id == event_id,
                SeatHold.expires_at > func.now(),
                Seat.status == "available",
            )
            .order_by(SeatHold.seat_id)
        ).all()
        if not rows:
            raise HTTPException(404, "You don't hold any seats for this event")
        return HoldOut(
            event_id=event_id,
            seat_ids=[r.seat_id for r in rows],
            expires_at=min(r.expires_at for r in rows),
        )

    @app.delete(
        "/events/{event_id}/hold",
        status_code=204,
        responses={**AUTH_RESPONSES, **NOT_FOUND},
        tags=["holds"],
    )
    @releases_connection
    def release_hold(event_id: EventId, user: UserDep, session: SessionDep) -> Response:
        """Let go of the seats you hold for this event. Safe to repeat."""
        _require_event(session, event_id)
        session.execute(
            delete(SeatHold).where(SeatHold.user_id == user.id, SeatHold.event_id == event_id)
        )
        session.commit()
        return Response(status_code=204)
