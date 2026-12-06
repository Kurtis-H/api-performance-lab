"""Order receipts, cancellation and sign-up emails, sent from an outbox.

An order never waits for email. Placing or cancelling an order only commits
the order; each order row then says which emails it still needs
(receipt_sent_at, cancellation_sent_at are null). A background sender claims
those rows, sends, and marks them sent:

* A mail server that's down doesn't fail or slow an order. The email waits in
  the outbox and goes out when the server is back.
* No email is ever sent for an order that rolled back: the sender only sees
  committed rows.
* Each email goes out once, even with several API processes: a sender holds
  the row's lock (FOR UPDATE SKIP LOCKED) while it sends, so another sender
  skips it, and the row is marked in the same transaction.

The one way to send twice is a crash after the mail server accepted the email
but before the row was marked; that's "at least once", which is the usual
trade for email. Placing an order costs no extra queries: the outbox is the
order row itself.
"""

from __future__ import annotations

import logging
import smtplib
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from email.message import EmailMessage
from zoneinfo import ZoneInfo

from prometheus_client import Counter
from sqlalchemy import Engine, text

from app.rules import CANCEL_WINDOW

log = logging.getLogger("booking.mail")

EMAILS_SENT = Counter("emails_sent_total", "Emails sent", ["kind"])
EMAIL_FAILURES = Counter("email_failures_total", "Sends that failed and will be retried")

FROM = "Booking <receipts@booking.example>"


@dataclass(frozen=True)
class Line:
    text: str
    cents: int


def cents(amount: int) -> str:
    return f"${amount / 100:,.2f}"


def when(moment: datetime, time_zone: str | None = None) -> str:
    """A time as the buyer reads it: in the venue's time zone, named.

    Times read back from Postgres carry the session's time zone, which may not
    be the venue's: convert first. The zone's abbreviation (MST or MDT) comes
    from the date, so it's right on both sides of a daylight saving change.
    Without a venue, UTC.
    """
    zone = ZoneInfo(time_zone) if time_zone else UTC
    local = moment.astimezone(zone)
    hour = local.strftime("%I").lstrip("0")
    return local.strftime(f"%a %d %b %Y, {hour}:%M %p %Z")


def receipt(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
    time_zone: str | None = None,
) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = f"Your booking {reference}"
    body = [f"Thanks for your order. Your reference is {reference}.", ""]
    body += [f"  {line.text:<40} {cents(line.cents):>10}" for line in lines]
    if discount_cents:
        body.append(
            f"  {'Discount (' + (promo_code or '') + ')':<40} {'-' + cents(discount_cents):>10}"
        )
    body += [f"  {'Total paid':<40} {cents(total_cents):>10}", ""]
    if cancel_by is not None:
        body.append(f"You can cancel for a full refund until {when(cancel_by, time_zone)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def cancellation(to: str, reference: str, refund_cents: int) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = f"Booking {reference} cancelled"
    message.set_content(
        f"Your booking {reference} is cancelled, and {cents(refund_cents)} is on its way back "
        "to your card. It can take a few days to show.\n"
    )
    return message


def confirm_signup(to: str, name: str, link: str, token: str, hours: int) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = "Confirm your email to finish signing up"
    message.set_content(
        f"Hi {name},\n\n"
        "Use this link to confirm your email and finish signing up:\n\n"
        f"  {link}\n\n"
        f"In the app, you can paste this code instead:\n\n  {token}\n\n"
        f"The link works once, for {hours} hours. If you didn't sign up, ignore this "
        "email and no account is made.\n"
    )
    return message


def already_registered(to: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = "You already have an account"
    message.set_content(
        "Someone tried to sign up with this email, but it already has an account, "
        "so nothing changed.\n\n"
        "If it was you, sign in instead, or change your password from your account. "
        "If it wasn't, you can ignore this email.\n"
    )
    return message


# Sign-ups whose email hasn't gone out (app/db.py Signup), oldest first.
_CLAIM_SIGNUPS = text(
    "SELECT id, email, name, token FROM signups WHERE sent_at IS NULL "
    "ORDER BY id LIMIT :batch FOR UPDATE SKIP LOCKED"
)


# Orders that still need an email, oldest first, skipping rows another sender
# holds. Locked until this sender commits, so the send and the mark go together.
_CLAIM = text(
    "SELECT o.id, o.reference, o.total_cents, o.discount_cents, o.promo_code, "
    "       o.cancelled_at, o.refund_cents, o.receipt_sent_at, u.email "
    "FROM orders o JOIN users u ON u.id = o.user_id "
    "WHERE o.receipt_sent_at IS NULL "
    "   OR (o.cancelled_at IS NOT NULL AND o.cancellation_sent_at IS NULL) "
    "ORDER BY o.id LIMIT :batch FOR UPDATE OF o SKIP LOCKED"
)

_LINES = text(
    "SELECT 'Seat ' || s.label AS text, i.price_cents AS cents, e.starts_at, e.time_zone "
    "FROM order_items i JOIN seats s ON s.id = i.seat_id JOIN events e ON e.id = s.event_id "
    "WHERE i.order_id = :order "
    "UNION ALL "
    "SELECT p.name || ' x ' || op.quantity, op.price_cents * op.quantity, e.starts_at, "
    "       e.time_zone "
    "FROM order_products op JOIN products p ON p.id = op.product_id "
    "LEFT JOIN events e ON e.id = p.event_id WHERE op.order_id = :order"
)


class Sender:
    """Delivers outbox emails in a background thread, every `interval` seconds."""

    def __init__(
        self,
        engine: Engine,
        host: str,
        port: int,
        interval: float = 2.0,
        batch: int = 20,
        timeout: float = 5.0,
        confirm_url: str = "http://localhost:5173/confirm-email#token={token}",
        link_hours: int = 24,
    ) -> None:
        self.engine = engine
        self.confirm_url = confirm_url
        self.link_hours = link_hours
        self.host = host
        self.port = port
        self.interval = interval
        self.batch = batch
        self.timeout = timeout
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="mail-sender", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=10)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                while self.send_pending() == self.batch and not self._stop.is_set():
                    pass  # a full batch: there may be more waiting
            except Exception:  # noqa: BLE001 - the loop must survive anything and retry
                EMAIL_FAILURES.inc()
                log.warning("Couldn't send emails; will retry", exc_info=True)
            self._stop.wait(self.interval)

    def send_pending(self) -> int:
        """Send one batch. Returns how many orders it handled.

        One transaction for the batch: if the mail server fails partway, the
        whole batch rolls back to unsent and is retried. Anything already
        accepted by the mail server may then be sent again (at least once).
        """
        with self.engine.begin() as conn:
            rows = conn.execute(_CLAIM, {"batch": self.batch}).mappings().all()
            signups = conn.execute(_CLAIM_SIGNUPS, {"batch": self.batch}).mappings().all()
            if not rows and not signups:
                return 0
            with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as smtp:
                for row in rows:
                    self._send_one(conn, smtp, row)
                for signup in signups:
                    self._send_signup(conn, smtp, signup)
        return max(len(rows), len(signups))

    def _send_signup(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is None:
            smtp.send_message(already_registered(row["email"]))
            EMAILS_SENT.labels("already_registered").inc()
        else:
            link = self.confirm_url.replace("{token}", row["token"])
            smtp.send_message(
                confirm_signup(row["email"], row["name"], link, row["token"], self.link_hours)
            )
            EMAILS_SENT.labels("confirm_signup").inc()
        # The full token leaves the database once it's in the email.
        conn.execute(
            text("UPDATE signups SET sent_at = now(), token = NULL WHERE id = :id"),
            {"id": row["id"]},
        )

    def _send_one(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                dated = [line for line in lines if line.starts_at is not None]
                cancel_by = None
                time_zone = None
                if dated:
                    # The deadline is set by the earliest event, so shown in its zone.
                    first = min(dated, key=lambda line: line.starts_at)
                    cancel_by = first.starts_at - CANCEL_WINDOW
                    time_zone = first.time_zone
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
                        time_zone,
                    )
                )
                EMAILS_SENT.labels("receipt").inc()
            # Marked even with no address on file, so the row leaves the outbox.
            conn.execute(
                text("UPDATE orders SET receipt_sent_at = now() WHERE id = :id"), {"id": row["id"]}
            )
        if row["cancelled_at"] is not None:
            if to:
                smtp.send_message(cancellation(to, row["reference"], row["refund_cents"]))
                EMAILS_SENT.labels("cancellation").inc()
            conn.execute(
                text("UPDATE orders SET cancellation_sent_at = now() WHERE id = :id"),
                {"id": row["id"]},
            )
