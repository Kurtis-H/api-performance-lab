"""Runtime settings, including which performance problems are switched on.

Every problem has a broken and a fixed version in the same codebase. Pick the
broken ones with PERF_BUGS, a comma-separated list (or "all"):

    PERF_BUGS=n_plus_one,race uvicorn app.main:app

With PERF_BUGS unset, the app runs with every fix in place.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field, replace

KNOWN_BUGS: dict[str, str] = {
    "n_plus_one": "GET /events runs one extra seat-count query per event on the page",
    "missing_index": "No index on seats(event_id, status), so seat lookups scan the whole table",
    "memory_leak": "Every seat map served is kept in an unbounded debug buffer",
    "no_page_limit": "List endpoints accept any limit and return everything by default",
    "race": "Orders check seats then write later, so two buyers can get the same seat",
    "cache_stampede": "When the stats cache expires, every waiting request recomputes it",
    "hold_race": "Holds are checked in the seat-locking query, which misses holds made meanwhile",
    "oversell": "Product stock is checked without a lock, so the last one sells many times",
    "promo_race": "Promo uses are checked without a lock, so a one-use code is used many times",
    "unaudited_lookup": "Support lookups skip the audit log, so no one can see who looked at what",
    "double_refund": "Cancelling doesn't lock the order, so two cancels at once refund it twice",
    "login_enumeration": "Sign-in says whether the email or the password was wrong",
    "session_survives_logout": "Signing out doesn't end the session, so a copied token still works",
    "unenforced_flag": "Flags only hide features in the website; the API still allows them",
    "receipt_in_request": "Receipts are sent inside the order request: a mail outage fails orders",
    "migrations_every_start": "Every start re-runs every migration with no lock timeout, "
    "so a deploy during a slow query queues all requests behind an ALTER TABLE",
}

DEFAULT_DATABASE_URL = "postgresql+psycopg://postgres:postgres@localhost:5432/booking"


def parse_bugs(raw: str | None) -> frozenset[str]:
    """Turn the PERF_BUGS value into a set, rejecting names we don't know."""
    if not raw or not raw.strip():
        return frozenset()
    if raw.strip().lower() == "all":
        return frozenset(KNOWN_BUGS)
    names = {part.strip().lower() for part in raw.split(",") if part.strip()}
    unknown = names - KNOWN_BUGS.keys()
    if unknown:
        raise ValueError(
            f"Unknown PERF_BUGS value(s): {', '.join(sorted(unknown))}. "
            f"Known: {', '.join(sorted(KNOWN_BUGS))}, or 'all'."
        )
    return frozenset(names)


def _int_env(name: str, default: int) -> int:
    raw = os.environ.get(name)
    return default if raw is None or raw == "" else int(raw)


def _float_env(name: str, default: float) -> float:
    raw = os.environ.get(name)
    return default if raw is None or raw == "" else float(raw)


@dataclass(frozen=True)
class Settings:
    bugs: frozenset[str] = field(default_factory=frozenset)
    database_url: str = DEFAULT_DATABASE_URL
    # Requests per minute per API key on authenticated endpoints. 0 turns it off.
    rate_limit_per_minute: int = 60
    # Failed authentications per minute per client address before every key
    # from it is refused with 429 (pentest BP-03). 0 turns it off.
    auth_failures_per_minute: int = 30
    # Seats one buyer may hold for one event, across all their orders
    # (pentest BP-02). 0 turns it off.
    max_seats_per_buyer_per_event: int = 10
    # How long a seat hold lasts before the seats are free again.
    hold_seconds: int = 600
    # How long a waitlist offer holds a released seat for the buyer next in line.
    waitlist_offer_seconds: int = 600
    # However often a buyer renews, their holds on one event end this long
    # after their first hold, and then they can't hold seats for that event
    # for the cooling-off time (pentest BP-09). 0 turns the limit off.
    hold_max_seconds: int = 1200
    hold_cooldown_seconds: int = 600
    # Refused promo codes per buyer before every code is refused with 429 for
    # a while (pentest BP-10): this many per window. 0 turns it off.
    promo_failures_per_window: int = 5
    promo_failure_window_seconds: int = 600
    # Refused cards per buyer (invalid, not a test card, or declined) before
    # every card is refused with 429 for a while: the defense against card
    # testing, where stolen numbers are tried one after another. 0 turns it off.
    card_failures_per_window: int = 5
    card_failure_window_seconds: int = 900
    # Email receipts (app/mail.py): sent through this SMTP server. Empty turns
    # email off; orders still record that their receipt is owed.
    smtp_host: str = ""
    smtp_port: int = 25
    # Where the sign-up confirmation email links to; {token} is replaced.
    signup_confirm_url: str = "http://localhost:5173/confirm-email#token={token}"
    # How long a sign-up link works.
    signup_link_hours: int = 24
    mail_interval_seconds: float = 2.0
    webhook_interval_seconds: float = 2.0
    # Lets webhooks go to http:// and private addresses. Tests and local demos only.
    webhook_allow_private: bool = False
    # Tracing (app/tracing.py): OTLP over HTTP to this collector, such as
    # http://jaeger:4318. Empty turns tracing off.
    otlp_endpoint: str = ""
    # Feature flags (app/flags.py) are re-read from the database this often.
    flags_refresh_seconds: float = 5.0
    # Sign-in (app/auth.py). Argon2id cost: OWASP's minimum is 19 MiB, 2 passes.
    password_hash_memory_kib: int = 19456
    password_hash_time_cost: int = 2
    session_hours: float = 12.0
    # Wrong passwords for one account from one address: 5, then one more every
    # 3 minutes (a bucket refilled over the window). Counted per account AND
    # address, so an attacker's guesses lock out the attacker, not the owner
    # (pentest BP-12).
    login_failures_per_window: int = 5
    login_failure_window_seconds: int = 900
    # Wrong passwords for one account from all addresses together, per hour: a
    # ceiling for guessing spread over many addresses.
    account_failures_per_hour: int = 100
    # New accounts from one address per hour.
    signups_per_hour: int = 20
    # Stand-in for the call to a payment provider while an order is placed.
    payment_delay_ms: int = 50
    # Stand-in for a heavy reporting query behind GET /events/{id}/stats.
    stats_delay_ms: int = 100
    stats_ttl_seconds: float = 5.0
    # How many recent seat maps the debug buffer keeps when the leak is fixed.
    debug_buffer_size: int = 100
    db_pool_size: int = 20
    db_max_overflow: int = 30
    # Time limits on every database call (resilience-lab RL-01): a statement,
    # or a wait for a lock, that runs past them fails with 503 instead of
    # holding a worker thread and a connection until it finishes.
    db_statement_timeout_ms: int = 10_000
    db_lock_timeout_ms: int = 3_000
    db_connect_timeout_s: int = 5
    # The support chatbot (app/chat.py): "rules" (deterministic, the default),
    # "hostile" (obeys any instruction, to test the guardrails) or
    # "ollama:<model>" for a local model at ollama_url. Messages per buyer per
    # minute; 0 turns the limit off.
    chat_model: str = "rules"
    ollama_url: str = "http://localhost:11434"
    chat_messages_per_minute: int = 20
    # Chats answered at once. The API answers on a pool of 40 threads, and a
    # local model can take many seconds a reply, so without a cap a few dozen
    # chats would hold every thread and stall the whole API. Over the cap, a
    # chat waits up to chat_wait_seconds, then gets a 503.
    chat_concurrency: int = 4
    chat_wait_seconds: float = 2.0

    def has(self, bug: str) -> bool:
        if bug not in KNOWN_BUGS:
            raise KeyError(bug)
        return bug in self.bugs

    def with_overrides(self, **changes: object) -> Settings:
        return replace(self, **changes)  # type: ignore[arg-type]

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            bugs=parse_bugs(os.environ.get("PERF_BUGS")),
            database_url=os.environ.get("DATABASE_URL", DEFAULT_DATABASE_URL),
            rate_limit_per_minute=_int_env("RATE_LIMIT_PER_MINUTE", 60),
            auth_failures_per_minute=_int_env("AUTH_FAILURES_PER_MINUTE", 30),
            max_seats_per_buyer_per_event=_int_env("MAX_SEATS_PER_BUYER", 10),
            hold_seconds=_int_env("HOLD_SECONDS", 600),
            waitlist_offer_seconds=_int_env("WAITLIST_OFFER_SECONDS", 600),
            hold_max_seconds=_int_env("HOLD_MAX_SECONDS", 1200),
            hold_cooldown_seconds=_int_env("HOLD_COOLDOWN_SECONDS", 600),
            promo_failures_per_window=_int_env("PROMO_FAILURES_PER_WINDOW", 5),
            promo_failure_window_seconds=_int_env("PROMO_FAILURE_WINDOW_SECONDS", 600),
            card_failures_per_window=_int_env("CARD_FAILURES_PER_WINDOW", 5),
            card_failure_window_seconds=_int_env("CARD_FAILURE_WINDOW_SECONDS", 900),
            smtp_host=os.environ.get("SMTP_HOST", ""),
            smtp_port=_int_env("SMTP_PORT", 25),
            signup_confirm_url=os.environ.get(
                "SIGNUP_CONFIRM_URL", "http://localhost:5173/confirm-email#token={token}"
            ),
            signup_link_hours=_int_env("SIGNUP_LINK_HOURS", 24),
            mail_interval_seconds=_float_env("MAIL_INTERVAL_SECONDS", 2.0),
            webhook_interval_seconds=_float_env("WEBHOOK_INTERVAL_SECONDS", 2.0),
            webhook_allow_private=os.environ.get("WEBHOOK_ALLOW_PRIVATE", "") == "1",
            otlp_endpoint=os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", ""),
            flags_refresh_seconds=_float_env("FLAGS_REFRESH_SECONDS", 5.0),
            password_hash_memory_kib=_int_env("PASSWORD_HASH_MEMORY_KIB", 19456),
            password_hash_time_cost=_int_env("PASSWORD_HASH_TIME_COST", 2),
            session_hours=_float_env("SESSION_HOURS", 12.0),
            login_failures_per_window=_int_env("LOGIN_FAILURES_PER_WINDOW", 5),
            login_failure_window_seconds=_int_env("LOGIN_FAILURE_WINDOW_SECONDS", 900),
            account_failures_per_hour=_int_env("ACCOUNT_FAILURES_PER_HOUR", 100),
            signups_per_hour=_int_env("SIGNUPS_PER_HOUR", 20),
            payment_delay_ms=_int_env("PAYMENT_DELAY_MS", 50),
            stats_delay_ms=_int_env("STATS_DELAY_MS", 100),
            stats_ttl_seconds=_float_env("STATS_TTL_SECONDS", 5.0),
            debug_buffer_size=_int_env("DEBUG_BUFFER_SIZE", 100),
            db_pool_size=_int_env("DB_POOL_SIZE", 20),
            db_max_overflow=_int_env("DB_MAX_OVERFLOW", 30),
            db_statement_timeout_ms=_int_env("DB_STATEMENT_TIMEOUT_MS", 10_000),
            db_lock_timeout_ms=_int_env("DB_LOCK_TIMEOUT_MS", 3_000),
            db_connect_timeout_s=_int_env("DB_CONNECT_TIMEOUT_S", 5),
            chat_model=os.environ.get("CHAT_MODEL", "rules") or "rules",
            ollama_url=os.environ.get("OLLAMA_URL", "http://localhost:11434"),
            chat_messages_per_minute=_int_env("CHAT_MESSAGES_PER_MINUTE", 20),
            chat_concurrency=_int_env("CHAT_CONCURRENCY", 4),
            chat_wait_seconds=_float_env("CHAT_WAIT_SECONDS", 2.0),
        )
