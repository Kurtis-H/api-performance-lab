"""The waitlist: released seats go to the buyers waiting, in the order they joined.

An offer is a seat hold for the buyer next in line, for waitlist_offer_seconds,
so buying it is an ordinary order and no one else can take it meanwhile. There
is no background job: advance() settles the line whenever something could
have changed it, inside the transaction that changed it:

- an order is cancelled (its seats come back),
- anyone holds or buys seats at an event with a line (so an expired hold or
  offer reaches the line before a stranger can grab it),
- a buyer joins, checks, or leaves the line.

advance() takes a transaction-level advisory lock per event, so two of them
can't hand the same seat to two buyers, or skip someone. Seats are then locked
in id order with SKIP LOCKED: a seat another transaction is buying or
releasing is left for that transaction's own advance() to see.
"""

from __future__ import annotations

from prometheus_client import Counter
from sqlalchemy import text
from sqlalchemy.orm import Session

WAITLIST_OFFERS = Counter("waitlist_offers_total", "Released seats offered to the waitlist")
WAITLIST_ENDED = Counter("waitlist_ended_total", "Waitlist offers that ended", ["how"])

# The first key of the advisory lock, so it can't collide with other advisory locks.
_LOCK_SPACE = 4_207


def lines_for_seats(session: Session, seat_ids: list[int]) -> list[int]:
    """The events these seats belong to that have a line: one query, for the hot paths."""
    if not seat_ids:
        return []
    return list(
        session.scalars(
            text(
                "SELECT DISTINCT s.event_id FROM seats s "
                "WHERE s.id = ANY(:seats) AND EXISTS (SELECT 1 FROM waitlist_entries w "
                "  WHERE w.event_id = s.event_id AND w.status IN ('waiting', 'offered')) "
                "ORDER BY s.event_id"
            ),
            {"seats": sorted(set(seat_ids))},
        )
    )


def has_line(session: Session, event_ids: list[int]) -> list[int]:
    """The events among these that have buyers waiting or holding an offer."""
    if not event_ids:
        return []
    return list(
        session.scalars(
            text(
                "SELECT DISTINCT event_id FROM waitlist_entries "
                "WHERE event_id = ANY(:events) AND status IN ('waiting', 'offered') "
                "ORDER BY event_id"
            ),
            {"events": sorted(set(event_ids))},
        )
    )


def advance(session: Session, event_id: int, offer_seconds: int) -> None:
    """Close finished offers, then offer every free seat to the line, oldest first.

    The caller commits. Safe to call any number of times.
    """
    session.execute(
        text("SELECT pg_advisory_xact_lock(:space, :event)"),
        {"space": _LOCK_SPACE, "event": event_id},
    )
    # 1. Offers that ended: bought if the seat was sold to this buyer (in an
    #    order not since cancelled), otherwise expired or given up.
    ended: list[str] = list(
        session.execute(
            text(
                "WITH settled AS ("
                "  SELECT w.id, EXISTS ("
                "    SELECT 1 FROM order_items i JOIN orders o ON o.id = i.order_id "
                "    WHERE i.seat_id = w.offer_seat_id AND o.user_id = w.user_id "
                "      AND o.cancelled_at IS NULL) AS bought, EXISTS ("
                "    SELECT 1 FROM seat_holds h WHERE h.seat_id = w.offer_seat_id "
                "      AND h.user_id = w.user_id AND h.expires_at > now()) AS held "
                "  FROM waitlist_entries w WHERE w.event_id = :event AND w.status = 'offered') "
                "UPDATE waitlist_entries w "
                "SET status = CASE WHEN settled.bought THEN 'bought' ELSE 'expired' END "
                "FROM settled WHERE w.id = settled.id AND (settled.bought OR NOT settled.held) "
                "RETURNING w.status"
            ),
            {"event": event_id},
        ).scalars()
    )
    for how in ended:
        WAITLIST_ENDED.labels(how).inc()

    # 2. Free seats (on sale, no live hold), and the line, oldest first.
    free = list(
        session.scalars(
            text(
                "SELECT s.id FROM seats s WHERE s.event_id = :event AND s.status = 'available' "
                "AND NOT EXISTS (SELECT 1 FROM seat_holds h "
                "                WHERE h.seat_id = s.id AND h.expires_at > now()) "
                "ORDER BY s.id FOR UPDATE OF s SKIP LOCKED"
            ),
            {"event": event_id},
        )
    )
    if not free:
        return
    line = list(
        session.execute(
            text(
                "SELECT id, user_id FROM waitlist_entries "
                "WHERE event_id = :event AND status = 'waiting' "
                "ORDER BY joined_at, id LIMIT :n"
            ),
            {"event": event_id, "n": len(free)},
        )
    )
    for (entry_id, user_id), seat_id in zip(line, free, strict=False):
        # Any hold row left on the seat has expired; the seat is the offer now.
        session.execute(text("DELETE FROM seat_holds WHERE seat_id = :seat"), {"seat": seat_id})
        session.execute(
            text(
                "INSERT INTO seat_holds (seat_id, event_id, user_id, expires_at) "
                "VALUES (:seat, :event, :user, now() + make_interval(secs => :secs))"
            ),
            {"seat": seat_id, "event": event_id, "user": user_id, "secs": offer_seconds},
        )
        session.execute(
            text(
                "UPDATE waitlist_entries SET status = 'offered', offer_seat_id = :seat, "
                "offer_expires_at = now() + make_interval(secs => :secs) WHERE id = :id"
            ),
            {"seat": seat_id, "secs": offer_seconds, "id": entry_id},
        )
        WAITLIST_OFFERS.inc()


def free_seat_count(session: Session, event_id: int) -> int:
    return int(
        session.scalar(
            text(
                "SELECT count(*) FROM seats s WHERE s.event_id = :event "
                "AND s.status = 'available' AND NOT EXISTS (SELECT 1 FROM seat_holds h "
                "WHERE h.seat_id = s.id AND h.expires_at > now())"
            ),
            {"event": event_id},
        )
        or 0
    )
