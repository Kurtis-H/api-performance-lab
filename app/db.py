"""Database models, engine setup and a per-request query counter."""

from __future__ import annotations

import contextvars
from collections.abc import Callable
from datetime import datetime
from typing import Final

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Engine,
    ForeignKey,
    Index,
    Integer,
    String,
    create_engine,
    event,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

SEAT_LOOKUP_INDEX = "ix_seats_event_status"
# Events made before venues had a time zone are in Utah, where the seed venues are.
DEFAULT_TIME_ZONE: Final = "America/Denver"


class Base(DeclarativeBase):
    pass


class SchemaMigration(Base):
    """Which startup migrations have run, so each runs once."""

    __tablename__ = "schema_migrations"

    name: Mapped[str] = mapped_column(String(100), primary_key=True)
    applied_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    # SHA-256 of the key, hex; the key itself is never stored (app/keys.py).
    # Null for accounts made by signing up: they sign in with a password.
    api_key_hash: Mapped[str | None] = mapped_column(
        String(64), unique=True, index=True, nullable=True
    )
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    # Support staff can look up orders and buyers (and nothing else); every
    # lookup they make is written to support_audit.
    is_support: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # Where receipts go, and the sign-in name; null means no email is sent.
    # Unique ignoring case (ix_users_email_lower).
    email: Mapped[str | None] = mapped_column(String(254), nullable=True)
    # Argon2id (app/auth.py); null means this account can't sign in with a password.
    password_hash: Mapped[str | None] = mapped_column(String(200), nullable=True)


class AuthSession(Base):
    """A signed-in session. Only the token's SHA-256 is kept (app/auth.py)."""

    __tablename__ = "auth_sessions"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Set at sign-out or a password change; the session is over from then on.
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Signup(Base):
    """A sign-up waiting on its email (pentest BP-13).

    Sign-up answers the same whether or not the email has an account, and the
    difference goes to the inbox instead: a confirmation link for a new
    address, or a note that the account already exists. The account is made
    only when the link is used, so only the address's owner learns which it was.

    The rows are also the outbox for those emails (app/mail.py). The token is
    kept in full only until its email goes out, then only its SHA-256.
    """

    __tablename__ = "signups"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    email: Mapped[str] = mapped_column(String(254), index=True)
    name: Mapped[str] = mapped_column(String(100))
    # Argon2id of the chosen password; null once confirmed, and for the
    # "you already have an account" note, which has no link.
    password_hash: Mapped[str | None] = mapped_column(String(200), nullable=True)
    token_hash: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Event(Base):
    __tablename__ = "events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    venue: Mapped[str] = mapped_column(String(200))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Where the venue is, as an IANA name: starts_at is shown in the venue's
    # time, so a buyer in another zone sees the time printed on the ticket.
    time_zone: Mapped[str] = mapped_column(
        String(64), default=DEFAULT_TIME_ZONE, server_default=DEFAULT_TIME_ZONE
    )


class Seat(Base):
    __tablename__ = "seats"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    # No index=True here on purpose: the lookup index is managed in init_db so the
    # missing_index problem can drop it. Postgres does not index foreign keys itself.
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"))
    label: Mapped[str] = mapped_column(String(20))
    price_cents: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(12), default="available")
    # Where the seat is: section (a price tier), row and number. Columns are
    # seat_row / seat_number because ROW is an SQL keyword.
    section: Mapped[str] = mapped_column(String(40), default="General", server_default="General")
    row: Mapped[str] = mapped_column("seat_row", String(8), default="", server_default="")
    number: Mapped[int | None] = mapped_column("seat_number", Integer, nullable=True)


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    # What was paid: the seats and products, less any discount.
    total_cents: Mapped[int] = mapped_column(Integer)
    discount_cents: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    promo_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # What the buyer quotes to support, such as BK-7Q4M-2X9C (app/reference.py).
    reference: Mapped[str] = mapped_column(String(12), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Set when the order is cancelled; a cancelled order is refunded in full.
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    refund_cents: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # The email outbox (app/mail.py): null until the email has gone out.
    receipt_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancellation_sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Card checkout (app/payments.py). All that's kept of the card: never its
    # number, expiry or security code. Null for orders placed without a card.
    payment_brand: Mapped[str | None] = mapped_column(String(20), nullable=True)
    payment_last4: Mapped[str | None] = mapped_column(String(4), nullable=True)
    payment_charge_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    # Where merch is shipped; null when nothing is.
    ship_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    ship_line1: Mapped[str | None] = mapped_column(String(100), nullable=True)
    ship_line2: Mapped[str | None] = mapped_column(String(100), nullable=True)
    ship_city: Mapped[str | None] = mapped_column(String(60), nullable=True)
    ship_state: Mapped[str | None] = mapped_column(String(2), nullable=True)
    ship_postal_code: Mapped[str | None] = mapped_column(String(10), nullable=True)
    ship_country: Mapped[str | None] = mapped_column(String(2), nullable=True)


class OrderRequest(Base):
    """An Idempotency-Key a buyer sent with an order, so a retry can't buy twice.

    Claimed (order_id null) before anything is checked or charged, in its own
    commit, so a second request with the same key sees it at once. Set to the
    order in the order's own commit; deleted if the request fails, so a retry
    can still go through. Kept a day (docs/idempotency.md).
    """

    __tablename__ = "order_requests"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    # sha256 of the request body: the same key with a different body is a mistake.
    body_hash: Mapped[str] = mapped_column(String(64))
    order_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("orders.id", ondelete="CASCADE"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Product(Base):
    """Something sold besides seats: an add-on for one event, or merch (no event)."""

    __tablename__ = "products"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_id: Mapped[int | None] = mapped_column(
        ForeignKey("events.id", ondelete="CASCADE"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(String(200), default="")
    category: Mapped[str] = mapped_column(String(20))
    price_cents: Mapped[int] = mapped_column(Integer)
    # How many are left; None means there's no limit.
    stock: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_per_order: Mapped[int] = mapped_column(Integer, default=10)


class OrderProduct(Base):
    __tablename__ = "order_products"
    __table_args__ = (Index("ix_order_products_order", "order_id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    quantity: Mapped[int] = mapped_column(Integer)
    # The unit price paid, so later price changes don't rewrite old orders.
    price_cents: Mapped[int] = mapped_column(Integer)


class PromoCode(Base):
    """A discount: a percentage or a fixed amount off, on seats, products or both."""

    __tablename__ = "promo_codes"

    code: Mapped[str] = mapped_column(String(20), primary_key=True)
    percent_off: Mapped[int | None] = mapped_column(Integer, nullable=True)
    amount_off_cents: Mapped[int | None] = mapped_column(Integer, nullable=True)
    applies_to: Mapped[str] = mapped_column(String(10), default="all")
    min_total_cents: Mapped[int] = mapped_column(Integer, default=0)
    max_uses: Mapped[int | None] = mapped_column(Integer, nullable=True)
    uses: Mapped[int] = mapped_column(Integer, default=0)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SeatHold(Base):
    """A buyer holding a seat for a while, so no one else can buy it.

    A hold ends when it expires (no clean-up job needed: an expired row is
    simply ignored), when its buyer releases it, or when the seat is sold. Kept
    out of the seats table so counting available seats stays an index-only
    scan; holds are few, so subtracting them is cheap.
    """

    __tablename__ = "seat_holds"
    __table_args__ = (Index("ix_seat_holds_event", "event_id", "expires_at"),)

    seat_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("seats.id", ondelete="CASCADE"), primary_key=True
    )
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Webhook(Base):
    """A partner's endpoint for order events (app/webhooks.py).

    The secret is kept as is, not hashed: signing needs it. It's shown to the
    admin once, when the webhook is made, and never returned again.
    """

    __tablename__ = "webhooks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    url: Mapped[str] = mapped_column(String(500))
    secret: Mapped[str] = mapped_column(String(100))
    events: Mapped[list[str]] = mapped_column(ARRAY(String(40)))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class WebhookDelivery(Base):
    """One event for one webhook: the outbox row the dispatcher sends and retries."""

    __tablename__ = "webhook_deliveries"
    __table_args__ = (
        Index(
            "ix_webhook_deliveries_due",
            "next_attempt_at",
            postgresql_where=text("delivered_at IS NULL AND gave_up_at IS NULL"),
        ),
        Index("ix_webhook_deliveries_webhook", "webhook_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    webhook_id: Mapped[int] = mapped_column(ForeignKey("webhooks.id", ondelete="CASCADE"))
    event_type: Mapped[str] = mapped_column(String(40))
    payload: Mapped[dict[str, object]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    gave_up_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_status: Mapped[int | None] = mapped_column(Integer)
    last_error: Mapped[str | None] = mapped_column(String(200))


class WaitlistEntry(Base):
    """A buyer waiting for a seat at a sold-out event.

    waiting -> offered (a released seat is held for them) -> bought or expired.
    Or left, at any point. One active entry (waiting or offered) per buyer per
    event; finished ones stay as history, so the buyer can see how it ended.
    """

    __tablename__ = "waitlist_entries"
    __table_args__ = (
        Index("ix_waitlist_queue", "event_id", "status", "joined_at", "id"),
        Index(
            "ux_waitlist_active",
            "event_id",
            "user_id",
            unique=True,
            postgresql_where=text("status IN ('waiting', 'offered')"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String(10), default="waiting")
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    offer_seat_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("seats.id", ondelete="SET NULL"), nullable=True
    )
    offer_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class HoldWindow(Base):
    """When a buyer first held seats for an event (pentest BP-09).

    Holds can be renewed, but not past a fixed time from the first hold, and
    then not again until a cooling-off time has passed. Releasing seats
    doesn't reset it, so release-and-rehold can't get around the limit.
    """

    __tablename__ = "hold_windows"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    event_id: Mapped[int] = mapped_column(
        ForeignKey("events.id", ondelete="CASCADE"), primary_key=True
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class OrderItem(Base):
    __tablename__ = "order_items"
    __table_args__ = (Index("ix_order_items_order", "order_id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"))
    seat_id: Mapped[int] = mapped_column(ForeignKey("seats.id"))
    price_cents: Mapped[int] = mapped_column(Integer)


class SupportAudit(Base):
    """One row per privileged action: support lookups and cancels, and flag changes.

    For a lookup: who looked, at what, and whether it was found.

    Written in the same transaction as the lookup and committed before any
    data is returned, so there is no way to see a buyer's data without a row
    here. Misses are kept too: a run of misses is how guessing shows up.
    """

    __tablename__ = "support_audit"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    actor_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    action: Mapped[str] = mapped_column(String(20))
    target: Mapped[str] = mapped_column(String(40))
    found: Mapped[bool] = mapped_column(Boolean)
    # Why, for actions that change something (a cancellation's reason).
    note: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ---------------------------------------------------------------- query counting


class QueryCounter:
    """Counts SQL statements. One is attached to each HTTP request."""

    __slots__ = ("count",)

    def __init__(self) -> None:
        self.count = 0


current_counter: contextvars.ContextVar[QueryCounter | None] = contextvars.ContextVar(
    "current_counter", default=None
)


def _count_query(*_args: object, **_kwargs: object) -> None:
    counter = current_counter.get()
    if counter is not None:
        counter.count += 1


def make_engine(
    url: str,
    pool_size: int = 20,
    max_overflow: int = 30,
    *,
    statement_timeout_ms: int = 0,
    lock_timeout_ms: int = 0,
    connect_timeout_s: int = 0,
) -> Engine:
    """The engine, with optional time limits on every connection (0 = none).

    The limits are set per connection by Postgres itself (`options`), so they
    cost no extra queries.
    """
    options = []
    if statement_timeout_ms:
        options.append(f"-c statement_timeout={statement_timeout_ms}")
    if lock_timeout_ms:
        options.append(f"-c lock_timeout={lock_timeout_ms}")
    connect_args: dict[str, object] = {}
    if options:
        connect_args["options"] = " ".join(options)
    if connect_timeout_s:
        connect_args["connect_timeout"] = connect_timeout_s
    engine = create_engine(
        url,
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_pre_ping=True,
        connect_args=connect_args,
    )
    event.listen(engine, "before_cursor_execute", _count_query)
    return engine


def make_sessionmaker(engine: Engine) -> sessionmaker:
    return sessionmaker(bind=engine, expire_on_commit=False)


def _hash_stored_keys(engine: Engine) -> None:
    """Migrate a database from before keys were hashed (booking-pentest BP-06).

    Hashes each stored key in place and drops the plain-text column, so an
    existing database keeps working without a reseed and keeps no plain keys.
    """
    with engine.begin() as conn:
        columns = {
            row[0]
            for row in conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = current_schema() AND table_name = 'users'"
                )
            )
        }
        if "api_key" not in columns:
            return
        conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS api_key_hash VARCHAR(64)"))
        conn.execute(
            text(
                "UPDATE users SET api_key_hash = "
                "encode(sha256(convert_to(api_key, 'UTF8')), 'hex') WHERE api_key_hash IS NULL"
            )
        )
        conn.execute(text("ALTER TABLE users ALTER COLUMN api_key_hash SET NOT NULL"))
        conn.execute(text("ALTER TABLE users DROP COLUMN api_key"))
        conn.execute(
            text("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_api_key_hash ON users (api_key_hash)")
        )


def _add_seat_layout(engine: Engine) -> None:
    """Migrate a database from before venue layouts: add section, row and number.

    Existing seats are labelled "<row>-<number>" (R3-12, S-7), so the row and
    number are read back out of the label; their section is "General".
    """
    with engine.begin() as conn:
        conn.execute(
            text(
                "ALTER TABLE seats "
                "ADD COLUMN IF NOT EXISTS section VARCHAR(40) NOT NULL DEFAULT 'General', "
                "ADD COLUMN IF NOT EXISTS seat_row VARCHAR(8) NOT NULL DEFAULT '', "
                "ADD COLUMN IF NOT EXISTS seat_number INTEGER"
            )
        )
        conn.execute(
            text(
                "UPDATE seats SET seat_row = split_part(label, '-', 1), "
                "seat_number = NULLIF("
                "regexp_replace(split_part(label, '-', 2), '[^0-9]', '', 'g'), '')::int "
                "WHERE seat_row = '' AND position('-' in label) > 0"
            )
        )


def _add_order_discounts(engine: Engine) -> None:
    """Migrate a database from before the shop: orders gain a discount and a promo code."""
    with engine.begin() as conn:
        conn.execute(
            text(
                "ALTER TABLE orders "
                "ADD COLUMN IF NOT EXISTS discount_cents INTEGER NOT NULL DEFAULT 0, "
                "ADD COLUMN IF NOT EXISTS promo_code VARCHAR(20)"
            )
        )


def _add_support(engine: Engine) -> None:
    """Migrate a database from before the support console.

    Users gain the support flag. Orders gain a reference; existing orders get
    a random one in the same alphabet as new ones (app/reference.py). The
    subquery refers to its row so Postgres draws new random letters per order.
    """
    from app.reference import ALPHABET, PREFIX

    with engine.begin() as conn:
        conn.execute(
            text(
                "ALTER TABLE users "
                "ADD COLUMN IF NOT EXISTS is_support BOOLEAN NOT NULL DEFAULT false"
            )
        )
        conn.execute(text("ALTER TABLE orders ADD COLUMN IF NOT EXISTS reference VARCHAR(12)"))
        conn.execute(
            text(
                "UPDATE orders SET reference = :prefix || '-' || substr(t.s, 1, 4) || '-' "
                "|| substr(t.s, 5, 4) "
                "FROM (SELECT o.id AS oid, (SELECT string_agg(substr(:alphabet, "
                "1 + floor(random() * length(:alphabet))::int, 1), '') "
                "FROM generate_series(1, 8) WHERE o.id IS NOT NULL) AS s "
                "FROM orders o WHERE o.reference IS NULL) AS t "
                "WHERE orders.id = t.oid"
            ),
            {"prefix": PREFIX, "alphabet": ALPHABET},
        )
        conn.execute(text("ALTER TABLE orders ALTER COLUMN reference SET NOT NULL"))
        conn.execute(
            text("CREATE UNIQUE INDEX IF NOT EXISTS orders_reference_key ON orders (reference)")
        )


def _add_cancellations(engine: Engine) -> None:
    """Migrate a database from before cancellations: orders can be cancelled
    and refunded, and audit rows can say why."""
    with engine.begin() as conn:
        conn.execute(
            text(
                "ALTER TABLE orders "
                "ADD COLUMN IF NOT EXISTS cancelled_at TIMESTAMPTZ, "
                "ADD COLUMN IF NOT EXISTS refund_cents INTEGER NOT NULL DEFAULT 0"
            )
        )
        conn.execute(text("ALTER TABLE support_audit ADD COLUMN IF NOT EXISTS note VARCHAR(200)"))


def _add_passwords(engine: Engine) -> None:
    """Migrate a database from before email and password sign-in."""
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE users ALTER COLUMN api_key_hash DROP NOT NULL"))
        conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS password_hash VARCHAR(200)"))
        conn.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS ix_users_email_lower ON users (lower(email)) "
                "WHERE email IS NOT NULL"
            )
        )


def _add_email_outbox(engine: Engine) -> None:
    """Migrate a database from before email receipts.

    Existing orders are marked as already emailed, so turning receipts on
    doesn't send one for every order ever placed.
    """
    with engine.begin() as conn:
        added = conn.execute(
            text(
                "SELECT count(*) FROM information_schema.columns "
                "WHERE table_name = 'orders' AND column_name = 'receipt_sent_at'"
            )
        ).scalar_one()
        conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS email VARCHAR(254)"))
        conn.execute(
            text(
                "ALTER TABLE orders "
                "ADD COLUMN IF NOT EXISTS receipt_sent_at TIMESTAMPTZ, "
                "ADD COLUMN IF NOT EXISTS cancellation_sent_at TIMESTAMPTZ"
            )
        )
        if not added:
            conn.execute(
                text(
                    "UPDATE orders SET receipt_sent_at = created_at, "
                    "cancellation_sent_at = cancelled_at"
                )
            )
        conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_orders_unsent ON orders (id) "
                "WHERE receipt_sent_at IS NULL "
                "OR (cancelled_at IS NOT NULL AND cancellation_sent_at IS NULL)"
            )
        )


def _add_payments(engine: Engine) -> None:
    """Card checkout: what's kept of the card, and the shipping address."""
    columns = {
        "payment_brand": "VARCHAR(20)",
        "payment_last4": "VARCHAR(4)",
        "payment_charge_id": "VARCHAR(40)",
        "ship_name": "VARCHAR(100)",
        "ship_line1": "VARCHAR(100)",
        "ship_line2": "VARCHAR(100)",
        "ship_city": "VARCHAR(60)",
        "ship_state": "VARCHAR(2)",
        "ship_postal_code": "VARCHAR(10)",
        "ship_country": "VARCHAR(2)",
    }
    with engine.begin() as conn:
        # Built from the fixed column list above, never from a request.
        conn.execute(  # nosemgrep: sql-built-from-strings
            text(  # nosemgrep: sql-built-from-strings
                "ALTER TABLE orders "
                + ", ".join(
                    f"ADD COLUMN IF NOT EXISTS {name} {kind}" for name, kind in columns.items()
                )
            )
        )


def _add_event_time_zones(engine: Engine) -> None:
    """The venue's time zone. A constant default is a catalog-only change in
    Postgres 11+: no table rewrite, so it's quick even on a big events table."""
    with engine.begin() as conn:
        conn.execute(
            text(
                "ALTER TABLE events ADD COLUMN IF NOT EXISTS time_zone VARCHAR(64) "
                f"NOT NULL DEFAULT '{DEFAULT_TIME_ZONE}'"
            )
        )


# A migration that can't get its lock in time fails the start instead of waiting:
# while an ALTER TABLE waits for a lock, every query on that table queues behind
# it. The old version keeps serving, and the start is retried.
MIGRATION_LOCK_TIMEOUT_MS = 2000
# And no statement runs unbounded: a backfill too big for this belongs in a batched job.
MIGRATION_STATEMENT_TIMEOUT_MS = 5 * 60 * 1000

# In order. Each is safe to run again, but runs once: its name is recorded in
# schema_migrations, so a routine restart takes no locks at all. Add new ones at
# the end, under a new name.
MIGRATIONS: list[tuple[str, Callable[[Engine], None]]] = [
    ("hash stored keys", _hash_stored_keys),
    ("seat layout", _add_seat_layout),
    ("order discounts", _add_order_discounts),
    ("support", _add_support),
    ("cancellations", _add_cancellations),
    ("email outbox", _add_email_outbox),
    ("passwords", _add_passwords),
    ("payments", _add_payments),
    ("event time zones", _add_event_time_zones),
]


def pending_migrations(engine: Engine) -> list[str]:
    with engine.connect() as conn:
        done = set(conn.scalars(text("SELECT name FROM schema_migrations")))
    return [name for name, _ in MIGRATIONS if name not in done]


def _seat_index(engine: Engine, wanted: bool) -> None:
    """Add or drop the seat lookup index without blocking writes, and only if needed."""
    with engine.connect() as conn:
        valid = conn.scalar(
            text(
                "SELECT i.indisvalid FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid "
                "WHERE c.relname = :name"
            ),
            {"name": SEAT_LOOKUP_INDEX},
        )
    if valid is True and wanted or valid is None and not wanted:
        return  # already as wanted: no DDL, no locks
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        # CONCURRENTLY can't run in a transaction, and a failed one leaves an invalid
        # index behind; drop that first.
        conn.execute(text(f"DROP INDEX CONCURRENTLY IF EXISTS {SEAT_LOOKUP_INDEX}"))
        if wanted:
            conn.execute(
                text(
                    f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {SEAT_LOOKUP_INDEX} "
                    "ON seats (event_id, status, id)"
                )
            )
        conn.execute(text("ANALYZE seats"))


def init_db(engine: Engine, with_seat_index: bool = True, every_start: bool = False) -> None:
    """Create tables, run the migrations not run yet, then add or drop the seat index.

    `every_start` is problem migrations_every_start: run every migration again on
    each start, with no lock timeout, as this function used to.
    """
    Base.metadata.create_all(engine)  # only creates what's missing; reads the catalog
    if every_start:
        for _, step in MIGRATIONS:
            step(engine)
        with engine.begin() as conn:
            if with_seat_index:
                conn.execute(
                    text(
                        f"CREATE INDEX IF NOT EXISTS {SEAT_LOOKUP_INDEX} "
                        "ON seats (event_id, status, id)"
                    )
                )
            else:
                conn.execute(text(f"DROP INDEX IF EXISTS {SEAT_LOOKUP_INDEX}"))
            conn.execute(text("ANALYZE seats"))
        return
    migrator = make_engine(
        engine.url.render_as_string(hide_password=False),
        pool_size=1,
        max_overflow=0,
        lock_timeout_ms=MIGRATION_LOCK_TIMEOUT_MS,
        statement_timeout_ms=MIGRATION_STATEMENT_TIMEOUT_MS,
    )
    try:
        for name in pending_migrations(migrator):
            dict(MIGRATIONS)[name](migrator)
            with migrator.begin() as conn:
                conn.execute(
                    text("INSERT INTO schema_migrations (name) VALUES (:n) ON CONFLICT DO NOTHING"),
                    {"n": name},
                )
        _seat_index(migrator, with_seat_index)
    finally:
        migrator.dispose()
