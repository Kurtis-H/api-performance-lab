"""A rolling deploy: the previous version and this one serve the same database at once.

During a rolling deploy the new version migrates the schema and starts while the
old one is still taking requests, so every migration has to keep the old code
working (expand first, contract in a later deploy). This checks exactly that:

1. a fresh database, migrated and seeded by this version
2. the previous version (a checkout of it, given with --previous) starts on it
3. both serve at the same time, and a buyer journey runs against each:
   browse, read seats, hold, buy, read the order
4. then each version reads the order the other one sold

    python scripts/rolling_deploy.py --previous ../previous
    python scripts/rolling_deploy.py --previous ../previous --break   # must fail
"""

from __future__ import annotations

import argparse
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.config import Settings  # noqa: E402
from app.db import init_db, make_engine  # noqa: E402
from app.seed import reset, seed, user_key  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def fresh_database(url: str) -> str:
    admin = create_engine(make_url(url).set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text("DROP DATABASE IF EXISTS booking_rolling"))
        conn.execute(text("CREATE DATABASE booking_rolling"))
    admin.dispose()
    return make_url(url).set(database="booking_rolling").render_as_string(hide_password=False)


def serve(code: Path, url: str) -> tuple[subprocess.Popen, str]:
    port = free_port()
    env = {
        **os.environ,
        "DATABASE_URL": url,
        "PYTHONPATH": str(code),
        "RATE_LIMIT_PER_MINUTE": "0",
        "PAYMENT_DELAY_MS": "0",
    }
    proc = subprocess.Popen(  # noqa: S603
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        cwd=code,
        env=env,
    )
    base = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        try:
            if httpx.get(f"{base}/health", timeout=1).status_code == 200:
                return proc, base
        except httpx.HTTPError:
            pass
        if proc.poll() is not None:
            raise RuntimeError(f"{code} exited with {proc.returncode} on start")
        time.sleep(0.3)
    proc.kill()
    raise RuntimeError(f"{code} didn't start")


def journey(base: str, buyer: int, event_id: int) -> int:
    """Browse, hold two seats, buy them, read the order. Returns the order id."""
    key = {"X-API-Key": user_key(buyer)}
    with httpx.Client(base_url=base, timeout=10) as api:
        assert api.get("/events", params={"limit": 5}).status_code == 200
        seats = api.get(
            f"/events/{event_id}/seats", params={"status": "available", "limit": 2}
        ).json()["items"]
        ids = [s["id"] for s in seats]
        r = api.put(f"/events/{event_id}/hold", headers=key, json={"seat_ids": ids})
        assert r.status_code == 200, r.text
        r = api.post("/orders", headers=key, json={"seat_ids": ids})
        assert r.status_code == 201, r.text
        order = r.json()["id"]
        r = api.get(f"/orders/{order}", headers=key)
        assert r.status_code == 200, r.text
        assert api.get("/orders", headers=key).status_code == 200
        return order


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument(
        "--previous", type=Path, required=True, help="a checkout of the previous version"
    )
    ap.add_argument(
        "--break",
        dest="contract",
        action="store_true",
        help="also rename a column the previous version uses, as a contract step shipped "
        "too early; must fail",
    )
    args = ap.parse_args(argv)

    url = fresh_database(Settings.from_env().database_url)
    engine = make_engine(url)
    init_db(engine)  # this version migrates first, as in a deploy
    reset(engine)
    seed(engine, 20, 100, 50)
    if args.contract:
        # Expand and contract in one deploy: the rename is fine for code that knows the
        # new name, but the previous version, still serving, doesn't. (A column one of
        # its own startup migrations would re-add, like discount_cents, hides this.)
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE orders RENAME COLUMN total_cents TO total"))
    engine.dispose()

    procs = []
    try:
        old, old_base = serve(args.previous.resolve(), url)
        procs.append(old)
        if args.contract:
            try:
                journey(old_base, buyer=10, event_id=3)
            except (AssertionError, httpx.HTTPError) as exc:
                print(
                    f"previous version broke, as it should after an early rename: {str(exc)[:120]}"
                )
                return 1
            print("the previous version still worked after the rename: the check can't see this")
            return 0
        new, new_base = serve(ROOT, url)
        procs.append(new)
        print("both versions are serving the same database")
        old_order = journey(old_base, buyer=10, event_id=3)
        print(f"previous version: browsed, held, bought order {old_order}")
        new_order = journey(new_base, buyer=11, event_id=4)
        print(f"this version: browsed, held, bought order {new_order}")
        # Each reads the other's order: the owner's key, the other version.
        for base, order, buyer in ((new_base, old_order, 10), (old_base, new_order, 11)):
            r = httpx.get(
                f"{base}/orders/{order}", headers={"X-API-Key": user_key(buyer)}, timeout=10
            )
            assert r.status_code == 200, r.text
        print("each version reads the order the other one sold")
    finally:
        for p in procs:
            p.terminate()
            p.wait(timeout=10)
    print("ok: the previous version works on this version's schema, side by side")
    return 0


if __name__ == "__main__":
    sys.exit(main())
