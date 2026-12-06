"""Joining, checking and leaving the waitlist for a sold-out event (app/waitlist.py)."""

from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Response
from sqlalchemy import text
from sqlalchemy.orm import Session

from app import waitlist
from app.api_common import (
    AUTH_RESPONSES,
    NOT_FOUND,
    AuthUser,
    EventId,
    _require_event,
    releases_connection,
)
from app.context import Context
from app.schemas import Problem, WaitlistOffer, WaitlistOut

SEATS_ON_SALE = "Seats are still on sale for this event: pick one instead of joining the waitlist."


def add_routes(app: FastAPI, c: Context) -> None:
    SessionDep = Annotated[Session, Depends(c.get_session)]
    UserDep = Annotated[AuthUser, Depends(c.current_user)]
    offer_seconds = c.settings.waitlist_offer_seconds

    def _latest(session: Session, user: AuthUser, event_id: int) -> WaitlistOut | None:
        row = session.execute(
            text(
                "SELECT w.id, w.status, w.joined_at, w.offer_seat_id, w.offer_expires_at, s.label "
                "FROM waitlist_entries w LEFT JOIN seats s ON s.id = w.offer_seat_id "
                "WHERE w.event_id = :event AND w.user_id = :user "
                "ORDER BY w.joined_at DESC, w.id DESC LIMIT 1"
            ),
            {"event": event_id, "user": user.id},
        ).first()
        if row is None:
            return None
        position = None
        if row.status == "waiting":
            position = session.scalar(
                text(
                    "SELECT count(*) FROM waitlist_entries WHERE event_id = :event "
                    "AND status = 'waiting' AND (joined_at, id) <= (:joined, :id)"
                ),
                {"event": event_id, "joined": row.joined_at, "id": row.id},
            )
        offer = None
        if row.status == "offered" and row.offer_seat_id is not None:
            offer = WaitlistOffer(
                seat_id=row.offer_seat_id, seat_label=row.label, expires_at=row.offer_expires_at
            )
        return WaitlistOut(event_id=event_id, status=row.status, position=position, offer=offer)

    @app.put(
        "/events/{event_id}/waitlist",
        response_model=WaitlistOut,
        responses={
            **AUTH_RESPONSES,
            **NOT_FOUND,
            409: {"model": Problem, "description": "Seats are still on sale"},
        },
        tags=["waitlist"],
    )
    @releases_connection
    def join_waitlist(event_id: EventId, user: UserDep, session: SessionDep) -> WaitlistOut:
        """Join the line for a sold-out event. Safe to repeat: you keep your place.

        When a seat comes back (a cancellation, a hold that runs out), it's held
        for the buyer at the front of the line, who has a while to buy it.
        """
        _require_event(session, event_id)
        waitlist.advance(session, event_id, offer_seconds)
        current = _latest(session, user, event_id)
        if current is not None and current.status in ("waiting", "offered"):
            session.commit()
            return current
        if waitlist.free_seat_count(session, event_id) > 0:
            session.commit()
            raise HTTPException(409, SEATS_ON_SALE)
        session.execute(
            text(
                "INSERT INTO waitlist_entries (event_id, user_id, status) "
                "VALUES (:e, :u, 'waiting')"
            ),
            {"e": event_id, "u": user.id},
        )
        joined = _latest(session, user, event_id)
        session.commit()
        assert joined is not None
        return joined

    @app.get(
        "/events/{event_id}/waitlist",
        response_model=WaitlistOut,
        responses={**AUTH_RESPONSES, 404: {"model": Problem, "description": "Not on the waitlist"}},
        tags=["waitlist"],
    )
    @releases_connection
    def get_waitlist(event_id: EventId, user: UserDep, session: SessionDep) -> WaitlistOut:
        """Your place in line, your offer if you have one, or how your last place ended."""
        _require_event(session, event_id)
        waitlist.advance(session, event_id, offer_seconds)
        current = _latest(session, user, event_id)
        session.commit()
        if current is None:
            raise HTTPException(404, "You haven't joined the waitlist for this event")
        return current

    @app.delete(
        "/events/{event_id}/waitlist",
        status_code=204,
        responses={**AUTH_RESPONSES, **NOT_FOUND},
        tags=["waitlist"],
    )
    @releases_connection
    def leave_waitlist(event_id: EventId, user: UserDep, session: SessionDep) -> Response:
        """Leave the line, or turn down your offer, which goes to the next buyer. Safe to repeat."""
        _require_event(session, event_id)
        waitlist.advance(session, event_id, offer_seconds)
        offered = session.scalar(
            text(
                "UPDATE waitlist_entries SET status = 'left' WHERE event_id = :e AND user_id = :u "
                "AND status IN ('waiting', 'offered') RETURNING offer_seat_id"
            ),
            {"e": event_id, "u": user.id},
        )
        if offered is not None:
            session.execute(
                text("DELETE FROM seat_holds WHERE seat_id = :s AND user_id = :u"),
                {"s": offered, "u": user.id},
            )
            waitlist.advance(session, event_id, offer_seconds)
        session.commit()
        return Response(status_code=204)
