"""Event times in the venue's time zone (Round 3 portfolio review, A2).

starts_at is an instant (UTC on the wire). Shown in the viewer's own zone, a
7 PM show in Utah read as 9 PM to a buyer in New York, with no zone named. Each
event now carries its venue's IANA zone, and the receipt prints its times in
it, named, with the right abbreviation on both sides of a daylight saving change.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import get_args
from zoneinfo import ZoneInfo

import httpx
import pytest
from sqlalchemy import Engine, text

from app.config import Settings
from app.db import DEFAULT_TIME_ZONE, init_db, pending_migrations
from app.mail import Line, receipt, when
from app.schemas import TimeZoneName
from app.seed import ADMIN_KEY

ADMIN = {"X-API-Key": ADMIN_KEY}


def make_event(client: httpx.Client, **fields: object) -> httpx.Response:
    return client.post(
        "/admin/events",
        headers=ADMIN,
        json={
            "name": "Zone test",
            "venue": "Somewhere",
            "starts_at": "2027-06-01T19:00:00+00:00",
            "seats": 1,
            "price_cents": 1000,
            **fields,
        },
    )


def test_an_event_says_which_time_zone_its_venue_is_in(client: httpx.Client) -> None:
    created = make_event(client, time_zone="America/New_York")
    assert created.status_code == 201, created.text
    event = client.get(f"/events/{created.json()['id']}").json()
    assert event["time_zone"] == "America/New_York"


def test_events_made_without_a_zone_are_in_utah(client: httpx.Client) -> None:
    created = make_event(client)
    event = client.get(f"/events/{created.json()['id']}").json()
    assert event["time_zone"] == DEFAULT_TIME_ZONE == "America/Denver"
    # The list says the same as the event.
    page = client.get("/events", params={"limit": 100, "offset": 0}).json()
    assert all(e["time_zone"] for e in page["items"])


@pytest.mark.parametrize(
    "zone", ["Mars/Olympus_Mons", "Europe/London", "../../etc/passwd", "", "America/Denver "]
)
def test_a_zone_outside_the_us_list_is_refused(client: httpx.Client, zone: str) -> None:
    created = make_event(client, time_zone=zone)
    assert created.status_code == 422, created.text


@pytest.mark.parametrize(
    ("instant", "expected"),
    [
        # Utah: MST in winter, MDT in summer.
        (datetime(2027, 1, 15, 2, 0, tzinfo=UTC), "Thu 14 Jan 2027, 7:00 PM MST"),
        (datetime(2027, 7, 15, 1, 0, tzinfo=UTC), "Wed 14 Jul 2027, 7:00 PM MDT"),
        # Clocks go forward at 2 AM on Sunday 14 March 2027: 8:59 UTC is still
        # MST (1:59 AM); 9:00 UTC is 3:00 AM MDT, and 2:30 AM never happens.
        (datetime(2027, 3, 14, 8, 59, tzinfo=UTC), "Sun 14 Mar 2027, 1:59 AM MST"),
        (datetime(2027, 3, 14, 9, 0, tzinfo=UTC), "Sun 14 Mar 2027, 3:00 AM MDT"),
        # Clocks go back at 2 AM on Sunday 7 November 2027: 1:30 AM happens twice.
        (datetime(2027, 11, 7, 7, 30, tzinfo=UTC), "Sun 07 Nov 2027, 1:30 AM MDT"),
        (datetime(2027, 11, 7, 8, 30, tzinfo=UTC), "Sun 07 Nov 2027, 1:30 AM MST"),
    ],
)
def test_times_are_shown_in_the_venue_zone_across_daylight_saving(
    instant: datetime, expected: str
) -> None:
    assert when(instant, "America/Denver") == expected


def test_a_cancel_deadline_across_a_daylight_saving_change_is_24_real_hours() -> None:
    """An event at 7 PM MDT on Sunday 14 March: 24 hours earlier is 6 PM MST on
    Saturday, not 7 PM. The deadline is an instant; only its wall time shifts."""
    starts = datetime(2027, 3, 15, 1, 0, tzinfo=UTC)  # Sun 14 Mar, 7:00 PM MDT
    assert when(starts, "America/Denver") == "Sun 14 Mar 2027, 7:00 PM MDT"
    assert when(starts - timedelta(hours=24), "America/Denver") == "Sat 13 Mar 2027, 6:00 PM MST"


def test_the_receipt_prints_the_deadline_in_the_venue_zone() -> None:
    message = receipt(
        "ada@example.com",
        "BK-TEST-0001",
        [Line("Seat A1", 2500)],
        0,
        None,
        2500,
        datetime(2027, 6, 1, 0, 0, tzinfo=UTC),
        "America/New_York",
    )
    assert "until Mon 31 May 2027, 8:00 PM EDT" in message.get_content()


def test_a_receipt_without_a_venue_falls_back_to_utc() -> None:
    assert when(datetime(2027, 6, 1, 19, 0, tzinfo=UTC)) == "Tue 01 Jun 2027, 7:00 PM UTC"


def test_upgrading_keeps_every_event_and_gives_it_the_default_zone(
    engine: Engine, settings: Settings
) -> None:
    """Data survives the migration (A6): events written before the column
    existed read back unchanged, with Utah as their zone."""
    with engine.begin() as conn:
        before = conn.execute(
            text("SELECT id, name, venue, starts_at FROM events ORDER BY id")
        ).all()
        # Back to the previous release's schema: no column, migration not run.
        conn.execute(text("ALTER TABLE events DROP COLUMN time_zone"))
        conn.execute(text("DELETE FROM schema_migrations WHERE name = 'event time zones'"))
    assert pending_migrations(engine) == ["event time zones"]
    init_db(engine, with_seat_index=not settings.has("missing_index"))
    assert pending_migrations(engine) == []
    with engine.connect() as conn:
        after = conn.execute(
            text("SELECT id, name, venue, starts_at, time_zone FROM events ORDER BY id")
        ).all()
    assert [tuple(r)[:4] for r in after] == [tuple(r) for r in before]
    assert {r.time_zone for r in after} == {DEFAULT_TIME_ZONE}


def test_every_zone_the_api_offers_is_a_real_iana_zone() -> None:
    for zone in get_args(TimeZoneName):
        assert ZoneInfo(zone).key == zone
