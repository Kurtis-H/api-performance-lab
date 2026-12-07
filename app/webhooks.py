"""Signed webhooks: partners hear about orders without polling.

Delivery is an outbox, like email (app/mail.py). Placing or cancelling an
order adds a delivery row in the same transaction, so a partner is never told
about an order that rolled back, and an order never waits on a partner. A
background dispatcher sends due rows and retries failures with backoff.

Every request is signed the way Standard Webhooks (standardwebhooks.com) does
it, so partners can use an existing library:

    webhook-id:        msg_... (the same on every retry, so receivers can dedupe)
    webhook-timestamp: unix seconds when this attempt was sent
    webhook-signature: v1,<base64 HMAC-SHA256 of "{id}.{timestamp}.{body}">

verify() is the receiving side, used by the tests and given to partners.

The URL is the one thing a partner controls that the server acts on, so it's
treated as hostile (SSRF): https only, and every address the name resolves to
must be a public one. The request then goes to the address that was checked,
with the name kept for TLS (SNI) and the Host header, so a DNS answer that
changes between the check and the request (DNS rebinding) can't redirect it.
Redirects are never followed.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import logging
import secrets
import socket
import threading
import time
from collections.abc import Callable
from datetime import UTC
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx
from prometheus_client import Counter
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

log = logging.getLogger("booking.webhooks")

WEBHOOKS_SENT = Counter("webhooks_delivered_total", "Webhook deliveries a partner accepted")
WEBHOOK_FAILURES = Counter(
    "webhook_failures_total", "Webhook attempts that failed and will be retried", ["reason"]
)
WEBHOOKS_GIVEN_UP = Counter("webhooks_given_up_total", "Webhook deliveries out of retries")

EVENT_TYPES = ("order.placed", "order.cancelled")
# Seconds to wait before each retry: about 6 hours in all, then give up.
BACKOFF = (10, 60, 300, 1800, 7200, 14400)
TOLERANCE_SECONDS = 300


class InvalidSignature(Exception):
    """The request isn't from us, was changed, or is too old (a replay)."""


class UnsafeUrl(ValueError):
    """A webhook URL the server won't send to."""


# ------------------------------------------------------------------ signing


def new_secret() -> str:
    return "whsec_" + base64.b64encode(secrets.token_bytes(32)).decode()


def _key(secret: str) -> bytes:
    return base64.b64decode(secret.removeprefix("whsec_"))


def sign(secret: str, msg_id: str, timestamp: int, body: bytes) -> str:
    signed = f"{msg_id}.{timestamp}.".encode() + body
    digest = hmac.new(_key(secret), signed, hashlib.sha256).digest()
    return "v1," + base64.b64encode(digest).decode()


def verify(
    secret: str,
    headers: dict[str, str],
    body: bytes,
    now: float | None = None,
    tolerance: int = TOLERANCE_SECONDS,
) -> str:
    """Check a delivery as a partner would. Returns its id; raises InvalidSignature.

    A receiver should also remember the ids it has handled, and skip one it has
    seen: a retry carries the same id, and so would a replayed request inside
    the tolerance.
    """
    lowered = {k.lower(): v for k, v in headers.items()}
    try:
        msg_id = lowered["webhook-id"]
        timestamp = int(lowered["webhook-timestamp"])
        given = lowered["webhook-signature"].split()
    except (KeyError, ValueError) as missing:
        raise InvalidSignature("missing or malformed webhook headers") from missing
    if abs((time.time() if now is None else now) - timestamp) > tolerance:
        raise InvalidSignature("timestamp too old or too new: a replay, or a bad clock")
    expected = sign(secret, msg_id, timestamp, body)
    # Several signatures may be sent (during a secret rotation); any one will do.
    if not any(hmac.compare_digest(expected, g) for g in given):
        raise InvalidSignature("signature doesn't match")
    return msg_id


# ------------------------------------------------------------ safe URLs (SSRF)


def check_url(url: str, *, allow_private: bool = False) -> None:
    """Refuse a URL the server must never send to. Raises UnsafeUrl."""
    try:
        parts = urlsplit(url)
        parts.port  # noqa: B018 - parsing the port is what can raise
    except ValueError as malformed:  # "http://[" or a port above 65535
        raise UnsafeUrl("That isn't a valid URL") from malformed
    if parts.scheme != "https" and not (allow_private and parts.scheme == "http"):
        raise UnsafeUrl("Webhook URLs must use https")
    if not parts.hostname:
        raise UnsafeUrl("Webhook URLs need a host")
    if parts.username or parts.password:
        raise UnsafeUrl("Webhook URLs can't carry a user name or password")


def resolve_public(host: str, port: int, *, allow_private: bool = False) -> str:
    """One address for host, after checking every address it resolves to is public."""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError) as error:
        # UnicodeError: a name that can't even be encoded for DNS, such as a
        # label over 63 characters. It is refused like any other bad host.
        raise UnsafeUrl(f"Can't resolve {host[:60]}") from error
    addresses = sorted({str(info[4][0]) for info in infos})
    if not addresses:
        raise UnsafeUrl(f"Can't resolve {host}")
    if not allow_private:
        for address in addresses:
            ip = ipaddress.ip_address(address.split("%")[0])
            if not ip.is_global or ip.is_multicast:
                raise UnsafeUrl(f"{host} resolves to a private address")
    return addresses[0]


# ------------------------------------------------------------ the outbox


def enqueue(session: Session, event_type: str, data: dict[str, Any]) -> None:
    """Add a delivery for every partner who wants this event. The caller commits.

    One INSERT ... SELECT, which adds nothing when no partner is subscribed.
    The payload holds no personal data: an order's id, reference and totals.
    """
    session.execute(
        text(
            "INSERT INTO webhook_deliveries (id, webhook_id, event_type, payload) "
            "SELECT 'msg_' || md5(random()::text || clock_timestamp()::text || w.id), "
            "       w.id, CAST(:type AS varchar), CAST(:payload AS jsonb) "
            "FROM webhooks w WHERE w.active AND CAST(:type AS varchar) = ANY(w.events)"
        ),
        {"type": event_type, "payload": json.dumps({"type": event_type, "data": data})},
    )


def order_data(order: Any, seats: int, products: int) -> dict[str, Any]:
    return {
        "order_id": order.id,
        "reference": order.reference,
        "total_cents": order.total_cents,
        "seats": seats,
        "products": products,
    }


_CLAIM = text(
    "SELECT d.id, d.event_type, d.payload, d.attempts, d.created_at, w.url, w.secret "
    "FROM webhook_deliveries d JOIN webhooks w ON w.id = d.webhook_id "
    "WHERE d.delivered_at IS NULL AND d.gave_up_at IS NULL AND d.next_attempt_at <= now() "
    "  AND w.active "
    "ORDER BY d.next_attempt_at, d.created_at LIMIT :batch "
    "FOR UPDATE OF d SKIP LOCKED"
)


class Dispatcher:
    """Sends due deliveries in a background thread, every `interval` seconds.

    Each delivery is claimed with FOR UPDATE SKIP LOCKED and marked in the
    same transaction, so several API processes never send the same attempt.
    Delivery is at least once (a crash after the partner answered but before
    the row was marked sends it again, with the same webhook-id).
    """

    def __init__(
        self,
        engine: Engine,
        *,
        interval: float = 2.0,
        batch: int = 20,
        timeout: float = 5.0,
        allow_private: bool = False,
        resolver: Callable[..., str] = resolve_public,
    ) -> None:
        self.engine = engine
        self.interval = interval
        self.batch = batch
        self.timeout = timeout
        self.allow_private = allow_private
        self.resolver = resolver
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="webhooks", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=10)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                while self.deliver_pending() == self.batch and not self._stop.is_set():
                    pass
            except Exception:  # noqa: BLE001 - the loop must survive anything and retry
                log.warning("Webhook dispatch failed; will retry", exc_info=True)
            self._stop.wait(self.interval)

    def deliver_pending(self) -> int:
        """Send one batch of due deliveries. Returns how many it tried."""
        with self.engine.begin() as conn:
            rows = conn.execute(_CLAIM, {"batch": self.batch}).mappings().all()
            for row in rows:
                try:
                    status, error = self._send(row)
                except Exception as failure:  # noqa: BLE001 - one bad row must not undo the batch
                    # Without this, the exception would roll back every delivery
                    # in the batch, re-sending the good ones on each pass.
                    WEBHOOK_FAILURES.labels("error").inc()
                    status, error = None, f"{type(failure).__name__}: {failure}"
                if status is not None and 200 <= status < 300:
                    conn.execute(
                        text(
                            "UPDATE webhook_deliveries SET delivered_at = now(), "
                            "attempts = attempts + 1, last_status = :status, last_error = NULL "
                            "WHERE id = :id"
                        ),
                        {"status": status, "id": row["id"]},
                    )
                    WEBHOOKS_SENT.inc()
                    continue
                attempts = row["attempts"] + 1
                gave_up = attempts > len(BACKOFF)
                conn.execute(
                    text(
                        "UPDATE webhook_deliveries SET attempts = :attempts, "
                        "last_status = :status, last_error = :error, "
                        "next_attempt_at = now() + make_interval(secs => :wait), "
                        "gave_up_at = CASE WHEN :gave_up THEN now() END WHERE id = :id"
                    ),
                    {
                        "attempts": attempts,
                        "status": status,
                        "error": error[:200],
                        "wait": 0 if gave_up else BACKOFF[attempts - 1],
                        "gave_up": gave_up,
                        "id": row["id"],
                    },
                )
                if gave_up:
                    WEBHOOKS_GIVEN_UP.inc()
        return len(rows)

    def _send(self, row: Any) -> tuple[int | None, str]:
        payload = dict(row["payload"])
        payload["id"] = row["id"]
        payload["created_at"] = row["created_at"].astimezone(UTC).isoformat()
        body = json.dumps(payload, separators=(",", ":")).encode()
        timestamp = int(time.time())
        parts = urlsplit(row["url"])
        try:
            check_url(row["url"], allow_private=self.allow_private)
            port = parts.port or (443 if parts.scheme == "https" else 80)
            assert parts.hostname is not None
            address = self.resolver(parts.hostname, port, allow_private=self.allow_private)
        except UnsafeUrl as refused:
            WEBHOOK_FAILURES.labels("unsafe_url").inc()
            return None, str(refused)
        host = f"[{address}]" if ":" in address else address
        pinned = urlunsplit(parts._replace(netloc=f"{host}:{port}"))
        headers = {
            "content-type": "application/json",
            "host": parts.netloc.rsplit("@", 1)[-1],
            "user-agent": "booking-webhooks/1",
            "webhook-id": row["id"],
            "webhook-timestamp": str(timestamp),
            "webhook-signature": sign(row["secret"], row["id"], timestamp, body),
        }
        try:
            with httpx.Client(timeout=self.timeout, follow_redirects=False) as client:
                request = client.build_request(
                    "POST",
                    pinned,
                    content=body,
                    headers=headers,
                    extensions={"sni_hostname": parts.hostname},
                )
                response = client.send(request)
        except httpx.TimeoutException:
            WEBHOOK_FAILURES.labels("timeout").inc()
            return None, "timed out"
        except httpx.HTTPError as error:
            WEBHOOK_FAILURES.labels("unreachable").inc()
            return None, type(error).__name__
        if not 200 <= response.status_code < 300:
            WEBHOOK_FAILURES.labels("status").inc()
        return response.status_code, f"HTTP {response.status_code}"
