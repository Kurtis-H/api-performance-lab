"""Events, their seats, stats and add-ons, and creating events (admin)."""

from typing import Annotated

from fastapi import Depends, FastAPI, Query
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.api_common import (
    AUTH_RESPONSES,
    AVAILABLE_ON_EVENT,
    BAD_BODY,
    NOT_FOUND,
    STATS_RECOMPUTES,
    AuthUser,
    EventId,
    Paging,
    _event_out,
    _layout,
    _product_out,
    _require_event,
    releases_connection,
)
from app.context import Context
from app.db import (
    Event,
    Product,
    Seat,
    SeatHold,
)
from app.schemas import (
    EventCreated,
    EventIn,
    EventOut,
    EventPage,
    EventStats,
    Problem,
    ProductOut,
    SeatOut,
    SeatPage,
)


def add_routes(app: FastAPI, c: Context) -> None:
    PagingDep = Annotated[Paging, Depends(c.paging_dep)]
    SessionDep = Annotated[Session, Depends(c.get_session)]
    admin_user = c.admin_user
    debug_buffer = c.debug_buffer
    settings = c.settings
    stats_cache = c.stats_cache

    @app.get("/events", response_model=EventPage, tags=["events"])
    @releases_connection
    def list_events(session: SessionDep, page: PagingDep) -> EventPage:
        total = session.scalar(text("SELECT count(*) FROM events")) or 0

        if settings.has("n_plus_one"):
            # Problem: n_plus_one. One query for the page, then one more per event.
            rows = session.execute(
                select(Event).order_by(Event.id).limit(page.limit).offset(page.offset)
            ).scalars()
            items = []
            for event in rows:
                available = session.scalar(text(AVAILABLE_ON_EVENT), {"id": event.id})
                items.append(_event_out(event, available or 0))
        else:
            # Fix: count seats for the whole page in the same query. Each count is a
            # subquery on the (event_id, status) index, so it reads only this page's
            # seats. (Joining seats and grouping made the planner scan every seat in
            # the table; the query plan gate, perf/plans.py, caught it.)
            result = session.execute(
                text(
                    "SELECT e.id, e.name, e.venue, e.starts_at, e.time_zone, "
                    "       (SELECT count(*) FROM seats s "
                    "         WHERE s.event_id = e.id AND s.status = 'available') "
                    "     - (SELECT count(*) FROM seat_holds h "
                    "         JOIN seats hs ON hs.id = h.seat_id AND hs.status = 'available' "
                    "         WHERE h.event_id = e.id AND h.expires_at > now()) AS available "
                    "FROM (SELECT * FROM events ORDER BY id LIMIT :limit OFFSET :offset) e "
                    "ORDER BY e.id"
                ),
                {"limit": page.limit, "offset": page.offset},
            )
            items = [
                EventOut(
                    id=r.id,
                    name=r.name,
                    venue=r.venue,
                    starts_at=r.starts_at,
                    time_zone=r.time_zone,
                    available_seats=r.available,
                )
                for r in result
            ]
        return EventPage(items=items, total=total, limit=page.limit, offset=page.offset)

    @app.get("/events/{event_id}", response_model=EventOut, responses=NOT_FOUND, tags=["events"])
    @releases_connection
    def get_event(event_id: EventId, session: SessionDep) -> EventOut:
        event = _require_event(session, event_id)
        available = session.scalar(text(AVAILABLE_ON_EVENT), {"id": event_id})
        return _event_out(event, available or 0)

    @app.get(
        "/events/{event_id}/seats",
        response_model=SeatPage,
        responses=NOT_FOUND,
        tags=["events"],
    )
    @releases_connection
    def list_seats(
        event_id: EventId,
        session: SessionDep,
        page: PagingDep,
        status: Annotated[str, Query(pattern="^(available|held|sold)$")] = "available",
    ) -> SeatPage:
        _require_event(session, event_id)
        held = (
            select(SeatHold.seat_id)
            .where(SeatHold.seat_id == Seat.id, SeatHold.expires_at > func.now())
            .exists()
        )
        wanted = {
            "available": (Seat.status == "available") & ~held,
            "held": (Seat.status == "available") & held,
            "sold": Seat.status == "sold",
        }[status]
        seats = session.execute(
            select(Seat)
            .where(Seat.event_id == event_id, wanted)
            .order_by(Seat.id)
            .limit(page.limit)
            .offset(page.offset)
        ).scalars()
        items = [
            SeatOut(
                id=s.id,
                label=s.label,
                price_cents=s.price_cents,
                status=status,
                section=s.section,
                row=s.row,
                number=s.number,
            )
            for s in seats
        ]
        debug_buffer.append({"event_id": event_id, "seats": [i.model_dump() for i in items]})
        return SeatPage(items=items, limit=page.limit, offset=page.offset)

    @app.get(
        "/events/{event_id}/stats",
        response_model=EventStats,
        responses=NOT_FOUND,
        tags=["events"],
    )
    @releases_connection
    def event_stats(event_id: EventId, session: SessionDep) -> EventStats:
        # The cache is checked before touching the database, so a cache hit
        # never takes a pooled connection. (Checking the event first meant
        # every request waiting on a recompute held a connection, and a crowd
        # of 100 emptied the pool.) A 404 raised inside compute isn't cached.

        def compute() -> EventStats:
            _require_event(session, event_id)
            STATS_RECOMPUTES.inc()
            if settings.stats_delay_ms:
                session.execute(text("SELECT pg_sleep(:s)"), {"s": settings.stats_delay_ms / 1000})
            row = session.execute(
                text(
                    "SELECT count(*) AS total, "
                    "       count(*) FILTER (WHERE status = 'sold') AS sold, "
                    "       coalesce(sum(price_cents) FILTER (WHERE status = 'sold'), 0) "
                    "         AS revenue "
                    "FROM seats WHERE event_id = :id"
                ),
                {"id": event_id},
            ).one()
            return EventStats(
                event_id=event_id,
                seats_total=row.total,
                seats_sold=row.sold,
                revenue_cents=row.revenue,
            )

        return stats_cache.get_or_compute(event_id, compute)

    @app.get(
        "/events/{event_id}/products",
        response_model=list[ProductOut],
        responses=NOT_FOUND,
        tags=["shop"],
    )
    @releases_connection
    def event_products(event_id: EventId, session: SessionDep) -> list[ProductOut]:
        """Add-ons for an event, such as parking and drinks. They need a seat at the event."""
        _require_event(session, event_id)
        return [
            _product_out(p)
            # Bounded: an event's add-ons (parking, drinks), a handful set by admins.
            for p in session.scalars(  # nosemgrep: list-endpoint-without-limit
                select(Product).where(Product.event_id == event_id).order_by(Product.id)
            )
        ]

    @app.post(
        "/admin/events",
        status_code=201,
        response_model=EventCreated,
        responses={
            **AUTH_RESPONSES,
            **BAD_BODY,
            403: {"model": Problem, "description": "Not an admin"},
        },
        tags=["admin"],
    )
    @releases_connection
    def create_event(
        body: EventIn,
        _admin: Annotated[AuthUser, Depends(admin_user)],
        session: SessionDep,
    ) -> EventCreated:
        event = Event(
            name=body.name, venue=body.venue, starts_at=body.starts_at, time_zone=body.time_zone
        )
        session.add(event)
        session.flush()
        layout = _layout(body)
        # One statement for every seat, however many sections: arrays unnested
        # side by side, so creating an event costs the same queries as before.
        # ORDER BY the array position, so seat ids follow seating order.
        session.execute(
            text(
                "INSERT INTO seats "
                "(event_id, label, price_cents, status, section, seat_row, seat_number) "
                "SELECT :event, l, p, 'available', s, r, n "
                "FROM unnest(CAST(:labels AS text[]), CAST(:prices AS int[]), "
                "CAST(:sections AS text[]), CAST(:rows AS text[]), CAST(:numbers AS int[])) "
                "WITH ORDINALITY AS t(l, p, s, r, n, i) ORDER BY i"
            ),
            {
                "event": event.id,
                "labels": [f"{row}-{n}" for _, row, n, _ in layout],
                "prices": [price for *_, price in layout],
                "sections": [section for section, *_ in layout],
                "rows": [row for _, row, _, _ in layout],
                "numbers": [n for _, _, n, _ in layout],
            },
        )
        session.commit()
        return EventCreated(id=event.id, seats=len(layout))
