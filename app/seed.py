"""Load test data.

    python -m app.seed --events 200 --seats 500 --users 200 --random-keys
    python -m app.seed --events 200 --seats 500 --users 200 --demo-keys

API keys come in two kinds (booking-pentest BP-01):

* ``--random-keys``: every key is a random 32-byte token, written once to a
  keys file only the owner can read (``seed-keys.json`` by default). This is
  what a deployment uses: one key reveals nothing about another.
* ``--demo-keys``: the predictable ``key-admin``, ``key-user-1`` ... that the
  load tests, the Postman collection and the other repos' test suites sign in
  with. Test data only, and each caller asks for it explicitly.

Either way, only the keys' SHA-256 hashes are stored.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import Engine, text

from app import auth
from app.config import Settings
from app.db import init_db, make_engine
from app.keys import hash_key

ADMIN_KEY = "key-admin"
SUPPORT_KEY = "key-support"
# Every seeded buyer (user1@example.test ...) and support@example.test signs in
# with this. Lab data like the keys above: published so the demo and tests can
# sign in, never a real credential.
DEMO_PASSWORD = "booking-demo-password"
SUPPORT_EMAIL = "support@example.test"


def user_key(n: int) -> str:
    """The demo key for buyer n (``--demo-keys`` only)."""
    return f"key-user-{n}"


@dataclass
class Keys:
    """The API keys a seed issues: the admin, the support agent and each buyer."""

    admin: str
    support: str
    users: dict[int, str] = field(default_factory=dict)

    @classmethod
    def demo(cls, users: int) -> Keys:
        return cls(ADMIN_KEY, SUPPORT_KEY, {n: user_key(n) for n in range(1, users + 1)})

    @classmethod
    def random(cls, users: int) -> Keys:
        def token() -> str:
            return secrets.token_urlsafe(32)

        return cls(token(), token(), {n: token() for n in range(1, users + 1)})

    def write(self, path: Path) -> None:
        """Write the keys where only the owner can read them; they're shown nowhere else."""
        data = {
            "admin": self.admin,
            "support": self.support,
            "users": {str(n): k for n, k in self.users.items()},
        }
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, indent=2)
        os.chmod(path, 0o600)

    @classmethod
    def read(cls, path: Path) -> Keys:
        data = json.loads(Path(path).read_text())
        return cls(data["admin"], data["support"], {int(n): k for n, k in data["users"].items()})


def reset(engine: Engine) -> None:
    with engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE signups, hold_windows, support_audit, promo_codes, order_products, "
                "products, seat_holds, order_items, orders, seats, events, users "
                "RESTART IDENTITY CASCADE"
            )
        )


def demo_password_hash() -> str:
    """One Argon2id hash of DEMO_PASSWORD, at the API's configured cost.

    Shared by every seeded account so seeding stays fast; a real account's
    hash has its own salt.
    """
    s = Settings.from_env()
    return auth.Passwords.make(s.password_hash_memory_kib, s.password_hash_time_cost).hash(
        DEMO_PASSWORD
    )


def seed(
    engine: Engine, events: int, seats_per_event: int, users: int, keys: Keys | None = None
) -> Keys:
    """Insert users, events and seats in a few set-based statements.

    ``keys`` defaults to the demo keys, which the test suites rely on. Returns
    the keys issued.
    """
    keys = keys or Keys.demo(users)
    password_hash = demo_password_hash()
    with engine.begin() as conn:
        conn.execute(
            text("INSERT INTO users (name, api_key_hash, is_admin) VALUES ('Admin', :key, true)"),
            {"key": hash_key(keys.admin)},
        )
        # One statement for every buyer, keys passed as an array, in order.
        conn.execute(
            text(
                "INSERT INTO users (name, api_key_hash, is_admin, email, password_hash) "
                "SELECT 'User ' || g, h.key_hash, false, 'user' || g || '@example.test', :pw "
                "FROM unnest(CAST(:hashes AS text[])) WITH ORDINALITY AS h(key_hash, g) "
                "ORDER BY g"
            ),
            {"hashes": [hash_key(keys.users[n]) for n in range(1, users + 1)], "pw": password_hash},
        )
        # Added after the buyers, so buyer N stays user id N + 1.
        conn.execute(
            text(
                "INSERT INTO users"
                " (name, api_key_hash, is_admin, is_support, email, password_hash) "
                "VALUES ('Support', :key, false, true, :email, :pw)"
            ),
            {"key": hash_key(keys.support), "email": SUPPORT_EMAIL, "pw": password_hash},
        )
        conn.execute(
            text(
                "INSERT INTO events (name, venue, starts_at) "
                "SELECT 'Event ' || g, 'Venue ' || (g % 12 + 1), "
                "       TIMESTAMPTZ '2027-01-01 19:00+00' + (g || ' days')::interval "
                "FROM generate_series(1, :n) AS g"
            ),
            {"n": events},
        )
        # Rows of 20. Prices vary by row so revenue reports have something to
        # add up, and the front rows form an Orchestra section, the next a
        # Mezzanine and the rest a Balcony, like a real venue.
        conn.execute(
            text(
                "INSERT INTO seats "
                "(event_id, label, price_cents, status, section, seat_row, seat_number) "
                "SELECT e.id, 'R' || ((g - 1) / 20 + 1) || '-' || ((g - 1) % 20 + 1), "
                "       2500 + ((g - 1) / 20) * 500, 'available', "
                "       CASE WHEN (g - 1) / 20 < 4 THEN 'Orchestra' "
                "            WHEN (g - 1) / 20 < 8 THEN 'Mezzanine' ELSE 'Balcony' END, "
                "       'R' || ((g - 1) / 20 + 1), (g - 1) % 20 + 1 "
                "FROM events e CROSS JOIN generate_series(1, :n) AS g"
            ),
            {"n": seats_per_event},
        )
    seed_shop(engine)
    return keys


# Promo codes a demo can use. EXPIRED is there to try out the error.
PROMO_CODES = [
    {"code": "WELCOME10", "percent_off": 10, "applies_to": "all"},
    {"code": "SEATS20", "percent_off": 20, "applies_to": "seats", "max_uses": 500},
    {"code": "SHOP5", "amount_off_cents": 500, "applies_to": "products", "min_total_cents": 2000},
    {"code": "EXPIRED", "percent_off": 50, "expires_at": "2026-01-01T00:00:00+00:00"},
]


def seed_shop(engine: Engine) -> None:
    """Add-ons for every event, a little merch, and the demo promo codes."""
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO products "
                "(event_id, name, description, category, price_cents, stock, max_per_order) "
                "SELECT e.id, v.name, v.description, v.category, v.price, v.stock, v.max "
                "FROM events e CROSS JOIN (VALUES "
                "  ('Parking', 'One car, in the venue lot', 'parking', 1500, 40, 2), "
                "  ('Drink voucher', 'Any drink at the bar', 'food', 800, NULL, 10), "
                "  ('Program', 'The printed program', 'merch', 500, 100, 4)"
                ") AS v(name, description, category, price, stock, max) "
                "ORDER BY e.id"
            )
        )
        conn.execute(
            text(
                "INSERT INTO products "
                "(event_id, name, description, category, price_cents, stock, max_per_order) "
                "VALUES "
                "(NULL, 'Tour T-shirt', 'Soft cotton, one size', 'merch', 2500, 50, 4), "
                "(NULL, 'Poster', 'A2, signed by the house band', 'merch', 1200, 100, 4), "
                "(NULL, 'Tote bag', 'Canvas, with the season line-up', 'merch', 1800, NULL, 4)"
            )
        )
        for promo in PROMO_CODES:
            conn.execute(
                text(
                    "INSERT INTO promo_codes "
                    "(code, percent_off, amount_off_cents, applies_to, min_total_cents, "
                    " max_uses, uses, expires_at) "
                    "VALUES (:code, :percent_off, :amount_off_cents, :applies_to, "
                    " :min_total_cents, :max_uses, 0, CAST(:expires_at AS timestamptz))"
                ),
                {
                    "percent_off": None,
                    "amount_off_cents": None,
                    "applies_to": "all",
                    "min_total_cents": 0,
                    "max_uses": None,
                    "expires_at": None,
                    **promo,
                },
            )


def warm(engine: Engine) -> None:
    """Make a freshly loaded table behave like one that has been running a while.

    VACUUM sets the visibility map. Until it runs, an index-only scan still has
    to visit the table for every row, so the event list (which counts ~20,000
    seats per page) ran about 30x slower until autovacuum got round to the new
    table. Load tests started straight after seeding were slow or fast
    depending on that timing. See docs/findings.md.
    """
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text("VACUUM ANALYZE"))
        conn.execute(text("SELECT count(*) FROM seats"))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Reset and seed the booking database.")
    parser.add_argument("--events", type=int, default=200)
    parser.add_argument("--seats", type=int, default=500, help="seats per event")
    parser.add_argument("--users", type=int, default=200)
    kind = parser.add_mutually_exclusive_group()
    kind.add_argument(
        "--random-keys",
        dest="demo_keys",
        action="store_false",
        default=None,
        help="issue random keys and write them to --keys-file (what a deployment uses)",
    )
    kind.add_argument(
        "--demo-keys",
        dest="demo_keys",
        action="store_true",
        help="issue the predictable test keys key-admin, key-user-1 ... (test data only)",
    )
    parser.add_argument(
        "--keys-file",
        type=Path,
        default=Path("seed-keys.json"),
        help="where --random-keys writes the keys (readable by the owner only)",
    )
    args = parser.parse_args(argv)
    # Until every test setup asks for --demo-keys explicitly, leaving the choice out
    # still means demo keys; then the default becomes random.
    demo = True if args.demo_keys is None else args.demo_keys

    settings = Settings.from_env()
    engine = make_engine(settings.database_url)
    init_db(
        engine,
        with_seat_index=not settings.has("missing_index"),
        every_start=settings.has("migrations_every_start"),
    )
    reset(engine)
    keys = Keys.demo(args.users) if demo else Keys.random(args.users)
    seed(engine, args.events, args.seats, args.users, keys)
    warm(engine)
    if demo:
        issued = "demo keys (key-admin, key-user-1 ...: test data only)"
    else:
        keys.write(args.keys_file)
        issued = f"random keys, written to {args.keys_file} (owner-only)"
    print(
        f"Seeded {args.events} events x {args.seats} seats "
        f"({args.events * args.seats} seats) and {args.users} users, with {issued}."
    )


if __name__ == "__main__":
    main()
