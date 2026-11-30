"""Feature flags, with a per-buyer percentage rollout.

The flags are defined here, in code: an admin can turn one on or off and set
its rollout, but can't invent new ones. Each flag is on for a buyer when it's
enabled and the buyer's bucket (0-99) is under its rollout percent. The
bucket is a hash of the flag's name and the buyer's id, so:

* a buyer's answer never flips between requests, or between API processes;
* raising the percent only adds buyers: no one who had it loses it;
* each flag picks its own buyers, so the first 10% of one isn't always the
  first 10% of another.

A visitor who isn't signed in has no bucket, so sees a flag only at 100%.

Flags are read on every request, so they're kept in memory and refreshed
from the database in the background: checking one costs no queries. An
admin change applies at once in the process that made it, and within
FLAGS_REFRESH_SECONDS in the others.

The API enforces its flags as well as reporting them. Hiding the shop in the
website is not enough on its own: a buyer can still call the API.
"""

from __future__ import annotations

import hashlib
import logging
import threading
from dataclasses import dataclass

from sqlalchemy import Connection, Engine, text

log = logging.getLogger("booking.flags")

# name: what it controls. New flags start enabled for everyone, so adding one
# changes nothing until an admin dials it down, except those in STARTS_OFF.
FLAGS: dict[str, str] = {
    "shop": "Buying products (merch and event add-ons)",
    "promo_codes": "Using promo codes",
    "card_checkout": "Paying by card at checkout, with a shipping address for merch",
}

# Flags that start off. card_checkout makes a card part of every order, so
# switching it on everywhere at once would break every client that doesn't
# send one yet: it's rolled out by an admin once the clients are ready.
STARTS_OFF = frozenset({"card_checkout"})


@dataclass(frozen=True)
class Flag:
    name: str
    enabled: bool
    rollout_percent: int


def bucket(flag: str, user_id: int) -> int:
    digest = hashlib.sha256(f"{flag}:{user_id}".encode()).digest()
    return int.from_bytes(digest[:4], "big") % 100


def is_on(flag: Flag, user_id: int | None) -> bool:
    if not flag.enabled:
        return False
    if flag.rollout_percent >= 100:
        return True
    if user_id is None:
        return False
    return bucket(flag.name, user_id) < flag.rollout_percent


def create_table(engine: Engine) -> None:
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS feature_flags ("
                "name VARCHAR(40) PRIMARY KEY, "
                "enabled BOOLEAN NOT NULL DEFAULT true, "
                "rollout_percent INTEGER NOT NULL DEFAULT 100 "
                "CHECK (rollout_percent BETWEEN 0 AND 100), "
                "updated_at TIMESTAMPTZ NOT NULL DEFAULT now())"
            )
        )
        for name in FLAGS:
            conn.execute(
                text(
                    "INSERT INTO feature_flags (name, enabled) VALUES (:n, :on) "
                    "ON CONFLICT DO NOTHING"
                ),
                {"n": name, "on": name not in STARTS_OFF},
            )


def reset_to_defaults(conn: Connection) -> None:
    """Put every flag back the way it starts: for tests that change them."""
    for name in FLAGS:
        conn.execute(
            text("UPDATE feature_flags SET enabled = :on, rollout_percent = 100 WHERE name = :n"),
            {"n": name, "on": name not in STARTS_OFF},
        )


def _describe(enabled: bool, rollout_percent: int) -> str:
    return f"on for {rollout_percent}%" if enabled else "off"


class Flags:
    """The flags in memory, refreshed from the database every `interval` seconds."""

    def __init__(self, engine: Engine, interval: float) -> None:
        self.engine = engine
        self.interval = interval
        self._flags: dict[str, Flag] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def load(self) -> None:
        with self.engine.connect() as conn:
            rows = conn.execute(
                text("SELECT name, enabled, rollout_percent FROM feature_flags")
            ).all()
        loaded = {
            r.name: Flag(r.name, r.enabled, r.rollout_percent) for r in rows if r.name in FLAGS
        }
        self._flags = loaded  # one assignment: readers see the old set or the new

    def start(self) -> None:
        self.load()
        if self.interval > 0:
            self._thread = threading.Thread(target=self._run, name="flags", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=10)

    def _run(self) -> None:
        while not self._stop.wait(self.interval):
            try:
                self.load()
            except Exception:  # noqa: BLE001 - keep serving the last flags we had
                log.warning("Couldn't refresh feature flags; keeping the last ones", exc_info=True)

    def get(self, name: str) -> Flag:
        # A flag missing from the table (not loaded yet) counts as fully on,
        # same as a new flag's default.
        return self._flags.get(name, Flag(name, True, 100))

    def all(self) -> list[Flag]:
        return [self.get(name) for name in FLAGS]

    def is_on(self, name: str, user_id: int | None) -> bool:
        return is_on(self.get(name), user_id)

    def set(self, name: str, enabled: bool, rollout_percent: int, actor_id: int) -> Flag:
        """Change a flag, and record who changed it from what (pentest BP-11).

        The change and its audit row commit together: there's no way to
        change a flag without a record. They go in the same log as support
        lookups and cancels, so one place shows every privileged action.
        """
        with self.engine.begin() as conn:
            before = conn.execute(
                text(
                    "SELECT enabled, rollout_percent FROM feature_flags WHERE name = :n FOR UPDATE"
                ),
                {"n": name},
            ).one()
            conn.execute(
                text(
                    "UPDATE feature_flags SET enabled = :e, rollout_percent = :p, "
                    "updated_at = now() WHERE name = :n"
                ),
                {"n": name, "e": enabled, "p": rollout_percent},
            )
            conn.execute(
                text(
                    "INSERT INTO support_audit (actor_id, action, target, found, note, created_at) "
                    "VALUES (:a, 'flag_change', :n, true, :note, now())"
                ),
                {
                    "a": actor_id,
                    "n": name,
                    "note": f"{_describe(before.enabled, before.rollout_percent)} to "
                    f"{_describe(enabled, rollout_percent)}",
                },
            )
        flag = Flag(name, enabled, rollout_percent)
        self._flags = {**self._flags, name: flag}
        return flag
