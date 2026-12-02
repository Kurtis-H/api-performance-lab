"""Query plan gate: fail CI when a query the API runs gets a worse plan.

The query-count gate catches extra queries. This catches a query that stays the
same in number but gets slow: an index dropped, or a query rewritten so the
index can't be used. EXPLAIN on a small test table can't show that (the planner
rightly scans a few hundred rows), so this seeds a production-sized dataset
first: 200 events with 500 seats each, 100,000 seats.

It captures the SQL the API really runs during real journeys (browsing, holding
seats, buying, reading orders), runs EXPLAIN on each statement, and compares the
plans with perf/plans.json:

- a sequential scan on a table with more than 10,000 rows fails
- an estimated cost more than twice the baseline's fails

    python -m perf.plans check            # compare with perf/plans.json
    python -m perf.plans record           # write a new baseline (review the diff)

It uses its own database, booking_plans, next to the one in DATABASE_URL.
"""

from __future__ import annotations

import argparse
import contextvars
import json
import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.engine import make_url

from app.config import Settings
from app.db import init_db, make_engine
from app.main import create_app
from app.seed import reset, seed, user_key

BASELINE = Path(__file__).with_name("plans.json")
EVENTS, SEATS_PER_EVENT, USERS = 200, 500, 300
BIG_TABLE_ROWS = 10_000
MAX_COST_GROWTH = 2.0
SCANS = {"Seq Scan", "Index Scan", "Index Only Scan", "Bitmap Heap Scan"}

journey: contextvars.ContextVar[str] = contextvars.ContextVar("journey", default="")


@dataclass
class Plan:
    journey: str
    sql: str
    cost: float
    scans: list[tuple[str, str]]  # (relation, scan type)

    @property
    def key(self) -> str:
        return f"{self.journey}: {normalize(self.sql)}"


def normalize(sql: str) -> str:
    """One line, parameters and literal numbers as ?, so a statement keeps its key across runs."""
    sql = re.sub(r"%\([a-z_0-9]+\)s|\$\d+|\b\d+\b", "?", sql)
    sql = re.sub(r"\(\?(, \?)+\)", "(?...)", sql)  # IN lists of any length
    return re.sub(r"\s+", " ", sql).strip()


def plans_database(url: str) -> str:
    return make_url(url).set(database="booking_plans").render_as_string(hide_password=False)


def ensure_database(url: str) -> None:
    admin = create_engine(make_url(url).set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        exists = conn.scalar(text("SELECT 1 FROM pg_database WHERE datname = 'booking_plans'"))
        if not exists:
            conn.execute(text("CREATE DATABASE booking_plans"))
    admin.dispose()


def walk(node: dict) -> Iterator[dict]:
    yield node
    for child in node.get("Plans", []):
        yield from walk(child)


def explain(engine: Engine, sql: str, params: Any) -> tuple[float, list[tuple[str, str]]]:
    if isinstance(params, (list, tuple)) and params and isinstance(params[0], dict):
        params = params[0]  # executemany: one row's parameters plan the same
    elif params is not None and not isinstance(params, (list, tuple)):
        params = dict(params)
    with engine.connect() as conn:
        # The driver's own cursor: the statement and parameters exactly as SQLAlchemy sent them.
        raw: Any = conn.connection.dbapi_connection
        with raw.cursor() as cur:
            cur.execute("EXPLAIN (FORMAT JSON) " + sql, params)
            root = cur.fetchone()[0][0]["Plan"]
        conn.rollback()
    scans = sorted(
        {(n["Relation Name"], n["Node Type"]) for n in walk(root) if n["Node Type"] in SCANS}
    )
    return float(root["Total Cost"]), scans


def capture(settings: Settings) -> list[tuple[str, str, Any]]:
    """Run the journeys through the real API and return every statement it sent."""
    seen: list[tuple[str, str, Any]] = []

    def record(
        conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool
    ) -> None:
        if journey.get() and statement.lstrip().upper().startswith(
            ("SELECT", "UPDATE", "DELETE", "WITH")
        ):
            seen.append((journey.get(), statement, parameters))

    event.listen(Engine, "before_cursor_execute", record)
    try:
        with TestClient(create_app(settings)) as api:
            buyer = {"X-API-Key": user_key(42)}

            def step(name: str, method: str, path: str, **kwargs: Any) -> Any:
                token = journey.set(name)
                try:
                    r = api.request(method, path, **kwargs)
                    assert r.status_code < 400, (name, r.status_code, r.text)
                    return r.json() if r.content else None
                finally:
                    journey.reset(token)

            step("browse events", "GET", "/events", params={"limit": 20})
            step("event page", "GET", "/events/150")
            seats = step(
                "available seats",
                "GET",
                "/events/150/seats",
                params={"status": "available", "limit": 50},
            )
            ids = [s["id"] for s in seats["items"][:2]]
            step("hold seats", "PUT", "/events/150/hold", headers=buyer, json={"seat_ids": ids})
            step("read my hold", "GET", "/events/150/hold", headers=buyer)
            order = step("buy", "POST", "/orders", headers=buyer, json={"seat_ids": ids})
            step("my orders", "GET", "/orders", headers=buyer)
            step("one order", "GET", f"/orders/{order['id']}", headers=buyer)
            step("shop", "GET", "/products", params={"limit": 20})
    finally:
        event.remove(Engine, "before_cursor_execute", record)
    return seen


def measure(settings: Settings, engine: Engine) -> list[Plan]:
    plans: dict[str, Plan] = {}
    for name, sql, params in capture(settings):
        cost, scans = explain(engine, sql, params)
        plan = Plan(name, sql, cost, scans)
        plans.setdefault(plan.key, plan)
    return list(plans.values())


def big_tables(engine: Engine) -> dict[str, int]:
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT relname, reltuples::bigint FROM pg_class WHERE relkind = 'r'")
        ).all()
    return {name: count for name, count in rows if count > BIG_TABLE_ROWS}


def problems(plans: list[Plan], baseline: dict[str, dict], big: dict[str, int]) -> list[str]:
    found = []
    for p in plans:
        for relation, scan in p.scans:
            if scan == "Seq Scan" and relation in big:
                rows = f"{big[relation]:,} rows"
                found.append(
                    f"{p.journey}: sequential scan on {relation} ({rows})\n    {normalize(p.sql)}"
                )
        before = baseline.get(p.key)
        if before and before["cost"] > 0 and p.cost > before["cost"] * MAX_COST_GROWTH:
            found.append(
                f"{p.journey}: estimated cost {p.cost:,.0f}, was {before['cost']:,.0f} "
                f"(more than {MAX_COST_GROWTH:g}x)\n    {normalize(p.sql)}"
            )
    return found


def prepare(settings: Settings) -> tuple[Settings, Engine]:
    url = plans_database(settings.database_url)
    ensure_database(settings.database_url)
    settings = settings.with_overrides(
        database_url=url,
        rate_limit_per_minute=0,
        auth_failures_per_minute=0,
        signups_per_hour=0,
        payment_delay_ms=0,
    )
    engine = make_engine(url)
    init_db(engine, with_seat_index=not settings.has("missing_index"))
    reset(engine)
    seed(engine, EVENTS, SEATS_PER_EVENT, USERS)
    with engine.begin() as conn:
        conn.execute(text("ANALYZE"))
    return settings, engine


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Query plan gate")
    ap.add_argument("mode", choices=["check", "record"])
    ap.add_argument(
        "--drop-index",
        action="append",
        default=[],
        help="drop this index after seeding (used to prove the gate catches a lost index)",
    )
    args = ap.parse_args(argv)

    settings, engine = prepare(Settings.from_env())
    with engine.begin() as conn:
        for name in args.drop_index:
            if not re.fullmatch(r"[a-z_0-9]+", name):
                raise SystemExit(f"not an index name: {name}")
            conn.execute(text(f"DROP INDEX IF EXISTS {name}"))  # nosemgrep: sql-built-from-strings
    plans = measure(settings, engine)
    big = big_tables(engine)
    engine.dispose()

    if args.mode == "record":
        BASELINE.write_text(
            json.dumps(
                {
                    p.key: {"cost": round(p.cost, 2), "scans": p.scans}
                    for p in sorted(plans, key=lambda p: p.key)
                },
                indent=2,
            )
            + "\n"
        )
        print(f"recorded {len(plans)} statements to {BASELINE}")
        return 0

    baseline = json.loads(BASELINE.read_text())
    journeys = len({p.journey for p in plans})
    print(f"{len(plans)} statements from {journeys} journeys; big tables: {big}")
    for p in sorted(plans, key=lambda p: p.journey):
        scans = ", ".join(f"{s} on {r}" for r, s in p.scans) or "no table scans"
        print(f"  {p.journey:16} cost {p.cost:>9,.1f}  {scans}")
    new = [p.key for p in plans if p.key not in baseline]
    if new:
        print(f"{len(new)} statement(s) not in the baseline yet (checked for scans only):")
        for key in new:
            print(f"    {key}")
    found = problems(plans, baseline, big)
    for line in found:
        print(f"FAIL  {line}")
    if not found:
        print("ok: no sequential scans on big tables, no cost more than doubled")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
