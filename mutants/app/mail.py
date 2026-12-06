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

from prometheus_client import Counter
from sqlalchemy import Engine, text

from app.rules import CANCEL_WINDOW

log = logging.getLogger("booking.mail")

EMAILS_SENT = Counter("emails_sent_total", "Emails sent", ["kind"])
EMAIL_FAILURES = Counter("email_failures_total", "Sends that failed and will be retried")

FROM = "Booking <receipts@booking.example>"
from mutmut.mutation.trampoline import wrap_in_trampoline as _mutmut_mutated, MutantDict


from mutmut.mutation.trampoline import get_class_attribute as _mutmut_get_class_attribute


@dataclass(frozen=True)
class Line:
    text: str
    cents: int
mutants_x_cents__mutmut: MutantDict = {}  # type: ignore # mutmut generated


@_mutmut_mutated(mutants_x_cents__mutmut)
def cents(amount: int) -> str:
    return f"${amount / 100:,.2f}"


def x_cents__mutmut_orig(amount: int) -> str:
    return f"${amount / 100:,.2f}"


def x_cents__mutmut_1(amount: int) -> str:
    return f"${amount * 100:,.2f}"


def x_cents__mutmut_2(amount: int) -> str:
    return f"${amount / 101:,.2f}"

mutants_x_cents__mutmut['_mutmut_orig'] = x_cents__mutmut_orig # type: ignore # mutmut generated
mutants_x_cents__mutmut['x_cents__mutmut_1'] = x_cents__mutmut_1 # type: ignore # mutmut generated
mutants_x_cents__mutmut['x_cents__mutmut_2'] = x_cents__mutmut_2 # type: ignore # mutmut generated
mutants_x_when__mutmut: MutantDict = {}  # type: ignore # mutmut generated


@_mutmut_mutated(mutants_x_when__mutmut)
def when(moment: datetime) -> str:
    # Times read back from Postgres carry the session's time zone, which may
    # not be UTC: convert before printing "UTC" next to the hour.
    return moment.astimezone(UTC).strftime("%a %d %b %Y, %H:%M UTC")


def x_when__mutmut_orig(moment: datetime) -> str:
    # Times read back from Postgres carry the session's time zone, which may
    # not be UTC: convert before printing "UTC" next to the hour.
    return moment.astimezone(UTC).strftime("%a %d %b %Y, %H:%M UTC")


def x_when__mutmut_1(moment: datetime) -> str:
    # Times read back from Postgres carry the session's time zone, which may
    # not be UTC: convert before printing "UTC" next to the hour.
    return moment.astimezone(UTC).strftime(None)


def x_when__mutmut_2(moment: datetime) -> str:
    # Times read back from Postgres carry the session's time zone, which may
    # not be UTC: convert before printing "UTC" next to the hour.
    return moment.astimezone(None).strftime("%a %d %b %Y, %H:%M UTC")


def x_when__mutmut_3(moment: datetime) -> str:
    # Times read back from Postgres carry the session's time zone, which may
    # not be UTC: convert before printing "UTC" next to the hour.
    return moment.astimezone(UTC).strftime("XX%a %d %b %Y, %H:%M UTCXX")


def x_when__mutmut_4(moment: datetime) -> str:
    # Times read back from Postgres carry the session's time zone, which may
    # not be UTC: convert before printing "UTC" next to the hour.
    return moment.astimezone(UTC).strftime("%a %d %b %y, %h:%m utc")


def x_when__mutmut_5(moment: datetime) -> str:
    # Times read back from Postgres carry the session's time zone, which may
    # not be UTC: convert before printing "UTC" next to the hour.
    return moment.astimezone(UTC).strftime("%A %D %B %Y, %H:%M UTC")

mutants_x_when__mutmut['_mutmut_orig'] = x_when__mutmut_orig # type: ignore # mutmut generated
mutants_x_when__mutmut['x_when__mutmut_1'] = x_when__mutmut_1 # type: ignore # mutmut generated
mutants_x_when__mutmut['x_when__mutmut_2'] = x_when__mutmut_2 # type: ignore # mutmut generated
mutants_x_when__mutmut['x_when__mutmut_3'] = x_when__mutmut_3 # type: ignore # mutmut generated
mutants_x_when__mutmut['x_when__mutmut_4'] = x_when__mutmut_4 # type: ignore # mutmut generated
mutants_x_when__mutmut['x_when__mutmut_5'] = x_when__mutmut_5 # type: ignore # mutmut generated
mutants_x_receipt__mutmut: MutantDict = {}  # type: ignore # mutmut generated


@_mutmut_mutated(mutants_x_receipt__mutmut)
def receipt(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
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
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_orig(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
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
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_1(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
) -> EmailMessage:
    message = None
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
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_2(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
) -> EmailMessage:
    message = EmailMessage()
    message["From"] = None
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
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_3(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
) -> EmailMessage:
    message = EmailMessage()
    message["XXFromXX"] = FROM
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
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_4(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
) -> EmailMessage:
    message = EmailMessage()
    message["from"] = FROM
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
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_5(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
) -> EmailMessage:
    message = EmailMessage()
    message["FROM"] = FROM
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
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_6(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = None
    message["Subject"] = f"Your booking {reference}"
    body = [f"Thanks for your order. Your reference is {reference}.", ""]
    body += [f"  {line.text:<40} {cents(line.cents):>10}" for line in lines]
    if discount_cents:
        body.append(
            f"  {'Discount (' + (promo_code or '') + ')':<40} {'-' + cents(discount_cents):>10}"
        )
    body += [f"  {'Total paid':<40} {cents(total_cents):>10}", ""]
    if cancel_by is not None:
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_7(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["XXToXX"] = to
    message["Subject"] = f"Your booking {reference}"
    body = [f"Thanks for your order. Your reference is {reference}.", ""]
    body += [f"  {line.text:<40} {cents(line.cents):>10}" for line in lines]
    if discount_cents:
        body.append(
            f"  {'Discount (' + (promo_code or '') + ')':<40} {'-' + cents(discount_cents):>10}"
        )
    body += [f"  {'Total paid':<40} {cents(total_cents):>10}", ""]
    if cancel_by is not None:
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_8(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["to"] = to
    message["Subject"] = f"Your booking {reference}"
    body = [f"Thanks for your order. Your reference is {reference}.", ""]
    body += [f"  {line.text:<40} {cents(line.cents):>10}" for line in lines]
    if discount_cents:
        body.append(
            f"  {'Discount (' + (promo_code or '') + ')':<40} {'-' + cents(discount_cents):>10}"
        )
    body += [f"  {'Total paid':<40} {cents(total_cents):>10}", ""]
    if cancel_by is not None:
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_9(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["TO"] = to
    message["Subject"] = f"Your booking {reference}"
    body = [f"Thanks for your order. Your reference is {reference}.", ""]
    body += [f"  {line.text:<40} {cents(line.cents):>10}" for line in lines]
    if discount_cents:
        body.append(
            f"  {'Discount (' + (promo_code or '') + ')':<40} {'-' + cents(discount_cents):>10}"
        )
    body += [f"  {'Total paid':<40} {cents(total_cents):>10}", ""]
    if cancel_by is not None:
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_10(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = None
    body = [f"Thanks for your order. Your reference is {reference}.", ""]
    body += [f"  {line.text:<40} {cents(line.cents):>10}" for line in lines]
    if discount_cents:
        body.append(
            f"  {'Discount (' + (promo_code or '') + ')':<40} {'-' + cents(discount_cents):>10}"
        )
    body += [f"  {'Total paid':<40} {cents(total_cents):>10}", ""]
    if cancel_by is not None:
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_11(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["XXSubjectXX"] = f"Your booking {reference}"
    body = [f"Thanks for your order. Your reference is {reference}.", ""]
    body += [f"  {line.text:<40} {cents(line.cents):>10}" for line in lines]
    if discount_cents:
        body.append(
            f"  {'Discount (' + (promo_code or '') + ')':<40} {'-' + cents(discount_cents):>10}"
        )
    body += [f"  {'Total paid':<40} {cents(total_cents):>10}", ""]
    if cancel_by is not None:
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_12(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["subject"] = f"Your booking {reference}"
    body = [f"Thanks for your order. Your reference is {reference}.", ""]
    body += [f"  {line.text:<40} {cents(line.cents):>10}" for line in lines]
    if discount_cents:
        body.append(
            f"  {'Discount (' + (promo_code or '') + ')':<40} {'-' + cents(discount_cents):>10}"
        )
    body += [f"  {'Total paid':<40} {cents(total_cents):>10}", ""]
    if cancel_by is not None:
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_13(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["SUBJECT"] = f"Your booking {reference}"
    body = [f"Thanks for your order. Your reference is {reference}.", ""]
    body += [f"  {line.text:<40} {cents(line.cents):>10}" for line in lines]
    if discount_cents:
        body.append(
            f"  {'Discount (' + (promo_code or '') + ')':<40} {'-' + cents(discount_cents):>10}"
        )
    body += [f"  {'Total paid':<40} {cents(total_cents):>10}", ""]
    if cancel_by is not None:
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_14(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = f"Your booking {reference}"
    body = None
    body += [f"  {line.text:<40} {cents(line.cents):>10}" for line in lines]
    if discount_cents:
        body.append(
            f"  {'Discount (' + (promo_code or '') + ')':<40} {'-' + cents(discount_cents):>10}"
        )
    body += [f"  {'Total paid':<40} {cents(total_cents):>10}", ""]
    if cancel_by is not None:
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_15(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = f"Your booking {reference}"
    body = [f"Thanks for your order. Your reference is {reference}.", "XXXX"]
    body += [f"  {line.text:<40} {cents(line.cents):>10}" for line in lines]
    if discount_cents:
        body.append(
            f"  {'Discount (' + (promo_code or '') + ')':<40} {'-' + cents(discount_cents):>10}"
        )
    body += [f"  {'Total paid':<40} {cents(total_cents):>10}", ""]
    if cancel_by is not None:
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_16(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = f"Your booking {reference}"
    body = [f"Thanks for your order. Your reference is {reference}.", ""]
    body = [f"  {line.text:<40} {cents(line.cents):>10}" for line in lines]
    if discount_cents:
        body.append(
            f"  {'Discount (' + (promo_code or '') + ')':<40} {'-' + cents(discount_cents):>10}"
        )
    body += [f"  {'Total paid':<40} {cents(total_cents):>10}", ""]
    if cancel_by is not None:
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_17(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = f"Your booking {reference}"
    body = [f"Thanks for your order. Your reference is {reference}.", ""]
    body -= [f"  {line.text:<40} {cents(line.cents):>10}" for line in lines]
    if discount_cents:
        body.append(
            f"  {'Discount (' + (promo_code or '') + ')':<40} {'-' + cents(discount_cents):>10}"
        )
    body += [f"  {'Total paid':<40} {cents(total_cents):>10}", ""]
    if cancel_by is not None:
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_18(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = f"Your booking {reference}"
    body = [f"Thanks for your order. Your reference is {reference}.", ""]
    body += [f"  {line.text:<40} {cents(None):>10}" for line in lines]
    if discount_cents:
        body.append(
            f"  {'Discount (' + (promo_code or '') + ')':<40} {'-' + cents(discount_cents):>10}"
        )
    body += [f"  {'Total paid':<40} {cents(total_cents):>10}", ""]
    if cancel_by is not None:
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_19(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = f"Your booking {reference}"
    body = [f"Thanks for your order. Your reference is {reference}.", ""]
    body += [f"  {line.text:<40} {cents(line.cents):>10}" for line in lines]
    if discount_cents:
        body.append(
            None
        )
    body += [f"  {'Total paid':<40} {cents(total_cents):>10}", ""]
    if cancel_by is not None:
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_20(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = f"Your booking {reference}"
    body = [f"Thanks for your order. Your reference is {reference}.", ""]
    body += [f"  {line.text:<40} {cents(line.cents):>10}" for line in lines]
    if discount_cents:
        body.append(
            f"  {'Discount (' + (promo_code or '') - ')':<40} {'-' + cents(discount_cents):>10}"
        )
    body += [f"  {'Total paid':<40} {cents(total_cents):>10}", ""]
    if cancel_by is not None:
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_21(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = f"Your booking {reference}"
    body = [f"Thanks for your order. Your reference is {reference}.", ""]
    body += [f"  {line.text:<40} {cents(line.cents):>10}" for line in lines]
    if discount_cents:
        body.append(
            f"  {'Discount (' - (promo_code or '') + ')':<40} {'-' + cents(discount_cents):>10}"
        )
    body += [f"  {'Total paid':<40} {cents(total_cents):>10}", ""]
    if cancel_by is not None:
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_22(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = f"Your booking {reference}"
    body = [f"Thanks for your order. Your reference is {reference}.", ""]
    body += [f"  {line.text:<40} {cents(line.cents):>10}" for line in lines]
    if discount_cents:
        body.append(
            f"  {'XXDiscount (XX' + (promo_code or '') + ')':<40} {'-' + cents(discount_cents):>10}"
        )
    body += [f"  {'Total paid':<40} {cents(total_cents):>10}", ""]
    if cancel_by is not None:
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_23(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = f"Your booking {reference}"
    body = [f"Thanks for your order. Your reference is {reference}.", ""]
    body += [f"  {line.text:<40} {cents(line.cents):>10}" for line in lines]
    if discount_cents:
        body.append(
            f"  {'discount (' + (promo_code or '') + ')':<40} {'-' + cents(discount_cents):>10}"
        )
    body += [f"  {'Total paid':<40} {cents(total_cents):>10}", ""]
    if cancel_by is not None:
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_24(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = f"Your booking {reference}"
    body = [f"Thanks for your order. Your reference is {reference}.", ""]
    body += [f"  {line.text:<40} {cents(line.cents):>10}" for line in lines]
    if discount_cents:
        body.append(
            f"  {'DISCOUNT (' + (promo_code or '') + ')':<40} {'-' + cents(discount_cents):>10}"
        )
    body += [f"  {'Total paid':<40} {cents(total_cents):>10}", ""]
    if cancel_by is not None:
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_25(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = f"Your booking {reference}"
    body = [f"Thanks for your order. Your reference is {reference}.", ""]
    body += [f"  {line.text:<40} {cents(line.cents):>10}" for line in lines]
    if discount_cents:
        body.append(
            f"  {'Discount (' + (promo_code and '') + ')':<40} {'-' + cents(discount_cents):>10}"
        )
    body += [f"  {'Total paid':<40} {cents(total_cents):>10}", ""]
    if cancel_by is not None:
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_26(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = f"Your booking {reference}"
    body = [f"Thanks for your order. Your reference is {reference}.", ""]
    body += [f"  {line.text:<40} {cents(line.cents):>10}" for line in lines]
    if discount_cents:
        body.append(
            f"  {'Discount (' + (promo_code or 'XXXX') + ')':<40} {'-' + cents(discount_cents):>10}"
        )
    body += [f"  {'Total paid':<40} {cents(total_cents):>10}", ""]
    if cancel_by is not None:
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_27(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = f"Your booking {reference}"
    body = [f"Thanks for your order. Your reference is {reference}.", ""]
    body += [f"  {line.text:<40} {cents(line.cents):>10}" for line in lines]
    if discount_cents:
        body.append(
            f"  {'Discount (' + (promo_code or '') + 'XX)XX':<40} {'-' + cents(discount_cents):>10}"
        )
    body += [f"  {'Total paid':<40} {cents(total_cents):>10}", ""]
    if cancel_by is not None:
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_28(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = f"Your booking {reference}"
    body = [f"Thanks for your order. Your reference is {reference}.", ""]
    body += [f"  {line.text:<40} {cents(line.cents):>10}" for line in lines]
    if discount_cents:
        body.append(
            f"  {'Discount (' + (promo_code or '') + ')':<40} {'-' - cents(discount_cents):>10}"
        )
    body += [f"  {'Total paid':<40} {cents(total_cents):>10}", ""]
    if cancel_by is not None:
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_29(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = f"Your booking {reference}"
    body = [f"Thanks for your order. Your reference is {reference}.", ""]
    body += [f"  {line.text:<40} {cents(line.cents):>10}" for line in lines]
    if discount_cents:
        body.append(
            f"  {'Discount (' + (promo_code or '') + ')':<40} {'XX-XX' + cents(discount_cents):>10}"
        )
    body += [f"  {'Total paid':<40} {cents(total_cents):>10}", ""]
    if cancel_by is not None:
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_30(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = f"Your booking {reference}"
    body = [f"Thanks for your order. Your reference is {reference}.", ""]
    body += [f"  {line.text:<40} {cents(line.cents):>10}" for line in lines]
    if discount_cents:
        body.append(
            f"  {'Discount (' + (promo_code or '') + ')':<40} {'-' + cents(None):>10}"
        )
    body += [f"  {'Total paid':<40} {cents(total_cents):>10}", ""]
    if cancel_by is not None:
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_31(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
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
    body = [f"  {'Total paid':<40} {cents(total_cents):>10}", ""]
    if cancel_by is not None:
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_32(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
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
    body -= [f"  {'Total paid':<40} {cents(total_cents):>10}", ""]
    if cancel_by is not None:
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_33(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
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
    body += [f"  {'XXTotal paidXX':<40} {cents(total_cents):>10}", ""]
    if cancel_by is not None:
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_34(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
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
    body += [f"  {'total paid':<40} {cents(total_cents):>10}", ""]
    if cancel_by is not None:
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_35(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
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
    body += [f"  {'TOTAL PAID':<40} {cents(total_cents):>10}", ""]
    if cancel_by is not None:
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_36(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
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
    body += [f"  {'Total paid':<40} {cents(None):>10}", ""]
    if cancel_by is not None:
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_37(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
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
    body += [f"  {'Total paid':<40} {cents(total_cents):>10}", "XXXX"]
    if cancel_by is not None:
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_38(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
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
    if cancel_by is None:
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_39(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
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
        body.append(None)
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_40(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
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
        body.append(f"You can cancel for a full refund until {when(None)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_41(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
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
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append(None)
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_42(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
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
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("XXQuote your reference if you contact us.XX")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_43(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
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
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("quote your reference if you contact us.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_44(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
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
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("QUOTE YOUR REFERENCE IF YOU CONTACT US.")
    message.set_content("\n".join(body) + "\n")
    return message


def x_receipt__mutmut_45(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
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
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content(None)
    return message


def x_receipt__mutmut_46(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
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
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) - "\n")
    return message


def x_receipt__mutmut_47(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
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
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(None) + "\n")
    return message


def x_receipt__mutmut_48(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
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
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("XX\nXX".join(body) + "\n")
    return message


def x_receipt__mutmut_49(
    to: str,
    reference: str,
    lines: list[Line],
    discount_cents: int,
    promo_code: str | None,
    total_cents: int,
    cancel_by: datetime | None,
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
        body.append(f"You can cancel for a full refund until {when(cancel_by)}.")
    body.append("Quote your reference if you contact us.")
    message.set_content("\n".join(body) + "XX\nXX")
    return message

mutants_x_receipt__mutmut['_mutmut_orig'] = x_receipt__mutmut_orig # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_1'] = x_receipt__mutmut_1 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_2'] = x_receipt__mutmut_2 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_3'] = x_receipt__mutmut_3 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_4'] = x_receipt__mutmut_4 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_5'] = x_receipt__mutmut_5 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_6'] = x_receipt__mutmut_6 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_7'] = x_receipt__mutmut_7 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_8'] = x_receipt__mutmut_8 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_9'] = x_receipt__mutmut_9 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_10'] = x_receipt__mutmut_10 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_11'] = x_receipt__mutmut_11 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_12'] = x_receipt__mutmut_12 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_13'] = x_receipt__mutmut_13 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_14'] = x_receipt__mutmut_14 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_15'] = x_receipt__mutmut_15 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_16'] = x_receipt__mutmut_16 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_17'] = x_receipt__mutmut_17 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_18'] = x_receipt__mutmut_18 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_19'] = x_receipt__mutmut_19 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_20'] = x_receipt__mutmut_20 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_21'] = x_receipt__mutmut_21 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_22'] = x_receipt__mutmut_22 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_23'] = x_receipt__mutmut_23 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_24'] = x_receipt__mutmut_24 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_25'] = x_receipt__mutmut_25 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_26'] = x_receipt__mutmut_26 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_27'] = x_receipt__mutmut_27 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_28'] = x_receipt__mutmut_28 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_29'] = x_receipt__mutmut_29 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_30'] = x_receipt__mutmut_30 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_31'] = x_receipt__mutmut_31 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_32'] = x_receipt__mutmut_32 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_33'] = x_receipt__mutmut_33 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_34'] = x_receipt__mutmut_34 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_35'] = x_receipt__mutmut_35 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_36'] = x_receipt__mutmut_36 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_37'] = x_receipt__mutmut_37 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_38'] = x_receipt__mutmut_38 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_39'] = x_receipt__mutmut_39 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_40'] = x_receipt__mutmut_40 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_41'] = x_receipt__mutmut_41 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_42'] = x_receipt__mutmut_42 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_43'] = x_receipt__mutmut_43 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_44'] = x_receipt__mutmut_44 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_45'] = x_receipt__mutmut_45 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_46'] = x_receipt__mutmut_46 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_47'] = x_receipt__mutmut_47 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_48'] = x_receipt__mutmut_48 # type: ignore # mutmut generated
mutants_x_receipt__mutmut['x_receipt__mutmut_49'] = x_receipt__mutmut_49 # type: ignore # mutmut generated
mutants_x_cancellation__mutmut: MutantDict = {}  # type: ignore # mutmut generated


@_mutmut_mutated(mutants_x_cancellation__mutmut)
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


def x_cancellation__mutmut_orig(to: str, reference: str, refund_cents: int) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = f"Booking {reference} cancelled"
    message.set_content(
        f"Your booking {reference} is cancelled, and {cents(refund_cents)} is on its way back "
        "to your card. It can take a few days to show.\n"
    )
    return message


def x_cancellation__mutmut_1(to: str, reference: str, refund_cents: int) -> EmailMessage:
    message = None
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = f"Booking {reference} cancelled"
    message.set_content(
        f"Your booking {reference} is cancelled, and {cents(refund_cents)} is on its way back "
        "to your card. It can take a few days to show.\n"
    )
    return message


def x_cancellation__mutmut_2(to: str, reference: str, refund_cents: int) -> EmailMessage:
    message = EmailMessage()
    message["From"] = None
    message["To"] = to
    message["Subject"] = f"Booking {reference} cancelled"
    message.set_content(
        f"Your booking {reference} is cancelled, and {cents(refund_cents)} is on its way back "
        "to your card. It can take a few days to show.\n"
    )
    return message


def x_cancellation__mutmut_3(to: str, reference: str, refund_cents: int) -> EmailMessage:
    message = EmailMessage()
    message["XXFromXX"] = FROM
    message["To"] = to
    message["Subject"] = f"Booking {reference} cancelled"
    message.set_content(
        f"Your booking {reference} is cancelled, and {cents(refund_cents)} is on its way back "
        "to your card. It can take a few days to show.\n"
    )
    return message


def x_cancellation__mutmut_4(to: str, reference: str, refund_cents: int) -> EmailMessage:
    message = EmailMessage()
    message["from"] = FROM
    message["To"] = to
    message["Subject"] = f"Booking {reference} cancelled"
    message.set_content(
        f"Your booking {reference} is cancelled, and {cents(refund_cents)} is on its way back "
        "to your card. It can take a few days to show.\n"
    )
    return message


def x_cancellation__mutmut_5(to: str, reference: str, refund_cents: int) -> EmailMessage:
    message = EmailMessage()
    message["FROM"] = FROM
    message["To"] = to
    message["Subject"] = f"Booking {reference} cancelled"
    message.set_content(
        f"Your booking {reference} is cancelled, and {cents(refund_cents)} is on its way back "
        "to your card. It can take a few days to show.\n"
    )
    return message


def x_cancellation__mutmut_6(to: str, reference: str, refund_cents: int) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = None
    message["Subject"] = f"Booking {reference} cancelled"
    message.set_content(
        f"Your booking {reference} is cancelled, and {cents(refund_cents)} is on its way back "
        "to your card. It can take a few days to show.\n"
    )
    return message


def x_cancellation__mutmut_7(to: str, reference: str, refund_cents: int) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["XXToXX"] = to
    message["Subject"] = f"Booking {reference} cancelled"
    message.set_content(
        f"Your booking {reference} is cancelled, and {cents(refund_cents)} is on its way back "
        "to your card. It can take a few days to show.\n"
    )
    return message


def x_cancellation__mutmut_8(to: str, reference: str, refund_cents: int) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["to"] = to
    message["Subject"] = f"Booking {reference} cancelled"
    message.set_content(
        f"Your booking {reference} is cancelled, and {cents(refund_cents)} is on its way back "
        "to your card. It can take a few days to show.\n"
    )
    return message


def x_cancellation__mutmut_9(to: str, reference: str, refund_cents: int) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["TO"] = to
    message["Subject"] = f"Booking {reference} cancelled"
    message.set_content(
        f"Your booking {reference} is cancelled, and {cents(refund_cents)} is on its way back "
        "to your card. It can take a few days to show.\n"
    )
    return message


def x_cancellation__mutmut_10(to: str, reference: str, refund_cents: int) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = None
    message.set_content(
        f"Your booking {reference} is cancelled, and {cents(refund_cents)} is on its way back "
        "to your card. It can take a few days to show.\n"
    )
    return message


def x_cancellation__mutmut_11(to: str, reference: str, refund_cents: int) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["XXSubjectXX"] = f"Booking {reference} cancelled"
    message.set_content(
        f"Your booking {reference} is cancelled, and {cents(refund_cents)} is on its way back "
        "to your card. It can take a few days to show.\n"
    )
    return message


def x_cancellation__mutmut_12(to: str, reference: str, refund_cents: int) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["subject"] = f"Booking {reference} cancelled"
    message.set_content(
        f"Your booking {reference} is cancelled, and {cents(refund_cents)} is on its way back "
        "to your card. It can take a few days to show.\n"
    )
    return message


def x_cancellation__mutmut_13(to: str, reference: str, refund_cents: int) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["SUBJECT"] = f"Booking {reference} cancelled"
    message.set_content(
        f"Your booking {reference} is cancelled, and {cents(refund_cents)} is on its way back "
        "to your card. It can take a few days to show.\n"
    )
    return message


def x_cancellation__mutmut_14(to: str, reference: str, refund_cents: int) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = f"Booking {reference} cancelled"
    message.set_content(
        None
    )
    return message


def x_cancellation__mutmut_15(to: str, reference: str, refund_cents: int) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = f"Booking {reference} cancelled"
    message.set_content(
        f"Your booking {reference} is cancelled, and {cents(None)} is on its way back "
        "to your card. It can take a few days to show.\n"
    )
    return message


def x_cancellation__mutmut_16(to: str, reference: str, refund_cents: int) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = f"Booking {reference} cancelled"
    message.set_content(
        f"Your booking {reference} is cancelled, and {cents(refund_cents)} is on its way back "
        "XXto your card. It can take a few days to show.\nXX"
    )
    return message


def x_cancellation__mutmut_17(to: str, reference: str, refund_cents: int) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = f"Booking {reference} cancelled"
    message.set_content(
        f"Your booking {reference} is cancelled, and {cents(refund_cents)} is on its way back "
        "to your card. it can take a few days to show.\n"
    )
    return message


def x_cancellation__mutmut_18(to: str, reference: str, refund_cents: int) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = f"Booking {reference} cancelled"
    message.set_content(
        f"Your booking {reference} is cancelled, and {cents(refund_cents)} is on its way back "
        "TO YOUR CARD. IT CAN TAKE A FEW DAYS TO SHOW.\n"
    )
    return message

mutants_x_cancellation__mutmut['_mutmut_orig'] = x_cancellation__mutmut_orig # type: ignore # mutmut generated
mutants_x_cancellation__mutmut['x_cancellation__mutmut_1'] = x_cancellation__mutmut_1 # type: ignore # mutmut generated
mutants_x_cancellation__mutmut['x_cancellation__mutmut_2'] = x_cancellation__mutmut_2 # type: ignore # mutmut generated
mutants_x_cancellation__mutmut['x_cancellation__mutmut_3'] = x_cancellation__mutmut_3 # type: ignore # mutmut generated
mutants_x_cancellation__mutmut['x_cancellation__mutmut_4'] = x_cancellation__mutmut_4 # type: ignore # mutmut generated
mutants_x_cancellation__mutmut['x_cancellation__mutmut_5'] = x_cancellation__mutmut_5 # type: ignore # mutmut generated
mutants_x_cancellation__mutmut['x_cancellation__mutmut_6'] = x_cancellation__mutmut_6 # type: ignore # mutmut generated
mutants_x_cancellation__mutmut['x_cancellation__mutmut_7'] = x_cancellation__mutmut_7 # type: ignore # mutmut generated
mutants_x_cancellation__mutmut['x_cancellation__mutmut_8'] = x_cancellation__mutmut_8 # type: ignore # mutmut generated
mutants_x_cancellation__mutmut['x_cancellation__mutmut_9'] = x_cancellation__mutmut_9 # type: ignore # mutmut generated
mutants_x_cancellation__mutmut['x_cancellation__mutmut_10'] = x_cancellation__mutmut_10 # type: ignore # mutmut generated
mutants_x_cancellation__mutmut['x_cancellation__mutmut_11'] = x_cancellation__mutmut_11 # type: ignore # mutmut generated
mutants_x_cancellation__mutmut['x_cancellation__mutmut_12'] = x_cancellation__mutmut_12 # type: ignore # mutmut generated
mutants_x_cancellation__mutmut['x_cancellation__mutmut_13'] = x_cancellation__mutmut_13 # type: ignore # mutmut generated
mutants_x_cancellation__mutmut['x_cancellation__mutmut_14'] = x_cancellation__mutmut_14 # type: ignore # mutmut generated
mutants_x_cancellation__mutmut['x_cancellation__mutmut_15'] = x_cancellation__mutmut_15 # type: ignore # mutmut generated
mutants_x_cancellation__mutmut['x_cancellation__mutmut_16'] = x_cancellation__mutmut_16 # type: ignore # mutmut generated
mutants_x_cancellation__mutmut['x_cancellation__mutmut_17'] = x_cancellation__mutmut_17 # type: ignore # mutmut generated
mutants_x_cancellation__mutmut['x_cancellation__mutmut_18'] = x_cancellation__mutmut_18 # type: ignore # mutmut generated
mutants_x_confirm_signup__mutmut: MutantDict = {}  # type: ignore # mutmut generated


@_mutmut_mutated(mutants_x_confirm_signup__mutmut)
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


def x_confirm_signup__mutmut_orig(to: str, name: str, link: str, token: str, hours: int) -> EmailMessage:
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


def x_confirm_signup__mutmut_1(to: str, name: str, link: str, token: str, hours: int) -> EmailMessage:
    message = None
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


def x_confirm_signup__mutmut_2(to: str, name: str, link: str, token: str, hours: int) -> EmailMessage:
    message = EmailMessage()
    message["From"] = None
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


def x_confirm_signup__mutmut_3(to: str, name: str, link: str, token: str, hours: int) -> EmailMessage:
    message = EmailMessage()
    message["XXFromXX"] = FROM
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


def x_confirm_signup__mutmut_4(to: str, name: str, link: str, token: str, hours: int) -> EmailMessage:
    message = EmailMessage()
    message["from"] = FROM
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


def x_confirm_signup__mutmut_5(to: str, name: str, link: str, token: str, hours: int) -> EmailMessage:
    message = EmailMessage()
    message["FROM"] = FROM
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


def x_confirm_signup__mutmut_6(to: str, name: str, link: str, token: str, hours: int) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = None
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


def x_confirm_signup__mutmut_7(to: str, name: str, link: str, token: str, hours: int) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["XXToXX"] = to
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


def x_confirm_signup__mutmut_8(to: str, name: str, link: str, token: str, hours: int) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["to"] = to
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


def x_confirm_signup__mutmut_9(to: str, name: str, link: str, token: str, hours: int) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["TO"] = to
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


def x_confirm_signup__mutmut_10(to: str, name: str, link: str, token: str, hours: int) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = None
    message.set_content(
        f"Hi {name},\n\n"
        "Use this link to confirm your email and finish signing up:\n\n"
        f"  {link}\n\n"
        f"In the app, you can paste this code instead:\n\n  {token}\n\n"
        f"The link works once, for {hours} hours. If you didn't sign up, ignore this "
        "email and no account is made.\n"
    )
    return message


def x_confirm_signup__mutmut_11(to: str, name: str, link: str, token: str, hours: int) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["XXSubjectXX"] = "Confirm your email to finish signing up"
    message.set_content(
        f"Hi {name},\n\n"
        "Use this link to confirm your email and finish signing up:\n\n"
        f"  {link}\n\n"
        f"In the app, you can paste this code instead:\n\n  {token}\n\n"
        f"The link works once, for {hours} hours. If you didn't sign up, ignore this "
        "email and no account is made.\n"
    )
    return message


def x_confirm_signup__mutmut_12(to: str, name: str, link: str, token: str, hours: int) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["subject"] = "Confirm your email to finish signing up"
    message.set_content(
        f"Hi {name},\n\n"
        "Use this link to confirm your email and finish signing up:\n\n"
        f"  {link}\n\n"
        f"In the app, you can paste this code instead:\n\n  {token}\n\n"
        f"The link works once, for {hours} hours. If you didn't sign up, ignore this "
        "email and no account is made.\n"
    )
    return message


def x_confirm_signup__mutmut_13(to: str, name: str, link: str, token: str, hours: int) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["SUBJECT"] = "Confirm your email to finish signing up"
    message.set_content(
        f"Hi {name},\n\n"
        "Use this link to confirm your email and finish signing up:\n\n"
        f"  {link}\n\n"
        f"In the app, you can paste this code instead:\n\n  {token}\n\n"
        f"The link works once, for {hours} hours. If you didn't sign up, ignore this "
        "email and no account is made.\n"
    )
    return message


def x_confirm_signup__mutmut_14(to: str, name: str, link: str, token: str, hours: int) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = "XXConfirm your email to finish signing upXX"
    message.set_content(
        f"Hi {name},\n\n"
        "Use this link to confirm your email and finish signing up:\n\n"
        f"  {link}\n\n"
        f"In the app, you can paste this code instead:\n\n  {token}\n\n"
        f"The link works once, for {hours} hours. If you didn't sign up, ignore this "
        "email and no account is made.\n"
    )
    return message


def x_confirm_signup__mutmut_15(to: str, name: str, link: str, token: str, hours: int) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = "confirm your email to finish signing up"
    message.set_content(
        f"Hi {name},\n\n"
        "Use this link to confirm your email and finish signing up:\n\n"
        f"  {link}\n\n"
        f"In the app, you can paste this code instead:\n\n  {token}\n\n"
        f"The link works once, for {hours} hours. If you didn't sign up, ignore this "
        "email and no account is made.\n"
    )
    return message


def x_confirm_signup__mutmut_16(to: str, name: str, link: str, token: str, hours: int) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = "CONFIRM YOUR EMAIL TO FINISH SIGNING UP"
    message.set_content(
        f"Hi {name},\n\n"
        "Use this link to confirm your email and finish signing up:\n\n"
        f"  {link}\n\n"
        f"In the app, you can paste this code instead:\n\n  {token}\n\n"
        f"The link works once, for {hours} hours. If you didn't sign up, ignore this "
        "email and no account is made.\n"
    )
    return message


def x_confirm_signup__mutmut_17(to: str, name: str, link: str, token: str, hours: int) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = "Confirm your email to finish signing up"
    message.set_content(
        None
    )
    return message


def x_confirm_signup__mutmut_18(to: str, name: str, link: str, token: str, hours: int) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = "Confirm your email to finish signing up"
    message.set_content(
        f"Hi {name},\n\n"
        "XXUse this link to confirm your email and finish signing up:\n\nXX"
        f"  {link}\n\n"
        f"In the app, you can paste this code instead:\n\n  {token}\n\n"
        f"The link works once, for {hours} hours. If you didn't sign up, ignore this "
        "email and no account is made.\n"
    )
    return message


def x_confirm_signup__mutmut_19(to: str, name: str, link: str, token: str, hours: int) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = "Confirm your email to finish signing up"
    message.set_content(
        f"Hi {name},\n\n"
        "use this link to confirm your email and finish signing up:\n\n"
        f"  {link}\n\n"
        f"In the app, you can paste this code instead:\n\n  {token}\n\n"
        f"The link works once, for {hours} hours. If you didn't sign up, ignore this "
        "email and no account is made.\n"
    )
    return message


def x_confirm_signup__mutmut_20(to: str, name: str, link: str, token: str, hours: int) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = "Confirm your email to finish signing up"
    message.set_content(
        f"Hi {name},\n\n"
        "USE THIS LINK TO CONFIRM YOUR EMAIL AND FINISH SIGNING UP:\n\n"
        f"  {link}\n\n"
        f"In the app, you can paste this code instead:\n\n  {token}\n\n"
        f"The link works once, for {hours} hours. If you didn't sign up, ignore this "
        "email and no account is made.\n"
    )
    return message


def x_confirm_signup__mutmut_21(to: str, name: str, link: str, token: str, hours: int) -> EmailMessage:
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
        "XXemail and no account is made.\nXX"
    )
    return message


def x_confirm_signup__mutmut_22(to: str, name: str, link: str, token: str, hours: int) -> EmailMessage:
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
        "EMAIL AND NO ACCOUNT IS MADE.\n"
    )
    return message

mutants_x_confirm_signup__mutmut['_mutmut_orig'] = x_confirm_signup__mutmut_orig # type: ignore # mutmut generated
mutants_x_confirm_signup__mutmut['x_confirm_signup__mutmut_1'] = x_confirm_signup__mutmut_1 # type: ignore # mutmut generated
mutants_x_confirm_signup__mutmut['x_confirm_signup__mutmut_2'] = x_confirm_signup__mutmut_2 # type: ignore # mutmut generated
mutants_x_confirm_signup__mutmut['x_confirm_signup__mutmut_3'] = x_confirm_signup__mutmut_3 # type: ignore # mutmut generated
mutants_x_confirm_signup__mutmut['x_confirm_signup__mutmut_4'] = x_confirm_signup__mutmut_4 # type: ignore # mutmut generated
mutants_x_confirm_signup__mutmut['x_confirm_signup__mutmut_5'] = x_confirm_signup__mutmut_5 # type: ignore # mutmut generated
mutants_x_confirm_signup__mutmut['x_confirm_signup__mutmut_6'] = x_confirm_signup__mutmut_6 # type: ignore # mutmut generated
mutants_x_confirm_signup__mutmut['x_confirm_signup__mutmut_7'] = x_confirm_signup__mutmut_7 # type: ignore # mutmut generated
mutants_x_confirm_signup__mutmut['x_confirm_signup__mutmut_8'] = x_confirm_signup__mutmut_8 # type: ignore # mutmut generated
mutants_x_confirm_signup__mutmut['x_confirm_signup__mutmut_9'] = x_confirm_signup__mutmut_9 # type: ignore # mutmut generated
mutants_x_confirm_signup__mutmut['x_confirm_signup__mutmut_10'] = x_confirm_signup__mutmut_10 # type: ignore # mutmut generated
mutants_x_confirm_signup__mutmut['x_confirm_signup__mutmut_11'] = x_confirm_signup__mutmut_11 # type: ignore # mutmut generated
mutants_x_confirm_signup__mutmut['x_confirm_signup__mutmut_12'] = x_confirm_signup__mutmut_12 # type: ignore # mutmut generated
mutants_x_confirm_signup__mutmut['x_confirm_signup__mutmut_13'] = x_confirm_signup__mutmut_13 # type: ignore # mutmut generated
mutants_x_confirm_signup__mutmut['x_confirm_signup__mutmut_14'] = x_confirm_signup__mutmut_14 # type: ignore # mutmut generated
mutants_x_confirm_signup__mutmut['x_confirm_signup__mutmut_15'] = x_confirm_signup__mutmut_15 # type: ignore # mutmut generated
mutants_x_confirm_signup__mutmut['x_confirm_signup__mutmut_16'] = x_confirm_signup__mutmut_16 # type: ignore # mutmut generated
mutants_x_confirm_signup__mutmut['x_confirm_signup__mutmut_17'] = x_confirm_signup__mutmut_17 # type: ignore # mutmut generated
mutants_x_confirm_signup__mutmut['x_confirm_signup__mutmut_18'] = x_confirm_signup__mutmut_18 # type: ignore # mutmut generated
mutants_x_confirm_signup__mutmut['x_confirm_signup__mutmut_19'] = x_confirm_signup__mutmut_19 # type: ignore # mutmut generated
mutants_x_confirm_signup__mutmut['x_confirm_signup__mutmut_20'] = x_confirm_signup__mutmut_20 # type: ignore # mutmut generated
mutants_x_confirm_signup__mutmut['x_confirm_signup__mutmut_21'] = x_confirm_signup__mutmut_21 # type: ignore # mutmut generated
mutants_x_confirm_signup__mutmut['x_confirm_signup__mutmut_22'] = x_confirm_signup__mutmut_22 # type: ignore # mutmut generated
mutants_x_already_registered__mutmut: MutantDict = {}  # type: ignore # mutmut generated


@_mutmut_mutated(mutants_x_already_registered__mutmut)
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


def x_already_registered__mutmut_orig(to: str) -> EmailMessage:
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


def x_already_registered__mutmut_1(to: str) -> EmailMessage:
    message = None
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


def x_already_registered__mutmut_2(to: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = None
    message["To"] = to
    message["Subject"] = "You already have an account"
    message.set_content(
        "Someone tried to sign up with this email, but it already has an account, "
        "so nothing changed.\n\n"
        "If it was you, sign in instead, or change your password from your account. "
        "If it wasn't, you can ignore this email.\n"
    )
    return message


def x_already_registered__mutmut_3(to: str) -> EmailMessage:
    message = EmailMessage()
    message["XXFromXX"] = FROM
    message["To"] = to
    message["Subject"] = "You already have an account"
    message.set_content(
        "Someone tried to sign up with this email, but it already has an account, "
        "so nothing changed.\n\n"
        "If it was you, sign in instead, or change your password from your account. "
        "If it wasn't, you can ignore this email.\n"
    )
    return message


def x_already_registered__mutmut_4(to: str) -> EmailMessage:
    message = EmailMessage()
    message["from"] = FROM
    message["To"] = to
    message["Subject"] = "You already have an account"
    message.set_content(
        "Someone tried to sign up with this email, but it already has an account, "
        "so nothing changed.\n\n"
        "If it was you, sign in instead, or change your password from your account. "
        "If it wasn't, you can ignore this email.\n"
    )
    return message


def x_already_registered__mutmut_5(to: str) -> EmailMessage:
    message = EmailMessage()
    message["FROM"] = FROM
    message["To"] = to
    message["Subject"] = "You already have an account"
    message.set_content(
        "Someone tried to sign up with this email, but it already has an account, "
        "so nothing changed.\n\n"
        "If it was you, sign in instead, or change your password from your account. "
        "If it wasn't, you can ignore this email.\n"
    )
    return message


def x_already_registered__mutmut_6(to: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = None
    message["Subject"] = "You already have an account"
    message.set_content(
        "Someone tried to sign up with this email, but it already has an account, "
        "so nothing changed.\n\n"
        "If it was you, sign in instead, or change your password from your account. "
        "If it wasn't, you can ignore this email.\n"
    )
    return message


def x_already_registered__mutmut_7(to: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["XXToXX"] = to
    message["Subject"] = "You already have an account"
    message.set_content(
        "Someone tried to sign up with this email, but it already has an account, "
        "so nothing changed.\n\n"
        "If it was you, sign in instead, or change your password from your account. "
        "If it wasn't, you can ignore this email.\n"
    )
    return message


def x_already_registered__mutmut_8(to: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["to"] = to
    message["Subject"] = "You already have an account"
    message.set_content(
        "Someone tried to sign up with this email, but it already has an account, "
        "so nothing changed.\n\n"
        "If it was you, sign in instead, or change your password from your account. "
        "If it wasn't, you can ignore this email.\n"
    )
    return message


def x_already_registered__mutmut_9(to: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["TO"] = to
    message["Subject"] = "You already have an account"
    message.set_content(
        "Someone tried to sign up with this email, but it already has an account, "
        "so nothing changed.\n\n"
        "If it was you, sign in instead, or change your password from your account. "
        "If it wasn't, you can ignore this email.\n"
    )
    return message


def x_already_registered__mutmut_10(to: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = None
    message.set_content(
        "Someone tried to sign up with this email, but it already has an account, "
        "so nothing changed.\n\n"
        "If it was you, sign in instead, or change your password from your account. "
        "If it wasn't, you can ignore this email.\n"
    )
    return message


def x_already_registered__mutmut_11(to: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["XXSubjectXX"] = "You already have an account"
    message.set_content(
        "Someone tried to sign up with this email, but it already has an account, "
        "so nothing changed.\n\n"
        "If it was you, sign in instead, or change your password from your account. "
        "If it wasn't, you can ignore this email.\n"
    )
    return message


def x_already_registered__mutmut_12(to: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["subject"] = "You already have an account"
    message.set_content(
        "Someone tried to sign up with this email, but it already has an account, "
        "so nothing changed.\n\n"
        "If it was you, sign in instead, or change your password from your account. "
        "If it wasn't, you can ignore this email.\n"
    )
    return message


def x_already_registered__mutmut_13(to: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["SUBJECT"] = "You already have an account"
    message.set_content(
        "Someone tried to sign up with this email, but it already has an account, "
        "so nothing changed.\n\n"
        "If it was you, sign in instead, or change your password from your account. "
        "If it wasn't, you can ignore this email.\n"
    )
    return message


def x_already_registered__mutmut_14(to: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = "XXYou already have an accountXX"
    message.set_content(
        "Someone tried to sign up with this email, but it already has an account, "
        "so nothing changed.\n\n"
        "If it was you, sign in instead, or change your password from your account. "
        "If it wasn't, you can ignore this email.\n"
    )
    return message


def x_already_registered__mutmut_15(to: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = "you already have an account"
    message.set_content(
        "Someone tried to sign up with this email, but it already has an account, "
        "so nothing changed.\n\n"
        "If it was you, sign in instead, or change your password from your account. "
        "If it wasn't, you can ignore this email.\n"
    )
    return message


def x_already_registered__mutmut_16(to: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = "YOU ALREADY HAVE AN ACCOUNT"
    message.set_content(
        "Someone tried to sign up with this email, but it already has an account, "
        "so nothing changed.\n\n"
        "If it was you, sign in instead, or change your password from your account. "
        "If it wasn't, you can ignore this email.\n"
    )
    return message


def x_already_registered__mutmut_17(to: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = "You already have an account"
    message.set_content(
        None
    )
    return message


def x_already_registered__mutmut_18(to: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = "You already have an account"
    message.set_content(
        "XXSomeone tried to sign up with this email, but it already has an account, XX"
        "so nothing changed.\n\n"
        "If it was you, sign in instead, or change your password from your account. "
        "If it wasn't, you can ignore this email.\n"
    )
    return message


def x_already_registered__mutmut_19(to: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = "You already have an account"
    message.set_content(
        "someone tried to sign up with this email, but it already has an account, "
        "so nothing changed.\n\n"
        "If it was you, sign in instead, or change your password from your account. "
        "If it wasn't, you can ignore this email.\n"
    )
    return message


def x_already_registered__mutmut_20(to: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = "You already have an account"
    message.set_content(
        "SOMEONE TRIED TO SIGN UP WITH THIS EMAIL, BUT IT ALREADY HAS AN ACCOUNT, "
        "so nothing changed.\n\n"
        "If it was you, sign in instead, or change your password from your account. "
        "If it wasn't, you can ignore this email.\n"
    )
    return message


def x_already_registered__mutmut_21(to: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = "You already have an account"
    message.set_content(
        "Someone tried to sign up with this email, but it already has an account, "
        "XXso nothing changed.\n\nXX"
        "If it was you, sign in instead, or change your password from your account. "
        "If it wasn't, you can ignore this email.\n"
    )
    return message


def x_already_registered__mutmut_22(to: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = "You already have an account"
    message.set_content(
        "Someone tried to sign up with this email, but it already has an account, "
        "SO NOTHING CHANGED.\n\n"
        "If it was you, sign in instead, or change your password from your account. "
        "If it wasn't, you can ignore this email.\n"
    )
    return message


def x_already_registered__mutmut_23(to: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = "You already have an account"
    message.set_content(
        "Someone tried to sign up with this email, but it already has an account, "
        "so nothing changed.\n\n"
        "XXIf it was you, sign in instead, or change your password from your account. XX"
        "If it wasn't, you can ignore this email.\n"
    )
    return message


def x_already_registered__mutmut_24(to: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = "You already have an account"
    message.set_content(
        "Someone tried to sign up with this email, but it already has an account, "
        "so nothing changed.\n\n"
        "if it was you, sign in instead, or change your password from your account. "
        "If it wasn't, you can ignore this email.\n"
    )
    return message


def x_already_registered__mutmut_25(to: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = "You already have an account"
    message.set_content(
        "Someone tried to sign up with this email, but it already has an account, "
        "so nothing changed.\n\n"
        "IF IT WAS YOU, SIGN IN INSTEAD, OR CHANGE YOUR PASSWORD FROM YOUR ACCOUNT. "
        "If it wasn't, you can ignore this email.\n"
    )
    return message


def x_already_registered__mutmut_26(to: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = "You already have an account"
    message.set_content(
        "Someone tried to sign up with this email, but it already has an account, "
        "so nothing changed.\n\n"
        "If it was you, sign in instead, or change your password from your account. "
        "XXIf it wasn't, you can ignore this email.\nXX"
    )
    return message


def x_already_registered__mutmut_27(to: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = "You already have an account"
    message.set_content(
        "Someone tried to sign up with this email, but it already has an account, "
        "so nothing changed.\n\n"
        "If it was you, sign in instead, or change your password from your account. "
        "if it wasn't, you can ignore this email.\n"
    )
    return message


def x_already_registered__mutmut_28(to: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = FROM
    message["To"] = to
    message["Subject"] = "You already have an account"
    message.set_content(
        "Someone tried to sign up with this email, but it already has an account, "
        "so nothing changed.\n\n"
        "If it was you, sign in instead, or change your password from your account. "
        "IF IT WASN'T, YOU CAN IGNORE THIS EMAIL.\n"
    )
    return message

mutants_x_already_registered__mutmut['_mutmut_orig'] = x_already_registered__mutmut_orig # type: ignore # mutmut generated
mutants_x_already_registered__mutmut['x_already_registered__mutmut_1'] = x_already_registered__mutmut_1 # type: ignore # mutmut generated
mutants_x_already_registered__mutmut['x_already_registered__mutmut_2'] = x_already_registered__mutmut_2 # type: ignore # mutmut generated
mutants_x_already_registered__mutmut['x_already_registered__mutmut_3'] = x_already_registered__mutmut_3 # type: ignore # mutmut generated
mutants_x_already_registered__mutmut['x_already_registered__mutmut_4'] = x_already_registered__mutmut_4 # type: ignore # mutmut generated
mutants_x_already_registered__mutmut['x_already_registered__mutmut_5'] = x_already_registered__mutmut_5 # type: ignore # mutmut generated
mutants_x_already_registered__mutmut['x_already_registered__mutmut_6'] = x_already_registered__mutmut_6 # type: ignore # mutmut generated
mutants_x_already_registered__mutmut['x_already_registered__mutmut_7'] = x_already_registered__mutmut_7 # type: ignore # mutmut generated
mutants_x_already_registered__mutmut['x_already_registered__mutmut_8'] = x_already_registered__mutmut_8 # type: ignore # mutmut generated
mutants_x_already_registered__mutmut['x_already_registered__mutmut_9'] = x_already_registered__mutmut_9 # type: ignore # mutmut generated
mutants_x_already_registered__mutmut['x_already_registered__mutmut_10'] = x_already_registered__mutmut_10 # type: ignore # mutmut generated
mutants_x_already_registered__mutmut['x_already_registered__mutmut_11'] = x_already_registered__mutmut_11 # type: ignore # mutmut generated
mutants_x_already_registered__mutmut['x_already_registered__mutmut_12'] = x_already_registered__mutmut_12 # type: ignore # mutmut generated
mutants_x_already_registered__mutmut['x_already_registered__mutmut_13'] = x_already_registered__mutmut_13 # type: ignore # mutmut generated
mutants_x_already_registered__mutmut['x_already_registered__mutmut_14'] = x_already_registered__mutmut_14 # type: ignore # mutmut generated
mutants_x_already_registered__mutmut['x_already_registered__mutmut_15'] = x_already_registered__mutmut_15 # type: ignore # mutmut generated
mutants_x_already_registered__mutmut['x_already_registered__mutmut_16'] = x_already_registered__mutmut_16 # type: ignore # mutmut generated
mutants_x_already_registered__mutmut['x_already_registered__mutmut_17'] = x_already_registered__mutmut_17 # type: ignore # mutmut generated
mutants_x_already_registered__mutmut['x_already_registered__mutmut_18'] = x_already_registered__mutmut_18 # type: ignore # mutmut generated
mutants_x_already_registered__mutmut['x_already_registered__mutmut_19'] = x_already_registered__mutmut_19 # type: ignore # mutmut generated
mutants_x_already_registered__mutmut['x_already_registered__mutmut_20'] = x_already_registered__mutmut_20 # type: ignore # mutmut generated
mutants_x_already_registered__mutmut['x_already_registered__mutmut_21'] = x_already_registered__mutmut_21 # type: ignore # mutmut generated
mutants_x_already_registered__mutmut['x_already_registered__mutmut_22'] = x_already_registered__mutmut_22 # type: ignore # mutmut generated
mutants_x_already_registered__mutmut['x_already_registered__mutmut_23'] = x_already_registered__mutmut_23 # type: ignore # mutmut generated
mutants_x_already_registered__mutmut['x_already_registered__mutmut_24'] = x_already_registered__mutmut_24 # type: ignore # mutmut generated
mutants_x_already_registered__mutmut['x_already_registered__mutmut_25'] = x_already_registered__mutmut_25 # type: ignore # mutmut generated
mutants_x_already_registered__mutmut['x_already_registered__mutmut_26'] = x_already_registered__mutmut_26 # type: ignore # mutmut generated
mutants_x_already_registered__mutmut['x_already_registered__mutmut_27'] = x_already_registered__mutmut_27 # type: ignore # mutmut generated
mutants_x_already_registered__mutmut['x_already_registered__mutmut_28'] = x_already_registered__mutmut_28 # type: ignore # mutmut generated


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
    "SELECT 'Seat ' || s.label AS text, i.price_cents AS cents, e.starts_at "
    "FROM order_items i JOIN seats s ON s.id = i.seat_id JOIN events e ON e.id = s.event_id "
    "WHERE i.order_id = :order "
    "UNION ALL "
    "SELECT p.name || ' x ' || op.quantity, op.price_cents * op.quantity, e.starts_at "
    "FROM order_products op JOIN products p ON p.id = op.product_id "
    "LEFT JOIN events e ON e.id = p.event_id WHERE op.order_id = :order"
)
mutants_xǁSenderǁ__init____mutmut: MutantDict = {}  # type: ignore # mutmut generated
mutants_xǁSenderǁstart__mutmut: MutantDict = {}  # type: ignore # mutmut generated
mutants_xǁSenderǁstop__mutmut: MutantDict = {}  # type: ignore # mutmut generated
mutants_xǁSenderǁ_run__mutmut: MutantDict = {}  # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut: MutantDict = {}  # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut: MutantDict = {}  # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut: MutantDict = {}  # type: ignore # mutmut generated


class Sender:
    """Delivers outbox emails in a background thread, every `interval` seconds."""

    @_mutmut_mutated(mutants_xǁSenderǁ__init____mutmut)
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

    def xǁSenderǁ__init____mutmut_orig(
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

    def xǁSenderǁ__init____mutmut_1(
        self,
        engine: Engine,
        host: str,
        port: int,
        interval: float = 3.0,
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

    def xǁSenderǁ__init____mutmut_2(
        self,
        engine: Engine,
        host: str,
        port: int,
        interval: float = 2.0,
        batch: int = 21,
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

    def xǁSenderǁ__init____mutmut_3(
        self,
        engine: Engine,
        host: str,
        port: int,
        interval: float = 2.0,
        batch: int = 20,
        timeout: float = 6.0,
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

    def xǁSenderǁ__init____mutmut_4(
        self,
        engine: Engine,
        host: str,
        port: int,
        interval: float = 2.0,
        batch: int = 20,
        timeout: float = 5.0,
        confirm_url: str = "XXhttp://localhost:5173/confirm-email#token={token}XX",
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

    def xǁSenderǁ__init____mutmut_5(
        self,
        engine: Engine,
        host: str,
        port: int,
        interval: float = 2.0,
        batch: int = 20,
        timeout: float = 5.0,
        confirm_url: str = "HTTP://LOCALHOST:5173/CONFIRM-EMAIL#TOKEN={TOKEN}",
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

    def xǁSenderǁ__init____mutmut_6(
        self,
        engine: Engine,
        host: str,
        port: int,
        interval: float = 2.0,
        batch: int = 20,
        timeout: float = 5.0,
        confirm_url: str = "http://localhost:5173/confirm-email#token={token}",
        link_hours: int = 25,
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

    def xǁSenderǁ__init____mutmut_7(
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
        self.engine = None
        self.confirm_url = confirm_url
        self.link_hours = link_hours
        self.host = host
        self.port = port
        self.interval = interval
        self.batch = batch
        self.timeout = timeout
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def xǁSenderǁ__init____mutmut_8(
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
        self.confirm_url = None
        self.link_hours = link_hours
        self.host = host
        self.port = port
        self.interval = interval
        self.batch = batch
        self.timeout = timeout
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def xǁSenderǁ__init____mutmut_9(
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
        self.link_hours = None
        self.host = host
        self.port = port
        self.interval = interval
        self.batch = batch
        self.timeout = timeout
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def xǁSenderǁ__init____mutmut_10(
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
        self.host = None
        self.port = port
        self.interval = interval
        self.batch = batch
        self.timeout = timeout
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def xǁSenderǁ__init____mutmut_11(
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
        self.port = None
        self.interval = interval
        self.batch = batch
        self.timeout = timeout
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def xǁSenderǁ__init____mutmut_12(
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
        self.interval = None
        self.batch = batch
        self.timeout = timeout
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def xǁSenderǁ__init____mutmut_13(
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
        self.batch = None
        self.timeout = timeout
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def xǁSenderǁ__init____mutmut_14(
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
        self.timeout = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def xǁSenderǁ__init____mutmut_15(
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
        self._stop = None
        self._thread: threading.Thread | None = None

    def xǁSenderǁ__init____mutmut_16(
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
        self._thread: threading.Thread | None = ""

    @_mutmut_mutated(mutants_xǁSenderǁstart__mutmut)
    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="mail-sender", daemon=True)
        self._thread.start()

    def xǁSenderǁstart__mutmut_orig(self) -> None:
        self._thread = threading.Thread(target=self._run, name="mail-sender", daemon=True)
        self._thread.start()

    def xǁSenderǁstart__mutmut_1(self) -> None:
        self._thread = None
        self._thread.start()

    def xǁSenderǁstart__mutmut_2(self) -> None:
        self._thread = threading.Thread(target=None, name="mail-sender", daemon=True)
        self._thread.start()

    def xǁSenderǁstart__mutmut_3(self) -> None:
        self._thread = threading.Thread(target=self._run, name=None, daemon=True)
        self._thread.start()

    def xǁSenderǁstart__mutmut_4(self) -> None:
        self._thread = threading.Thread(target=self._run, name="mail-sender", daemon=None)
        self._thread.start()

    def xǁSenderǁstart__mutmut_5(self) -> None:
        self._thread = threading.Thread(name="mail-sender", daemon=True)
        self._thread.start()

    def xǁSenderǁstart__mutmut_6(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def xǁSenderǁstart__mutmut_7(self) -> None:
        self._thread = threading.Thread(target=self._run, name="mail-sender", )
        self._thread.start()

    def xǁSenderǁstart__mutmut_8(self) -> None:
        self._thread = threading.Thread(target=self._run, name="XXmail-senderXX", daemon=True)
        self._thread.start()

    def xǁSenderǁstart__mutmut_9(self) -> None:
        self._thread = threading.Thread(target=self._run, name="MAIL-SENDER", daemon=True)
        self._thread.start()

    def xǁSenderǁstart__mutmut_10(self) -> None:
        self._thread = threading.Thread(target=self._run, name="mail-sender", daemon=False)
        self._thread.start()

    @_mutmut_mutated(mutants_xǁSenderǁstop__mutmut)
    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=10)

    def xǁSenderǁstop__mutmut_orig(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=10)

    def xǁSenderǁstop__mutmut_1(self) -> None:
        self._stop.set()
        if self._thread is None:
            self._thread.join(timeout=10)

    def xǁSenderǁstop__mutmut_2(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=None)

    def xǁSenderǁstop__mutmut_3(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=11)

    @_mutmut_mutated(mutants_xǁSenderǁ_run__mutmut)
    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                while self.send_pending() == self.batch and not self._stop.is_set():
                    pass  # a full batch: there may be more waiting
            except Exception:  # noqa: BLE001 - the loop must survive anything and retry
                EMAIL_FAILURES.inc()
                log.warning("Couldn't send emails; will retry", exc_info=True)
            self._stop.wait(self.interval)

    def xǁSenderǁ_run__mutmut_orig(self) -> None:
        while not self._stop.is_set():
            try:
                while self.send_pending() == self.batch and not self._stop.is_set():
                    pass  # a full batch: there may be more waiting
            except Exception:  # noqa: BLE001 - the loop must survive anything and retry
                EMAIL_FAILURES.inc()
                log.warning("Couldn't send emails; will retry", exc_info=True)
            self._stop.wait(self.interval)

    def xǁSenderǁ_run__mutmut_1(self) -> None:
        while self._stop.is_set():
            try:
                while self.send_pending() == self.batch and not self._stop.is_set():
                    pass  # a full batch: there may be more waiting
            except Exception:  # noqa: BLE001 - the loop must survive anything and retry
                EMAIL_FAILURES.inc()
                log.warning("Couldn't send emails; will retry", exc_info=True)
            self._stop.wait(self.interval)

    def xǁSenderǁ_run__mutmut_2(self) -> None:
        while not self._stop.is_set():
            try:
                while self.send_pending() == self.batch or not self._stop.is_set():
                    pass  # a full batch: there may be more waiting
            except Exception:  # noqa: BLE001 - the loop must survive anything and retry
                EMAIL_FAILURES.inc()
                log.warning("Couldn't send emails; will retry", exc_info=True)
            self._stop.wait(self.interval)

    def xǁSenderǁ_run__mutmut_3(self) -> None:
        while not self._stop.is_set():
            try:
                while self.send_pending() != self.batch and not self._stop.is_set():
                    pass  # a full batch: there may be more waiting
            except Exception:  # noqa: BLE001 - the loop must survive anything and retry
                EMAIL_FAILURES.inc()
                log.warning("Couldn't send emails; will retry", exc_info=True)
            self._stop.wait(self.interval)

    def xǁSenderǁ_run__mutmut_4(self) -> None:
        while not self._stop.is_set():
            try:
                while self.send_pending() == self.batch and self._stop.is_set():
                    pass  # a full batch: there may be more waiting
            except Exception:  # noqa: BLE001 - the loop must survive anything and retry
                EMAIL_FAILURES.inc()
                log.warning("Couldn't send emails; will retry", exc_info=True)
            self._stop.wait(self.interval)

    def xǁSenderǁ_run__mutmut_5(self) -> None:
        while not self._stop.is_set():
            try:
                while self.send_pending() == self.batch and not self._stop.is_set():
                    pass  # a full batch: there may be more waiting
            except Exception:  # noqa: BLE001 - the loop must survive anything and retry
                EMAIL_FAILURES.inc()
                log.warning(None, exc_info=True)
            self._stop.wait(self.interval)

    def xǁSenderǁ_run__mutmut_6(self) -> None:
        while not self._stop.is_set():
            try:
                while self.send_pending() == self.batch and not self._stop.is_set():
                    pass  # a full batch: there may be more waiting
            except Exception:  # noqa: BLE001 - the loop must survive anything and retry
                EMAIL_FAILURES.inc()
                log.warning("Couldn't send emails; will retry", exc_info=None)
            self._stop.wait(self.interval)

    def xǁSenderǁ_run__mutmut_7(self) -> None:
        while not self._stop.is_set():
            try:
                while self.send_pending() == self.batch and not self._stop.is_set():
                    pass  # a full batch: there may be more waiting
            except Exception:  # noqa: BLE001 - the loop must survive anything and retry
                EMAIL_FAILURES.inc()
                log.warning(exc_info=True)
            self._stop.wait(self.interval)

    def xǁSenderǁ_run__mutmut_8(self) -> None:
        while not self._stop.is_set():
            try:
                while self.send_pending() == self.batch and not self._stop.is_set():
                    pass  # a full batch: there may be more waiting
            except Exception:  # noqa: BLE001 - the loop must survive anything and retry
                EMAIL_FAILURES.inc()
                log.warning("Couldn't send emails; will retry", )
            self._stop.wait(self.interval)

    def xǁSenderǁ_run__mutmut_9(self) -> None:
        while not self._stop.is_set():
            try:
                while self.send_pending() == self.batch and not self._stop.is_set():
                    pass  # a full batch: there may be more waiting
            except Exception:  # noqa: BLE001 - the loop must survive anything and retry
                EMAIL_FAILURES.inc()
                log.warning("XXCouldn't send emails; will retryXX", exc_info=True)
            self._stop.wait(self.interval)

    def xǁSenderǁ_run__mutmut_10(self) -> None:
        while not self._stop.is_set():
            try:
                while self.send_pending() == self.batch and not self._stop.is_set():
                    pass  # a full batch: there may be more waiting
            except Exception:  # noqa: BLE001 - the loop must survive anything and retry
                EMAIL_FAILURES.inc()
                log.warning("couldn't send emails; will retry", exc_info=True)
            self._stop.wait(self.interval)

    def xǁSenderǁ_run__mutmut_11(self) -> None:
        while not self._stop.is_set():
            try:
                while self.send_pending() == self.batch and not self._stop.is_set():
                    pass  # a full batch: there may be more waiting
            except Exception:  # noqa: BLE001 - the loop must survive anything and retry
                EMAIL_FAILURES.inc()
                log.warning("COULDN'T SEND EMAILS; WILL RETRY", exc_info=True)
            self._stop.wait(self.interval)

    def xǁSenderǁ_run__mutmut_12(self) -> None:
        while not self._stop.is_set():
            try:
                while self.send_pending() == self.batch and not self._stop.is_set():
                    pass  # a full batch: there may be more waiting
            except Exception:  # noqa: BLE001 - the loop must survive anything and retry
                EMAIL_FAILURES.inc()
                log.warning("Couldn't send emails; will retry", exc_info=False)
            self._stop.wait(self.interval)

    def xǁSenderǁ_run__mutmut_13(self) -> None:
        while not self._stop.is_set():
            try:
                while self.send_pending() == self.batch and not self._stop.is_set():
                    pass  # a full batch: there may be more waiting
            except Exception:  # noqa: BLE001 - the loop must survive anything and retry
                EMAIL_FAILURES.inc()
                log.warning("Couldn't send emails; will retry", exc_info=True)
            self._stop.wait(None)

    @_mutmut_mutated(mutants_xǁSenderǁsend_pending__mutmut)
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

    def xǁSenderǁsend_pending__mutmut_orig(self) -> int:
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

    def xǁSenderǁsend_pending__mutmut_1(self) -> int:
        """Send one batch. Returns how many orders it handled.

        One transaction for the batch: if the mail server fails partway, the
        whole batch rolls back to unsent and is retried. Anything already
        accepted by the mail server may then be sent again (at least once).
        """
        with self.engine.begin() as conn:
            rows = None
            signups = conn.execute(_CLAIM_SIGNUPS, {"batch": self.batch}).mappings().all()
            if not rows and not signups:
                return 0
            with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as smtp:
                for row in rows:
                    self._send_one(conn, smtp, row)
                for signup in signups:
                    self._send_signup(conn, smtp, signup)
        return max(len(rows), len(signups))

    def xǁSenderǁsend_pending__mutmut_2(self) -> int:
        """Send one batch. Returns how many orders it handled.

        One transaction for the batch: if the mail server fails partway, the
        whole batch rolls back to unsent and is retried. Anything already
        accepted by the mail server may then be sent again (at least once).
        """
        with self.engine.begin() as conn:
            rows = conn.execute(None, {"batch": self.batch}).mappings().all()
            signups = conn.execute(_CLAIM_SIGNUPS, {"batch": self.batch}).mappings().all()
            if not rows and not signups:
                return 0
            with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as smtp:
                for row in rows:
                    self._send_one(conn, smtp, row)
                for signup in signups:
                    self._send_signup(conn, smtp, signup)
        return max(len(rows), len(signups))

    def xǁSenderǁsend_pending__mutmut_3(self) -> int:
        """Send one batch. Returns how many orders it handled.

        One transaction for the batch: if the mail server fails partway, the
        whole batch rolls back to unsent and is retried. Anything already
        accepted by the mail server may then be sent again (at least once).
        """
        with self.engine.begin() as conn:
            rows = conn.execute(_CLAIM, None).mappings().all()
            signups = conn.execute(_CLAIM_SIGNUPS, {"batch": self.batch}).mappings().all()
            if not rows and not signups:
                return 0
            with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as smtp:
                for row in rows:
                    self._send_one(conn, smtp, row)
                for signup in signups:
                    self._send_signup(conn, smtp, signup)
        return max(len(rows), len(signups))

    def xǁSenderǁsend_pending__mutmut_4(self) -> int:
        """Send one batch. Returns how many orders it handled.

        One transaction for the batch: if the mail server fails partway, the
        whole batch rolls back to unsent and is retried. Anything already
        accepted by the mail server may then be sent again (at least once).
        """
        with self.engine.begin() as conn:
            rows = conn.execute({"batch": self.batch}).mappings().all()
            signups = conn.execute(_CLAIM_SIGNUPS, {"batch": self.batch}).mappings().all()
            if not rows and not signups:
                return 0
            with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as smtp:
                for row in rows:
                    self._send_one(conn, smtp, row)
                for signup in signups:
                    self._send_signup(conn, smtp, signup)
        return max(len(rows), len(signups))

    def xǁSenderǁsend_pending__mutmut_5(self) -> int:
        """Send one batch. Returns how many orders it handled.

        One transaction for the batch: if the mail server fails partway, the
        whole batch rolls back to unsent and is retried. Anything already
        accepted by the mail server may then be sent again (at least once).
        """
        with self.engine.begin() as conn:
            rows = conn.execute(_CLAIM, ).mappings().all()
            signups = conn.execute(_CLAIM_SIGNUPS, {"batch": self.batch}).mappings().all()
            if not rows and not signups:
                return 0
            with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as smtp:
                for row in rows:
                    self._send_one(conn, smtp, row)
                for signup in signups:
                    self._send_signup(conn, smtp, signup)
        return max(len(rows), len(signups))

    def xǁSenderǁsend_pending__mutmut_6(self) -> int:
        """Send one batch. Returns how many orders it handled.

        One transaction for the batch: if the mail server fails partway, the
        whole batch rolls back to unsent and is retried. Anything already
        accepted by the mail server may then be sent again (at least once).
        """
        with self.engine.begin() as conn:
            rows = conn.execute(_CLAIM, {"XXbatchXX": self.batch}).mappings().all()
            signups = conn.execute(_CLAIM_SIGNUPS, {"batch": self.batch}).mappings().all()
            if not rows and not signups:
                return 0
            with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as smtp:
                for row in rows:
                    self._send_one(conn, smtp, row)
                for signup in signups:
                    self._send_signup(conn, smtp, signup)
        return max(len(rows), len(signups))

    def xǁSenderǁsend_pending__mutmut_7(self) -> int:
        """Send one batch. Returns how many orders it handled.

        One transaction for the batch: if the mail server fails partway, the
        whole batch rolls back to unsent and is retried. Anything already
        accepted by the mail server may then be sent again (at least once).
        """
        with self.engine.begin() as conn:
            rows = conn.execute(_CLAIM, {"BATCH": self.batch}).mappings().all()
            signups = conn.execute(_CLAIM_SIGNUPS, {"batch": self.batch}).mappings().all()
            if not rows and not signups:
                return 0
            with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as smtp:
                for row in rows:
                    self._send_one(conn, smtp, row)
                for signup in signups:
                    self._send_signup(conn, smtp, signup)
        return max(len(rows), len(signups))

    def xǁSenderǁsend_pending__mutmut_8(self) -> int:
        """Send one batch. Returns how many orders it handled.

        One transaction for the batch: if the mail server fails partway, the
        whole batch rolls back to unsent and is retried. Anything already
        accepted by the mail server may then be sent again (at least once).
        """
        with self.engine.begin() as conn:
            rows = conn.execute(_CLAIM, {"batch": self.batch}).mappings().all()
            signups = None
            if not rows and not signups:
                return 0
            with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as smtp:
                for row in rows:
                    self._send_one(conn, smtp, row)
                for signup in signups:
                    self._send_signup(conn, smtp, signup)
        return max(len(rows), len(signups))

    def xǁSenderǁsend_pending__mutmut_9(self) -> int:
        """Send one batch. Returns how many orders it handled.

        One transaction for the batch: if the mail server fails partway, the
        whole batch rolls back to unsent and is retried. Anything already
        accepted by the mail server may then be sent again (at least once).
        """
        with self.engine.begin() as conn:
            rows = conn.execute(_CLAIM, {"batch": self.batch}).mappings().all()
            signups = conn.execute(None, {"batch": self.batch}).mappings().all()
            if not rows and not signups:
                return 0
            with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as smtp:
                for row in rows:
                    self._send_one(conn, smtp, row)
                for signup in signups:
                    self._send_signup(conn, smtp, signup)
        return max(len(rows), len(signups))

    def xǁSenderǁsend_pending__mutmut_10(self) -> int:
        """Send one batch. Returns how many orders it handled.

        One transaction for the batch: if the mail server fails partway, the
        whole batch rolls back to unsent and is retried. Anything already
        accepted by the mail server may then be sent again (at least once).
        """
        with self.engine.begin() as conn:
            rows = conn.execute(_CLAIM, {"batch": self.batch}).mappings().all()
            signups = conn.execute(_CLAIM_SIGNUPS, None).mappings().all()
            if not rows and not signups:
                return 0
            with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as smtp:
                for row in rows:
                    self._send_one(conn, smtp, row)
                for signup in signups:
                    self._send_signup(conn, smtp, signup)
        return max(len(rows), len(signups))

    def xǁSenderǁsend_pending__mutmut_11(self) -> int:
        """Send one batch. Returns how many orders it handled.

        One transaction for the batch: if the mail server fails partway, the
        whole batch rolls back to unsent and is retried. Anything already
        accepted by the mail server may then be sent again (at least once).
        """
        with self.engine.begin() as conn:
            rows = conn.execute(_CLAIM, {"batch": self.batch}).mappings().all()
            signups = conn.execute({"batch": self.batch}).mappings().all()
            if not rows and not signups:
                return 0
            with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as smtp:
                for row in rows:
                    self._send_one(conn, smtp, row)
                for signup in signups:
                    self._send_signup(conn, smtp, signup)
        return max(len(rows), len(signups))

    def xǁSenderǁsend_pending__mutmut_12(self) -> int:
        """Send one batch. Returns how many orders it handled.

        One transaction for the batch: if the mail server fails partway, the
        whole batch rolls back to unsent and is retried. Anything already
        accepted by the mail server may then be sent again (at least once).
        """
        with self.engine.begin() as conn:
            rows = conn.execute(_CLAIM, {"batch": self.batch}).mappings().all()
            signups = conn.execute(_CLAIM_SIGNUPS, ).mappings().all()
            if not rows and not signups:
                return 0
            with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as smtp:
                for row in rows:
                    self._send_one(conn, smtp, row)
                for signup in signups:
                    self._send_signup(conn, smtp, signup)
        return max(len(rows), len(signups))

    def xǁSenderǁsend_pending__mutmut_13(self) -> int:
        """Send one batch. Returns how many orders it handled.

        One transaction for the batch: if the mail server fails partway, the
        whole batch rolls back to unsent and is retried. Anything already
        accepted by the mail server may then be sent again (at least once).
        """
        with self.engine.begin() as conn:
            rows = conn.execute(_CLAIM, {"batch": self.batch}).mappings().all()
            signups = conn.execute(_CLAIM_SIGNUPS, {"XXbatchXX": self.batch}).mappings().all()
            if not rows and not signups:
                return 0
            with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as smtp:
                for row in rows:
                    self._send_one(conn, smtp, row)
                for signup in signups:
                    self._send_signup(conn, smtp, signup)
        return max(len(rows), len(signups))

    def xǁSenderǁsend_pending__mutmut_14(self) -> int:
        """Send one batch. Returns how many orders it handled.

        One transaction for the batch: if the mail server fails partway, the
        whole batch rolls back to unsent and is retried. Anything already
        accepted by the mail server may then be sent again (at least once).
        """
        with self.engine.begin() as conn:
            rows = conn.execute(_CLAIM, {"batch": self.batch}).mappings().all()
            signups = conn.execute(_CLAIM_SIGNUPS, {"BATCH": self.batch}).mappings().all()
            if not rows and not signups:
                return 0
            with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as smtp:
                for row in rows:
                    self._send_one(conn, smtp, row)
                for signup in signups:
                    self._send_signup(conn, smtp, signup)
        return max(len(rows), len(signups))

    def xǁSenderǁsend_pending__mutmut_15(self) -> int:
        """Send one batch. Returns how many orders it handled.

        One transaction for the batch: if the mail server fails partway, the
        whole batch rolls back to unsent and is retried. Anything already
        accepted by the mail server may then be sent again (at least once).
        """
        with self.engine.begin() as conn:
            rows = conn.execute(_CLAIM, {"batch": self.batch}).mappings().all()
            signups = conn.execute(_CLAIM_SIGNUPS, {"batch": self.batch}).mappings().all()
            if not rows or not signups:
                return 0
            with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as smtp:
                for row in rows:
                    self._send_one(conn, smtp, row)
                for signup in signups:
                    self._send_signup(conn, smtp, signup)
        return max(len(rows), len(signups))

    def xǁSenderǁsend_pending__mutmut_16(self) -> int:
        """Send one batch. Returns how many orders it handled.

        One transaction for the batch: if the mail server fails partway, the
        whole batch rolls back to unsent and is retried. Anything already
        accepted by the mail server may then be sent again (at least once).
        """
        with self.engine.begin() as conn:
            rows = conn.execute(_CLAIM, {"batch": self.batch}).mappings().all()
            signups = conn.execute(_CLAIM_SIGNUPS, {"batch": self.batch}).mappings().all()
            if rows and not signups:
                return 0
            with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as smtp:
                for row in rows:
                    self._send_one(conn, smtp, row)
                for signup in signups:
                    self._send_signup(conn, smtp, signup)
        return max(len(rows), len(signups))

    def xǁSenderǁsend_pending__mutmut_17(self) -> int:
        """Send one batch. Returns how many orders it handled.

        One transaction for the batch: if the mail server fails partway, the
        whole batch rolls back to unsent and is retried. Anything already
        accepted by the mail server may then be sent again (at least once).
        """
        with self.engine.begin() as conn:
            rows = conn.execute(_CLAIM, {"batch": self.batch}).mappings().all()
            signups = conn.execute(_CLAIM_SIGNUPS, {"batch": self.batch}).mappings().all()
            if not rows and signups:
                return 0
            with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as smtp:
                for row in rows:
                    self._send_one(conn, smtp, row)
                for signup in signups:
                    self._send_signup(conn, smtp, signup)
        return max(len(rows), len(signups))

    def xǁSenderǁsend_pending__mutmut_18(self) -> int:
        """Send one batch. Returns how many orders it handled.

        One transaction for the batch: if the mail server fails partway, the
        whole batch rolls back to unsent and is retried. Anything already
        accepted by the mail server may then be sent again (at least once).
        """
        with self.engine.begin() as conn:
            rows = conn.execute(_CLAIM, {"batch": self.batch}).mappings().all()
            signups = conn.execute(_CLAIM_SIGNUPS, {"batch": self.batch}).mappings().all()
            if not rows and not signups:
                return 1
            with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as smtp:
                for row in rows:
                    self._send_one(conn, smtp, row)
                for signup in signups:
                    self._send_signup(conn, smtp, signup)
        return max(len(rows), len(signups))

    def xǁSenderǁsend_pending__mutmut_19(self) -> int:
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
            with smtplib.SMTP(None, self.port, timeout=self.timeout) as smtp:
                for row in rows:
                    self._send_one(conn, smtp, row)
                for signup in signups:
                    self._send_signup(conn, smtp, signup)
        return max(len(rows), len(signups))

    def xǁSenderǁsend_pending__mutmut_20(self) -> int:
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
            with smtplib.SMTP(self.host, None, timeout=self.timeout) as smtp:
                for row in rows:
                    self._send_one(conn, smtp, row)
                for signup in signups:
                    self._send_signup(conn, smtp, signup)
        return max(len(rows), len(signups))

    def xǁSenderǁsend_pending__mutmut_21(self) -> int:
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
            with smtplib.SMTP(self.host, self.port, timeout=None) as smtp:
                for row in rows:
                    self._send_one(conn, smtp, row)
                for signup in signups:
                    self._send_signup(conn, smtp, signup)
        return max(len(rows), len(signups))

    def xǁSenderǁsend_pending__mutmut_22(self) -> int:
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
            with smtplib.SMTP(self.port, timeout=self.timeout) as smtp:
                for row in rows:
                    self._send_one(conn, smtp, row)
                for signup in signups:
                    self._send_signup(conn, smtp, signup)
        return max(len(rows), len(signups))

    def xǁSenderǁsend_pending__mutmut_23(self) -> int:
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
            with smtplib.SMTP(self.host, timeout=self.timeout) as smtp:
                for row in rows:
                    self._send_one(conn, smtp, row)
                for signup in signups:
                    self._send_signup(conn, smtp, signup)
        return max(len(rows), len(signups))

    def xǁSenderǁsend_pending__mutmut_24(self) -> int:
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
            with smtplib.SMTP(self.host, self.port, ) as smtp:
                for row in rows:
                    self._send_one(conn, smtp, row)
                for signup in signups:
                    self._send_signup(conn, smtp, signup)
        return max(len(rows), len(signups))

    def xǁSenderǁsend_pending__mutmut_25(self) -> int:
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
                    self._send_one(None, smtp, row)
                for signup in signups:
                    self._send_signup(conn, smtp, signup)
        return max(len(rows), len(signups))

    def xǁSenderǁsend_pending__mutmut_26(self) -> int:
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
                    self._send_one(conn, None, row)
                for signup in signups:
                    self._send_signup(conn, smtp, signup)
        return max(len(rows), len(signups))

    def xǁSenderǁsend_pending__mutmut_27(self) -> int:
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
                    self._send_one(conn, smtp, None)
                for signup in signups:
                    self._send_signup(conn, smtp, signup)
        return max(len(rows), len(signups))

    def xǁSenderǁsend_pending__mutmut_28(self) -> int:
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
                    self._send_one(smtp, row)
                for signup in signups:
                    self._send_signup(conn, smtp, signup)
        return max(len(rows), len(signups))

    def xǁSenderǁsend_pending__mutmut_29(self) -> int:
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
                    self._send_one(conn, row)
                for signup in signups:
                    self._send_signup(conn, smtp, signup)
        return max(len(rows), len(signups))

    def xǁSenderǁsend_pending__mutmut_30(self) -> int:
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
                    self._send_one(conn, smtp, )
                for signup in signups:
                    self._send_signup(conn, smtp, signup)
        return max(len(rows), len(signups))

    def xǁSenderǁsend_pending__mutmut_31(self) -> int:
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
                    self._send_signup(None, smtp, signup)
        return max(len(rows), len(signups))

    def xǁSenderǁsend_pending__mutmut_32(self) -> int:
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
                    self._send_signup(conn, None, signup)
        return max(len(rows), len(signups))

    def xǁSenderǁsend_pending__mutmut_33(self) -> int:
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
                    self._send_signup(conn, smtp, None)
        return max(len(rows), len(signups))

    def xǁSenderǁsend_pending__mutmut_34(self) -> int:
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
                    self._send_signup(smtp, signup)
        return max(len(rows), len(signups))

    def xǁSenderǁsend_pending__mutmut_35(self) -> int:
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
                    self._send_signup(conn, signup)
        return max(len(rows), len(signups))

    def xǁSenderǁsend_pending__mutmut_36(self) -> int:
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
                    self._send_signup(conn, smtp, )
        return max(len(rows), len(signups))

    def xǁSenderǁsend_pending__mutmut_37(self) -> int:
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
        return max(None, len(signups))

    def xǁSenderǁsend_pending__mutmut_38(self) -> int:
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
        return max(len(rows), None)

    def xǁSenderǁsend_pending__mutmut_39(self) -> int:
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
        return max(len(signups))

    def xǁSenderǁsend_pending__mutmut_40(self) -> int:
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
        return max(len(rows), )

    @_mutmut_mutated(mutants_xǁSenderǁ_send_signup__mutmut)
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

    def xǁSenderǁ_send_signup__mutmut_orig(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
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

    def xǁSenderǁ_send_signup__mutmut_1(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["XXtokenXX"] is None:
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

    def xǁSenderǁ_send_signup__mutmut_2(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["TOKEN"] is None:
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

    def xǁSenderǁ_send_signup__mutmut_3(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is not None:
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

    def xǁSenderǁ_send_signup__mutmut_4(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is None:
            smtp.send_message(None)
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

    def xǁSenderǁ_send_signup__mutmut_5(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is None:
            smtp.send_message(already_registered(None))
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

    def xǁSenderǁ_send_signup__mutmut_6(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is None:
            smtp.send_message(already_registered(row["XXemailXX"]))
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

    def xǁSenderǁ_send_signup__mutmut_7(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is None:
            smtp.send_message(already_registered(row["EMAIL"]))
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

    def xǁSenderǁ_send_signup__mutmut_8(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is None:
            smtp.send_message(already_registered(row["email"]))
            EMAILS_SENT.labels(None).inc()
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

    def xǁSenderǁ_send_signup__mutmut_9(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is None:
            smtp.send_message(already_registered(row["email"]))
            EMAILS_SENT.labels("XXalready_registeredXX").inc()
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

    def xǁSenderǁ_send_signup__mutmut_10(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is None:
            smtp.send_message(already_registered(row["email"]))
            EMAILS_SENT.labels("ALREADY_REGISTERED").inc()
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

    def xǁSenderǁ_send_signup__mutmut_11(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is None:
            smtp.send_message(already_registered(row["email"]))
            EMAILS_SENT.labels("already_registered").inc()
        else:
            link = None
            smtp.send_message(
                confirm_signup(row["email"], row["name"], link, row["token"], self.link_hours)
            )
            EMAILS_SENT.labels("confirm_signup").inc()
        # The full token leaves the database once it's in the email.
        conn.execute(
            text("UPDATE signups SET sent_at = now(), token = NULL WHERE id = :id"),
            {"id": row["id"]},
        )

    def xǁSenderǁ_send_signup__mutmut_12(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is None:
            smtp.send_message(already_registered(row["email"]))
            EMAILS_SENT.labels("already_registered").inc()
        else:
            link = self.confirm_url.replace(None, row["token"])
            smtp.send_message(
                confirm_signup(row["email"], row["name"], link, row["token"], self.link_hours)
            )
            EMAILS_SENT.labels("confirm_signup").inc()
        # The full token leaves the database once it's in the email.
        conn.execute(
            text("UPDATE signups SET sent_at = now(), token = NULL WHERE id = :id"),
            {"id": row["id"]},
        )

    def xǁSenderǁ_send_signup__mutmut_13(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is None:
            smtp.send_message(already_registered(row["email"]))
            EMAILS_SENT.labels("already_registered").inc()
        else:
            link = self.confirm_url.replace("{token}", None)
            smtp.send_message(
                confirm_signup(row["email"], row["name"], link, row["token"], self.link_hours)
            )
            EMAILS_SENT.labels("confirm_signup").inc()
        # The full token leaves the database once it's in the email.
        conn.execute(
            text("UPDATE signups SET sent_at = now(), token = NULL WHERE id = :id"),
            {"id": row["id"]},
        )

    def xǁSenderǁ_send_signup__mutmut_14(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is None:
            smtp.send_message(already_registered(row["email"]))
            EMAILS_SENT.labels("already_registered").inc()
        else:
            link = self.confirm_url.replace(row["token"])
            smtp.send_message(
                confirm_signup(row["email"], row["name"], link, row["token"], self.link_hours)
            )
            EMAILS_SENT.labels("confirm_signup").inc()
        # The full token leaves the database once it's in the email.
        conn.execute(
            text("UPDATE signups SET sent_at = now(), token = NULL WHERE id = :id"),
            {"id": row["id"]},
        )

    def xǁSenderǁ_send_signup__mutmut_15(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is None:
            smtp.send_message(already_registered(row["email"]))
            EMAILS_SENT.labels("already_registered").inc()
        else:
            link = self.confirm_url.replace("{token}", )
            smtp.send_message(
                confirm_signup(row["email"], row["name"], link, row["token"], self.link_hours)
            )
            EMAILS_SENT.labels("confirm_signup").inc()
        # The full token leaves the database once it's in the email.
        conn.execute(
            text("UPDATE signups SET sent_at = now(), token = NULL WHERE id = :id"),
            {"id": row["id"]},
        )

    def xǁSenderǁ_send_signup__mutmut_16(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is None:
            smtp.send_message(already_registered(row["email"]))
            EMAILS_SENT.labels("already_registered").inc()
        else:
            link = self.confirm_url.replace("XX{token}XX", row["token"])
            smtp.send_message(
                confirm_signup(row["email"], row["name"], link, row["token"], self.link_hours)
            )
            EMAILS_SENT.labels("confirm_signup").inc()
        # The full token leaves the database once it's in the email.
        conn.execute(
            text("UPDATE signups SET sent_at = now(), token = NULL WHERE id = :id"),
            {"id": row["id"]},
        )

    def xǁSenderǁ_send_signup__mutmut_17(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is None:
            smtp.send_message(already_registered(row["email"]))
            EMAILS_SENT.labels("already_registered").inc()
        else:
            link = self.confirm_url.replace("{TOKEN}", row["token"])
            smtp.send_message(
                confirm_signup(row["email"], row["name"], link, row["token"], self.link_hours)
            )
            EMAILS_SENT.labels("confirm_signup").inc()
        # The full token leaves the database once it's in the email.
        conn.execute(
            text("UPDATE signups SET sent_at = now(), token = NULL WHERE id = :id"),
            {"id": row["id"]},
        )

    def xǁSenderǁ_send_signup__mutmut_18(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is None:
            smtp.send_message(already_registered(row["email"]))
            EMAILS_SENT.labels("already_registered").inc()
        else:
            link = self.confirm_url.replace("{token}", row["XXtokenXX"])
            smtp.send_message(
                confirm_signup(row["email"], row["name"], link, row["token"], self.link_hours)
            )
            EMAILS_SENT.labels("confirm_signup").inc()
        # The full token leaves the database once it's in the email.
        conn.execute(
            text("UPDATE signups SET sent_at = now(), token = NULL WHERE id = :id"),
            {"id": row["id"]},
        )

    def xǁSenderǁ_send_signup__mutmut_19(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is None:
            smtp.send_message(already_registered(row["email"]))
            EMAILS_SENT.labels("already_registered").inc()
        else:
            link = self.confirm_url.replace("{token}", row["TOKEN"])
            smtp.send_message(
                confirm_signup(row["email"], row["name"], link, row["token"], self.link_hours)
            )
            EMAILS_SENT.labels("confirm_signup").inc()
        # The full token leaves the database once it's in the email.
        conn.execute(
            text("UPDATE signups SET sent_at = now(), token = NULL WHERE id = :id"),
            {"id": row["id"]},
        )

    def xǁSenderǁ_send_signup__mutmut_20(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is None:
            smtp.send_message(already_registered(row["email"]))
            EMAILS_SENT.labels("already_registered").inc()
        else:
            link = self.confirm_url.replace("{token}", row["token"])
            smtp.send_message(
                None
            )
            EMAILS_SENT.labels("confirm_signup").inc()
        # The full token leaves the database once it's in the email.
        conn.execute(
            text("UPDATE signups SET sent_at = now(), token = NULL WHERE id = :id"),
            {"id": row["id"]},
        )

    def xǁSenderǁ_send_signup__mutmut_21(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is None:
            smtp.send_message(already_registered(row["email"]))
            EMAILS_SENT.labels("already_registered").inc()
        else:
            link = self.confirm_url.replace("{token}", row["token"])
            smtp.send_message(
                confirm_signup(None, row["name"], link, row["token"], self.link_hours)
            )
            EMAILS_SENT.labels("confirm_signup").inc()
        # The full token leaves the database once it's in the email.
        conn.execute(
            text("UPDATE signups SET sent_at = now(), token = NULL WHERE id = :id"),
            {"id": row["id"]},
        )

    def xǁSenderǁ_send_signup__mutmut_22(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is None:
            smtp.send_message(already_registered(row["email"]))
            EMAILS_SENT.labels("already_registered").inc()
        else:
            link = self.confirm_url.replace("{token}", row["token"])
            smtp.send_message(
                confirm_signup(row["email"], None, link, row["token"], self.link_hours)
            )
            EMAILS_SENT.labels("confirm_signup").inc()
        # The full token leaves the database once it's in the email.
        conn.execute(
            text("UPDATE signups SET sent_at = now(), token = NULL WHERE id = :id"),
            {"id": row["id"]},
        )

    def xǁSenderǁ_send_signup__mutmut_23(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is None:
            smtp.send_message(already_registered(row["email"]))
            EMAILS_SENT.labels("already_registered").inc()
        else:
            link = self.confirm_url.replace("{token}", row["token"])
            smtp.send_message(
                confirm_signup(row["email"], row["name"], None, row["token"], self.link_hours)
            )
            EMAILS_SENT.labels("confirm_signup").inc()
        # The full token leaves the database once it's in the email.
        conn.execute(
            text("UPDATE signups SET sent_at = now(), token = NULL WHERE id = :id"),
            {"id": row["id"]},
        )

    def xǁSenderǁ_send_signup__mutmut_24(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is None:
            smtp.send_message(already_registered(row["email"]))
            EMAILS_SENT.labels("already_registered").inc()
        else:
            link = self.confirm_url.replace("{token}", row["token"])
            smtp.send_message(
                confirm_signup(row["email"], row["name"], link, None, self.link_hours)
            )
            EMAILS_SENT.labels("confirm_signup").inc()
        # The full token leaves the database once it's in the email.
        conn.execute(
            text("UPDATE signups SET sent_at = now(), token = NULL WHERE id = :id"),
            {"id": row["id"]},
        )

    def xǁSenderǁ_send_signup__mutmut_25(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is None:
            smtp.send_message(already_registered(row["email"]))
            EMAILS_SENT.labels("already_registered").inc()
        else:
            link = self.confirm_url.replace("{token}", row["token"])
            smtp.send_message(
                confirm_signup(row["email"], row["name"], link, row["token"], None)
            )
            EMAILS_SENT.labels("confirm_signup").inc()
        # The full token leaves the database once it's in the email.
        conn.execute(
            text("UPDATE signups SET sent_at = now(), token = NULL WHERE id = :id"),
            {"id": row["id"]},
        )

    def xǁSenderǁ_send_signup__mutmut_26(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is None:
            smtp.send_message(already_registered(row["email"]))
            EMAILS_SENT.labels("already_registered").inc()
        else:
            link = self.confirm_url.replace("{token}", row["token"])
            smtp.send_message(
                confirm_signup(row["name"], link, row["token"], self.link_hours)
            )
            EMAILS_SENT.labels("confirm_signup").inc()
        # The full token leaves the database once it's in the email.
        conn.execute(
            text("UPDATE signups SET sent_at = now(), token = NULL WHERE id = :id"),
            {"id": row["id"]},
        )

    def xǁSenderǁ_send_signup__mutmut_27(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is None:
            smtp.send_message(already_registered(row["email"]))
            EMAILS_SENT.labels("already_registered").inc()
        else:
            link = self.confirm_url.replace("{token}", row["token"])
            smtp.send_message(
                confirm_signup(row["email"], link, row["token"], self.link_hours)
            )
            EMAILS_SENT.labels("confirm_signup").inc()
        # The full token leaves the database once it's in the email.
        conn.execute(
            text("UPDATE signups SET sent_at = now(), token = NULL WHERE id = :id"),
            {"id": row["id"]},
        )

    def xǁSenderǁ_send_signup__mutmut_28(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is None:
            smtp.send_message(already_registered(row["email"]))
            EMAILS_SENT.labels("already_registered").inc()
        else:
            link = self.confirm_url.replace("{token}", row["token"])
            smtp.send_message(
                confirm_signup(row["email"], row["name"], row["token"], self.link_hours)
            )
            EMAILS_SENT.labels("confirm_signup").inc()
        # The full token leaves the database once it's in the email.
        conn.execute(
            text("UPDATE signups SET sent_at = now(), token = NULL WHERE id = :id"),
            {"id": row["id"]},
        )

    def xǁSenderǁ_send_signup__mutmut_29(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is None:
            smtp.send_message(already_registered(row["email"]))
            EMAILS_SENT.labels("already_registered").inc()
        else:
            link = self.confirm_url.replace("{token}", row["token"])
            smtp.send_message(
                confirm_signup(row["email"], row["name"], link, self.link_hours)
            )
            EMAILS_SENT.labels("confirm_signup").inc()
        # The full token leaves the database once it's in the email.
        conn.execute(
            text("UPDATE signups SET sent_at = now(), token = NULL WHERE id = :id"),
            {"id": row["id"]},
        )

    def xǁSenderǁ_send_signup__mutmut_30(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is None:
            smtp.send_message(already_registered(row["email"]))
            EMAILS_SENT.labels("already_registered").inc()
        else:
            link = self.confirm_url.replace("{token}", row["token"])
            smtp.send_message(
                confirm_signup(row["email"], row["name"], link, row["token"], )
            )
            EMAILS_SENT.labels("confirm_signup").inc()
        # The full token leaves the database once it's in the email.
        conn.execute(
            text("UPDATE signups SET sent_at = now(), token = NULL WHERE id = :id"),
            {"id": row["id"]},
        )

    def xǁSenderǁ_send_signup__mutmut_31(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is None:
            smtp.send_message(already_registered(row["email"]))
            EMAILS_SENT.labels("already_registered").inc()
        else:
            link = self.confirm_url.replace("{token}", row["token"])
            smtp.send_message(
                confirm_signup(row["XXemailXX"], row["name"], link, row["token"], self.link_hours)
            )
            EMAILS_SENT.labels("confirm_signup").inc()
        # The full token leaves the database once it's in the email.
        conn.execute(
            text("UPDATE signups SET sent_at = now(), token = NULL WHERE id = :id"),
            {"id": row["id"]},
        )

    def xǁSenderǁ_send_signup__mutmut_32(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is None:
            smtp.send_message(already_registered(row["email"]))
            EMAILS_SENT.labels("already_registered").inc()
        else:
            link = self.confirm_url.replace("{token}", row["token"])
            smtp.send_message(
                confirm_signup(row["EMAIL"], row["name"], link, row["token"], self.link_hours)
            )
            EMAILS_SENT.labels("confirm_signup").inc()
        # The full token leaves the database once it's in the email.
        conn.execute(
            text("UPDATE signups SET sent_at = now(), token = NULL WHERE id = :id"),
            {"id": row["id"]},
        )

    def xǁSenderǁ_send_signup__mutmut_33(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is None:
            smtp.send_message(already_registered(row["email"]))
            EMAILS_SENT.labels("already_registered").inc()
        else:
            link = self.confirm_url.replace("{token}", row["token"])
            smtp.send_message(
                confirm_signup(row["email"], row["XXnameXX"], link, row["token"], self.link_hours)
            )
            EMAILS_SENT.labels("confirm_signup").inc()
        # The full token leaves the database once it's in the email.
        conn.execute(
            text("UPDATE signups SET sent_at = now(), token = NULL WHERE id = :id"),
            {"id": row["id"]},
        )

    def xǁSenderǁ_send_signup__mutmut_34(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is None:
            smtp.send_message(already_registered(row["email"]))
            EMAILS_SENT.labels("already_registered").inc()
        else:
            link = self.confirm_url.replace("{token}", row["token"])
            smtp.send_message(
                confirm_signup(row["email"], row["NAME"], link, row["token"], self.link_hours)
            )
            EMAILS_SENT.labels("confirm_signup").inc()
        # The full token leaves the database once it's in the email.
        conn.execute(
            text("UPDATE signups SET sent_at = now(), token = NULL WHERE id = :id"),
            {"id": row["id"]},
        )

    def xǁSenderǁ_send_signup__mutmut_35(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is None:
            smtp.send_message(already_registered(row["email"]))
            EMAILS_SENT.labels("already_registered").inc()
        else:
            link = self.confirm_url.replace("{token}", row["token"])
            smtp.send_message(
                confirm_signup(row["email"], row["name"], link, row["XXtokenXX"], self.link_hours)
            )
            EMAILS_SENT.labels("confirm_signup").inc()
        # The full token leaves the database once it's in the email.
        conn.execute(
            text("UPDATE signups SET sent_at = now(), token = NULL WHERE id = :id"),
            {"id": row["id"]},
        )

    def xǁSenderǁ_send_signup__mutmut_36(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is None:
            smtp.send_message(already_registered(row["email"]))
            EMAILS_SENT.labels("already_registered").inc()
        else:
            link = self.confirm_url.replace("{token}", row["token"])
            smtp.send_message(
                confirm_signup(row["email"], row["name"], link, row["TOKEN"], self.link_hours)
            )
            EMAILS_SENT.labels("confirm_signup").inc()
        # The full token leaves the database once it's in the email.
        conn.execute(
            text("UPDATE signups SET sent_at = now(), token = NULL WHERE id = :id"),
            {"id": row["id"]},
        )

    def xǁSenderǁ_send_signup__mutmut_37(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is None:
            smtp.send_message(already_registered(row["email"]))
            EMAILS_SENT.labels("already_registered").inc()
        else:
            link = self.confirm_url.replace("{token}", row["token"])
            smtp.send_message(
                confirm_signup(row["email"], row["name"], link, row["token"], self.link_hours)
            )
            EMAILS_SENT.labels(None).inc()
        # The full token leaves the database once it's in the email.
        conn.execute(
            text("UPDATE signups SET sent_at = now(), token = NULL WHERE id = :id"),
            {"id": row["id"]},
        )

    def xǁSenderǁ_send_signup__mutmut_38(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is None:
            smtp.send_message(already_registered(row["email"]))
            EMAILS_SENT.labels("already_registered").inc()
        else:
            link = self.confirm_url.replace("{token}", row["token"])
            smtp.send_message(
                confirm_signup(row["email"], row["name"], link, row["token"], self.link_hours)
            )
            EMAILS_SENT.labels("XXconfirm_signupXX").inc()
        # The full token leaves the database once it's in the email.
        conn.execute(
            text("UPDATE signups SET sent_at = now(), token = NULL WHERE id = :id"),
            {"id": row["id"]},
        )

    def xǁSenderǁ_send_signup__mutmut_39(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        if row["token"] is None:
            smtp.send_message(already_registered(row["email"]))
            EMAILS_SENT.labels("already_registered").inc()
        else:
            link = self.confirm_url.replace("{token}", row["token"])
            smtp.send_message(
                confirm_signup(row["email"], row["name"], link, row["token"], self.link_hours)
            )
            EMAILS_SENT.labels("CONFIRM_SIGNUP").inc()
        # The full token leaves the database once it's in the email.
        conn.execute(
            text("UPDATE signups SET sent_at = now(), token = NULL WHERE id = :id"),
            {"id": row["id"]},
        )

    def xǁSenderǁ_send_signup__mutmut_40(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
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
            None,
            {"id": row["id"]},
        )

    def xǁSenderǁ_send_signup__mutmut_41(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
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
            None,
        )

    def xǁSenderǁ_send_signup__mutmut_42(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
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
            {"id": row["id"]},
        )

    def xǁSenderǁ_send_signup__mutmut_43(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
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
            )

    def xǁSenderǁ_send_signup__mutmut_44(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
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
            text(None),
            {"id": row["id"]},
        )

    def xǁSenderǁ_send_signup__mutmut_45(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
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
            text("XXUPDATE signups SET sent_at = now(), token = NULL WHERE id = :idXX"),
            {"id": row["id"]},
        )

    def xǁSenderǁ_send_signup__mutmut_46(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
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
            text("update signups set sent_at = now(), token = null where id = :id"),
            {"id": row["id"]},
        )

    def xǁSenderǁ_send_signup__mutmut_47(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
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
            text("UPDATE SIGNUPS SET SENT_AT = NOW(), TOKEN = NULL WHERE ID = :ID"),
            {"id": row["id"]},
        )

    def xǁSenderǁ_send_signup__mutmut_48(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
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
            {"XXidXX": row["id"]},
        )

    def xǁSenderǁ_send_signup__mutmut_49(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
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
            {"ID": row["id"]},
        )

    def xǁSenderǁ_send_signup__mutmut_50(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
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
            {"id": row["XXidXX"]},
        )

    def xǁSenderǁ_send_signup__mutmut_51(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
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
            {"id": row["ID"]},
        )

    @_mutmut_mutated(mutants_xǁSenderǁ_send_one__mutmut)
    def _send_one(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_orig(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_1(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = None
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_2(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["XXemailXX"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_3(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["EMAIL"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_4(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["XXreceipt_sent_atXX"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_5(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["RECEIPT_SENT_AT"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_6(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is not None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_7(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = None
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_8(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(None, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_9(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, None).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_10(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute({"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_11(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, ).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_12(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"XXorderXX": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_13(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"ORDER": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_14(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["XXidXX"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_15(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["ID"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_16(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = None
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_17(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_18(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = ""
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_19(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = None
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_20(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) + CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_21(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(None) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_22(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    None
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

    def xǁSenderǁ_send_one__mutmut_23(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        None,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_24(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        None,
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_25(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        None,
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_26(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        None,
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_27(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        None,
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_28(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        None,
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_29(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        None,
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

    def xǁSenderǁ_send_one__mutmut_30(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_31(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_32(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_33(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_34(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_35(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_36(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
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

    def xǁSenderǁ_send_one__mutmut_37(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["XXreferenceXX"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_38(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["REFERENCE"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_39(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(None, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_40(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, None) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_41(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_42(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, ) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_43(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["XXdiscount_centsXX"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_44(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["DISCOUNT_CENTS"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_45(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["XXpromo_codeXX"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_46(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["PROMO_CODE"],
                        row["total_cents"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_47(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["XXtotal_centsXX"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_48(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["TOTAL_CENTS"],
                        cancel_by,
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

    def xǁSenderǁ_send_one__mutmut_49(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
                    )
                )
                EMAILS_SENT.labels(None).inc()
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

    def xǁSenderǁ_send_one__mutmut_50(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
                    )
                )
                EMAILS_SENT.labels("XXreceiptXX").inc()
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

    def xǁSenderǁ_send_one__mutmut_51(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
                    )
                )
                EMAILS_SENT.labels("RECEIPT").inc()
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

    def xǁSenderǁ_send_one__mutmut_52(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
                    )
                )
                EMAILS_SENT.labels("receipt").inc()
            # Marked even with no address on file, so the row leaves the outbox.
            conn.execute(
                None, {"id": row["id"]}
            )
        if row["cancelled_at"] is not None:
            if to:
                smtp.send_message(cancellation(to, row["reference"], row["refund_cents"]))
                EMAILS_SENT.labels("cancellation").inc()
            conn.execute(
                text("UPDATE orders SET cancellation_sent_at = now() WHERE id = :id"),
                {"id": row["id"]},
            )

    def xǁSenderǁ_send_one__mutmut_53(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
                    )
                )
                EMAILS_SENT.labels("receipt").inc()
            # Marked even with no address on file, so the row leaves the outbox.
            conn.execute(
                text("UPDATE orders SET receipt_sent_at = now() WHERE id = :id"), None
            )
        if row["cancelled_at"] is not None:
            if to:
                smtp.send_message(cancellation(to, row["reference"], row["refund_cents"]))
                EMAILS_SENT.labels("cancellation").inc()
            conn.execute(
                text("UPDATE orders SET cancellation_sent_at = now() WHERE id = :id"),
                {"id": row["id"]},
            )

    def xǁSenderǁ_send_one__mutmut_54(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
                    )
                )
                EMAILS_SENT.labels("receipt").inc()
            # Marked even with no address on file, so the row leaves the outbox.
            conn.execute(
                {"id": row["id"]}
            )
        if row["cancelled_at"] is not None:
            if to:
                smtp.send_message(cancellation(to, row["reference"], row["refund_cents"]))
                EMAILS_SENT.labels("cancellation").inc()
            conn.execute(
                text("UPDATE orders SET cancellation_sent_at = now() WHERE id = :id"),
                {"id": row["id"]},
            )

    def xǁSenderǁ_send_one__mutmut_55(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
                    )
                )
                EMAILS_SENT.labels("receipt").inc()
            # Marked even with no address on file, so the row leaves the outbox.
            conn.execute(
                text("UPDATE orders SET receipt_sent_at = now() WHERE id = :id"), )
        if row["cancelled_at"] is not None:
            if to:
                smtp.send_message(cancellation(to, row["reference"], row["refund_cents"]))
                EMAILS_SENT.labels("cancellation").inc()
            conn.execute(
                text("UPDATE orders SET cancellation_sent_at = now() WHERE id = :id"),
                {"id": row["id"]},
            )

    def xǁSenderǁ_send_one__mutmut_56(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
                    )
                )
                EMAILS_SENT.labels("receipt").inc()
            # Marked even with no address on file, so the row leaves the outbox.
            conn.execute(
                text(None), {"id": row["id"]}
            )
        if row["cancelled_at"] is not None:
            if to:
                smtp.send_message(cancellation(to, row["reference"], row["refund_cents"]))
                EMAILS_SENT.labels("cancellation").inc()
            conn.execute(
                text("UPDATE orders SET cancellation_sent_at = now() WHERE id = :id"),
                {"id": row["id"]},
            )

    def xǁSenderǁ_send_one__mutmut_57(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
                    )
                )
                EMAILS_SENT.labels("receipt").inc()
            # Marked even with no address on file, so the row leaves the outbox.
            conn.execute(
                text("XXUPDATE orders SET receipt_sent_at = now() WHERE id = :idXX"), {"id": row["id"]}
            )
        if row["cancelled_at"] is not None:
            if to:
                smtp.send_message(cancellation(to, row["reference"], row["refund_cents"]))
                EMAILS_SENT.labels("cancellation").inc()
            conn.execute(
                text("UPDATE orders SET cancellation_sent_at = now() WHERE id = :id"),
                {"id": row["id"]},
            )

    def xǁSenderǁ_send_one__mutmut_58(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
                    )
                )
                EMAILS_SENT.labels("receipt").inc()
            # Marked even with no address on file, so the row leaves the outbox.
            conn.execute(
                text("update orders set receipt_sent_at = now() where id = :id"), {"id": row["id"]}
            )
        if row["cancelled_at"] is not None:
            if to:
                smtp.send_message(cancellation(to, row["reference"], row["refund_cents"]))
                EMAILS_SENT.labels("cancellation").inc()
            conn.execute(
                text("UPDATE orders SET cancellation_sent_at = now() WHERE id = :id"),
                {"id": row["id"]},
            )

    def xǁSenderǁ_send_one__mutmut_59(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
                    )
                )
                EMAILS_SENT.labels("receipt").inc()
            # Marked even with no address on file, so the row leaves the outbox.
            conn.execute(
                text("UPDATE ORDERS SET RECEIPT_SENT_AT = NOW() WHERE ID = :ID"), {"id": row["id"]}
            )
        if row["cancelled_at"] is not None:
            if to:
                smtp.send_message(cancellation(to, row["reference"], row["refund_cents"]))
                EMAILS_SENT.labels("cancellation").inc()
            conn.execute(
                text("UPDATE orders SET cancellation_sent_at = now() WHERE id = :id"),
                {"id": row["id"]},
            )

    def xǁSenderǁ_send_one__mutmut_60(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
                    )
                )
                EMAILS_SENT.labels("receipt").inc()
            # Marked even with no address on file, so the row leaves the outbox.
            conn.execute(
                text("UPDATE orders SET receipt_sent_at = now() WHERE id = :id"), {"XXidXX": row["id"]}
            )
        if row["cancelled_at"] is not None:
            if to:
                smtp.send_message(cancellation(to, row["reference"], row["refund_cents"]))
                EMAILS_SENT.labels("cancellation").inc()
            conn.execute(
                text("UPDATE orders SET cancellation_sent_at = now() WHERE id = :id"),
                {"id": row["id"]},
            )

    def xǁSenderǁ_send_one__mutmut_61(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
                    )
                )
                EMAILS_SENT.labels("receipt").inc()
            # Marked even with no address on file, so the row leaves the outbox.
            conn.execute(
                text("UPDATE orders SET receipt_sent_at = now() WHERE id = :id"), {"ID": row["id"]}
            )
        if row["cancelled_at"] is not None:
            if to:
                smtp.send_message(cancellation(to, row["reference"], row["refund_cents"]))
                EMAILS_SENT.labels("cancellation").inc()
            conn.execute(
                text("UPDATE orders SET cancellation_sent_at = now() WHERE id = :id"),
                {"id": row["id"]},
            )

    def xǁSenderǁ_send_one__mutmut_62(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
                    )
                )
                EMAILS_SENT.labels("receipt").inc()
            # Marked even with no address on file, so the row leaves the outbox.
            conn.execute(
                text("UPDATE orders SET receipt_sent_at = now() WHERE id = :id"), {"id": row["XXidXX"]}
            )
        if row["cancelled_at"] is not None:
            if to:
                smtp.send_message(cancellation(to, row["reference"], row["refund_cents"]))
                EMAILS_SENT.labels("cancellation").inc()
            conn.execute(
                text("UPDATE orders SET cancellation_sent_at = now() WHERE id = :id"),
                {"id": row["id"]},
            )

    def xǁSenderǁ_send_one__mutmut_63(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
                    )
                )
                EMAILS_SENT.labels("receipt").inc()
            # Marked even with no address on file, so the row leaves the outbox.
            conn.execute(
                text("UPDATE orders SET receipt_sent_at = now() WHERE id = :id"), {"id": row["ID"]}
            )
        if row["cancelled_at"] is not None:
            if to:
                smtp.send_message(cancellation(to, row["reference"], row["refund_cents"]))
                EMAILS_SENT.labels("cancellation").inc()
            conn.execute(
                text("UPDATE orders SET cancellation_sent_at = now() WHERE id = :id"),
                {"id": row["id"]},
            )

    def xǁSenderǁ_send_one__mutmut_64(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
                    )
                )
                EMAILS_SENT.labels("receipt").inc()
            # Marked even with no address on file, so the row leaves the outbox.
            conn.execute(
                text("UPDATE orders SET receipt_sent_at = now() WHERE id = :id"), {"id": row["id"]}
            )
        if row["XXcancelled_atXX"] is not None:
            if to:
                smtp.send_message(cancellation(to, row["reference"], row["refund_cents"]))
                EMAILS_SENT.labels("cancellation").inc()
            conn.execute(
                text("UPDATE orders SET cancellation_sent_at = now() WHERE id = :id"),
                {"id": row["id"]},
            )

    def xǁSenderǁ_send_one__mutmut_65(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
                    )
                )
                EMAILS_SENT.labels("receipt").inc()
            # Marked even with no address on file, so the row leaves the outbox.
            conn.execute(
                text("UPDATE orders SET receipt_sent_at = now() WHERE id = :id"), {"id": row["id"]}
            )
        if row["CANCELLED_AT"] is not None:
            if to:
                smtp.send_message(cancellation(to, row["reference"], row["refund_cents"]))
                EMAILS_SENT.labels("cancellation").inc()
            conn.execute(
                text("UPDATE orders SET cancellation_sent_at = now() WHERE id = :id"),
                {"id": row["id"]},
            )

    def xǁSenderǁ_send_one__mutmut_66(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
                    )
                )
                EMAILS_SENT.labels("receipt").inc()
            # Marked even with no address on file, so the row leaves the outbox.
            conn.execute(
                text("UPDATE orders SET receipt_sent_at = now() WHERE id = :id"), {"id": row["id"]}
            )
        if row["cancelled_at"] is None:
            if to:
                smtp.send_message(cancellation(to, row["reference"], row["refund_cents"]))
                EMAILS_SENT.labels("cancellation").inc()
            conn.execute(
                text("UPDATE orders SET cancellation_sent_at = now() WHERE id = :id"),
                {"id": row["id"]},
            )

    def xǁSenderǁ_send_one__mutmut_67(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
                    )
                )
                EMAILS_SENT.labels("receipt").inc()
            # Marked even with no address on file, so the row leaves the outbox.
            conn.execute(
                text("UPDATE orders SET receipt_sent_at = now() WHERE id = :id"), {"id": row["id"]}
            )
        if row["cancelled_at"] is not None:
            if to:
                smtp.send_message(None)
                EMAILS_SENT.labels("cancellation").inc()
            conn.execute(
                text("UPDATE orders SET cancellation_sent_at = now() WHERE id = :id"),
                {"id": row["id"]},
            )

    def xǁSenderǁ_send_one__mutmut_68(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
                    )
                )
                EMAILS_SENT.labels("receipt").inc()
            # Marked even with no address on file, so the row leaves the outbox.
            conn.execute(
                text("UPDATE orders SET receipt_sent_at = now() WHERE id = :id"), {"id": row["id"]}
            )
        if row["cancelled_at"] is not None:
            if to:
                smtp.send_message(cancellation(None, row["reference"], row["refund_cents"]))
                EMAILS_SENT.labels("cancellation").inc()
            conn.execute(
                text("UPDATE orders SET cancellation_sent_at = now() WHERE id = :id"),
                {"id": row["id"]},
            )

    def xǁSenderǁ_send_one__mutmut_69(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
                    )
                )
                EMAILS_SENT.labels("receipt").inc()
            # Marked even with no address on file, so the row leaves the outbox.
            conn.execute(
                text("UPDATE orders SET receipt_sent_at = now() WHERE id = :id"), {"id": row["id"]}
            )
        if row["cancelled_at"] is not None:
            if to:
                smtp.send_message(cancellation(to, None, row["refund_cents"]))
                EMAILS_SENT.labels("cancellation").inc()
            conn.execute(
                text("UPDATE orders SET cancellation_sent_at = now() WHERE id = :id"),
                {"id": row["id"]},
            )

    def xǁSenderǁ_send_one__mutmut_70(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
                    )
                )
                EMAILS_SENT.labels("receipt").inc()
            # Marked even with no address on file, so the row leaves the outbox.
            conn.execute(
                text("UPDATE orders SET receipt_sent_at = now() WHERE id = :id"), {"id": row["id"]}
            )
        if row["cancelled_at"] is not None:
            if to:
                smtp.send_message(cancellation(to, row["reference"], None))
                EMAILS_SENT.labels("cancellation").inc()
            conn.execute(
                text("UPDATE orders SET cancellation_sent_at = now() WHERE id = :id"),
                {"id": row["id"]},
            )

    def xǁSenderǁ_send_one__mutmut_71(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
                    )
                )
                EMAILS_SENT.labels("receipt").inc()
            # Marked even with no address on file, so the row leaves the outbox.
            conn.execute(
                text("UPDATE orders SET receipt_sent_at = now() WHERE id = :id"), {"id": row["id"]}
            )
        if row["cancelled_at"] is not None:
            if to:
                smtp.send_message(cancellation(row["reference"], row["refund_cents"]))
                EMAILS_SENT.labels("cancellation").inc()
            conn.execute(
                text("UPDATE orders SET cancellation_sent_at = now() WHERE id = :id"),
                {"id": row["id"]},
            )

    def xǁSenderǁ_send_one__mutmut_72(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
                    )
                )
                EMAILS_SENT.labels("receipt").inc()
            # Marked even with no address on file, so the row leaves the outbox.
            conn.execute(
                text("UPDATE orders SET receipt_sent_at = now() WHERE id = :id"), {"id": row["id"]}
            )
        if row["cancelled_at"] is not None:
            if to:
                smtp.send_message(cancellation(to, row["refund_cents"]))
                EMAILS_SENT.labels("cancellation").inc()
            conn.execute(
                text("UPDATE orders SET cancellation_sent_at = now() WHERE id = :id"),
                {"id": row["id"]},
            )

    def xǁSenderǁ_send_one__mutmut_73(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
                    )
                )
                EMAILS_SENT.labels("receipt").inc()
            # Marked even with no address on file, so the row leaves the outbox.
            conn.execute(
                text("UPDATE orders SET receipt_sent_at = now() WHERE id = :id"), {"id": row["id"]}
            )
        if row["cancelled_at"] is not None:
            if to:
                smtp.send_message(cancellation(to, row["reference"], ))
                EMAILS_SENT.labels("cancellation").inc()
            conn.execute(
                text("UPDATE orders SET cancellation_sent_at = now() WHERE id = :id"),
                {"id": row["id"]},
            )

    def xǁSenderǁ_send_one__mutmut_74(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
                    )
                )
                EMAILS_SENT.labels("receipt").inc()
            # Marked even with no address on file, so the row leaves the outbox.
            conn.execute(
                text("UPDATE orders SET receipt_sent_at = now() WHERE id = :id"), {"id": row["id"]}
            )
        if row["cancelled_at"] is not None:
            if to:
                smtp.send_message(cancellation(to, row["XXreferenceXX"], row["refund_cents"]))
                EMAILS_SENT.labels("cancellation").inc()
            conn.execute(
                text("UPDATE orders SET cancellation_sent_at = now() WHERE id = :id"),
                {"id": row["id"]},
            )

    def xǁSenderǁ_send_one__mutmut_75(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
                    )
                )
                EMAILS_SENT.labels("receipt").inc()
            # Marked even with no address on file, so the row leaves the outbox.
            conn.execute(
                text("UPDATE orders SET receipt_sent_at = now() WHERE id = :id"), {"id": row["id"]}
            )
        if row["cancelled_at"] is not None:
            if to:
                smtp.send_message(cancellation(to, row["REFERENCE"], row["refund_cents"]))
                EMAILS_SENT.labels("cancellation").inc()
            conn.execute(
                text("UPDATE orders SET cancellation_sent_at = now() WHERE id = :id"),
                {"id": row["id"]},
            )

    def xǁSenderǁ_send_one__mutmut_76(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
                    )
                )
                EMAILS_SENT.labels("receipt").inc()
            # Marked even with no address on file, so the row leaves the outbox.
            conn.execute(
                text("UPDATE orders SET receipt_sent_at = now() WHERE id = :id"), {"id": row["id"]}
            )
        if row["cancelled_at"] is not None:
            if to:
                smtp.send_message(cancellation(to, row["reference"], row["XXrefund_centsXX"]))
                EMAILS_SENT.labels("cancellation").inc()
            conn.execute(
                text("UPDATE orders SET cancellation_sent_at = now() WHERE id = :id"),
                {"id": row["id"]},
            )

    def xǁSenderǁ_send_one__mutmut_77(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
                    )
                )
                EMAILS_SENT.labels("receipt").inc()
            # Marked even with no address on file, so the row leaves the outbox.
            conn.execute(
                text("UPDATE orders SET receipt_sent_at = now() WHERE id = :id"), {"id": row["id"]}
            )
        if row["cancelled_at"] is not None:
            if to:
                smtp.send_message(cancellation(to, row["reference"], row["REFUND_CENTS"]))
                EMAILS_SENT.labels("cancellation").inc()
            conn.execute(
                text("UPDATE orders SET cancellation_sent_at = now() WHERE id = :id"),
                {"id": row["id"]},
            )

    def xǁSenderǁ_send_one__mutmut_78(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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
                EMAILS_SENT.labels(None).inc()
            conn.execute(
                text("UPDATE orders SET cancellation_sent_at = now() WHERE id = :id"),
                {"id": row["id"]},
            )

    def xǁSenderǁ_send_one__mutmut_79(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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
                EMAILS_SENT.labels("XXcancellationXX").inc()
            conn.execute(
                text("UPDATE orders SET cancellation_sent_at = now() WHERE id = :id"),
                {"id": row["id"]},
            )

    def xǁSenderǁ_send_one__mutmut_80(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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
                EMAILS_SENT.labels("CANCELLATION").inc()
            conn.execute(
                text("UPDATE orders SET cancellation_sent_at = now() WHERE id = :id"),
                {"id": row["id"]},
            )

    def xǁSenderǁ_send_one__mutmut_81(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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
                None,
                {"id": row["id"]},
            )

    def xǁSenderǁ_send_one__mutmut_82(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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
                None,
            )

    def xǁSenderǁ_send_one__mutmut_83(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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
                {"id": row["id"]},
            )

    def xǁSenderǁ_send_one__mutmut_84(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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
                )

    def xǁSenderǁ_send_one__mutmut_85(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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
                text(None),
                {"id": row["id"]},
            )

    def xǁSenderǁ_send_one__mutmut_86(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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
                text("XXUPDATE orders SET cancellation_sent_at = now() WHERE id = :idXX"),
                {"id": row["id"]},
            )

    def xǁSenderǁ_send_one__mutmut_87(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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
                text("update orders set cancellation_sent_at = now() where id = :id"),
                {"id": row["id"]},
            )

    def xǁSenderǁ_send_one__mutmut_88(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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
                text("UPDATE ORDERS SET CANCELLATION_SENT_AT = NOW() WHERE ID = :ID"),
                {"id": row["id"]},
            )

    def xǁSenderǁ_send_one__mutmut_89(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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
                {"XXidXX": row["id"]},
            )

    def xǁSenderǁ_send_one__mutmut_90(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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
                {"ID": row["id"]},
            )

    def xǁSenderǁ_send_one__mutmut_91(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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
                {"id": row["XXidXX"]},
            )

    def xǁSenderǁ_send_one__mutmut_92(self, conn, smtp: smtplib.SMTP, row) -> None:  # type: ignore[no-untyped-def]
        to = row["email"]
        if row["receipt_sent_at"] is None:
            if to:
                lines = conn.execute(_LINES, {"order": row["id"]}).all()
                starts = [line.starts_at for line in lines if line.starts_at is not None]
                cancel_by = None
                if starts:
                    cancel_by = min(starts) - CANCEL_WINDOW
                smtp.send_message(
                    receipt(
                        to,
                        row["reference"],
                        [Line(line.text, line.cents) for line in lines],
                        row["discount_cents"],
                        row["promo_code"],
                        row["total_cents"],
                        cancel_by,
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
                {"id": row["ID"]},
            )

mutants_xǁSenderǁ__init____mutmut['_mutmut_orig'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ__init____mutmut_orig') # type: ignore # mutmut generated
mutants_xǁSenderǁ__init____mutmut['xǁSenderǁ__init____mutmut_1'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ__init____mutmut_1') # type: ignore # mutmut generated
mutants_xǁSenderǁ__init____mutmut['xǁSenderǁ__init____mutmut_2'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ__init____mutmut_2') # type: ignore # mutmut generated
mutants_xǁSenderǁ__init____mutmut['xǁSenderǁ__init____mutmut_3'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ__init____mutmut_3') # type: ignore # mutmut generated
mutants_xǁSenderǁ__init____mutmut['xǁSenderǁ__init____mutmut_4'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ__init____mutmut_4') # type: ignore # mutmut generated
mutants_xǁSenderǁ__init____mutmut['xǁSenderǁ__init____mutmut_5'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ__init____mutmut_5') # type: ignore # mutmut generated
mutants_xǁSenderǁ__init____mutmut['xǁSenderǁ__init____mutmut_6'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ__init____mutmut_6') # type: ignore # mutmut generated
mutants_xǁSenderǁ__init____mutmut['xǁSenderǁ__init____mutmut_7'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ__init____mutmut_7') # type: ignore # mutmut generated
mutants_xǁSenderǁ__init____mutmut['xǁSenderǁ__init____mutmut_8'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ__init____mutmut_8') # type: ignore # mutmut generated
mutants_xǁSenderǁ__init____mutmut['xǁSenderǁ__init____mutmut_9'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ__init____mutmut_9') # type: ignore # mutmut generated
mutants_xǁSenderǁ__init____mutmut['xǁSenderǁ__init____mutmut_10'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ__init____mutmut_10') # type: ignore # mutmut generated
mutants_xǁSenderǁ__init____mutmut['xǁSenderǁ__init____mutmut_11'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ__init____mutmut_11') # type: ignore # mutmut generated
mutants_xǁSenderǁ__init____mutmut['xǁSenderǁ__init____mutmut_12'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ__init____mutmut_12') # type: ignore # mutmut generated
mutants_xǁSenderǁ__init____mutmut['xǁSenderǁ__init____mutmut_13'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ__init____mutmut_13') # type: ignore # mutmut generated
mutants_xǁSenderǁ__init____mutmut['xǁSenderǁ__init____mutmut_14'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ__init____mutmut_14') # type: ignore # mutmut generated
mutants_xǁSenderǁ__init____mutmut['xǁSenderǁ__init____mutmut_15'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ__init____mutmut_15') # type: ignore # mutmut generated
mutants_xǁSenderǁ__init____mutmut['xǁSenderǁ__init____mutmut_16'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ__init____mutmut_16') # type: ignore # mutmut generated

mutants_xǁSenderǁstart__mutmut['_mutmut_orig'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁstart__mutmut_orig') # type: ignore # mutmut generated
mutants_xǁSenderǁstart__mutmut['xǁSenderǁstart__mutmut_1'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁstart__mutmut_1') # type: ignore # mutmut generated
mutants_xǁSenderǁstart__mutmut['xǁSenderǁstart__mutmut_2'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁstart__mutmut_2') # type: ignore # mutmut generated
mutants_xǁSenderǁstart__mutmut['xǁSenderǁstart__mutmut_3'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁstart__mutmut_3') # type: ignore # mutmut generated
mutants_xǁSenderǁstart__mutmut['xǁSenderǁstart__mutmut_4'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁstart__mutmut_4') # type: ignore # mutmut generated
mutants_xǁSenderǁstart__mutmut['xǁSenderǁstart__mutmut_5'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁstart__mutmut_5') # type: ignore # mutmut generated
mutants_xǁSenderǁstart__mutmut['xǁSenderǁstart__mutmut_6'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁstart__mutmut_6') # type: ignore # mutmut generated
mutants_xǁSenderǁstart__mutmut['xǁSenderǁstart__mutmut_7'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁstart__mutmut_7') # type: ignore # mutmut generated
mutants_xǁSenderǁstart__mutmut['xǁSenderǁstart__mutmut_8'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁstart__mutmut_8') # type: ignore # mutmut generated
mutants_xǁSenderǁstart__mutmut['xǁSenderǁstart__mutmut_9'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁstart__mutmut_9') # type: ignore # mutmut generated
mutants_xǁSenderǁstart__mutmut['xǁSenderǁstart__mutmut_10'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁstart__mutmut_10') # type: ignore # mutmut generated

mutants_xǁSenderǁstop__mutmut['_mutmut_orig'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁstop__mutmut_orig') # type: ignore # mutmut generated
mutants_xǁSenderǁstop__mutmut['xǁSenderǁstop__mutmut_1'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁstop__mutmut_1') # type: ignore # mutmut generated
mutants_xǁSenderǁstop__mutmut['xǁSenderǁstop__mutmut_2'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁstop__mutmut_2') # type: ignore # mutmut generated
mutants_xǁSenderǁstop__mutmut['xǁSenderǁstop__mutmut_3'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁstop__mutmut_3') # type: ignore # mutmut generated

mutants_xǁSenderǁ_run__mutmut['_mutmut_orig'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_run__mutmut_orig') # type: ignore # mutmut generated
mutants_xǁSenderǁ_run__mutmut['xǁSenderǁ_run__mutmut_1'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_run__mutmut_1') # type: ignore # mutmut generated
mutants_xǁSenderǁ_run__mutmut['xǁSenderǁ_run__mutmut_2'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_run__mutmut_2') # type: ignore # mutmut generated
mutants_xǁSenderǁ_run__mutmut['xǁSenderǁ_run__mutmut_3'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_run__mutmut_3') # type: ignore # mutmut generated
mutants_xǁSenderǁ_run__mutmut['xǁSenderǁ_run__mutmut_4'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_run__mutmut_4') # type: ignore # mutmut generated
mutants_xǁSenderǁ_run__mutmut['xǁSenderǁ_run__mutmut_5'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_run__mutmut_5') # type: ignore # mutmut generated
mutants_xǁSenderǁ_run__mutmut['xǁSenderǁ_run__mutmut_6'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_run__mutmut_6') # type: ignore # mutmut generated
mutants_xǁSenderǁ_run__mutmut['xǁSenderǁ_run__mutmut_7'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_run__mutmut_7') # type: ignore # mutmut generated
mutants_xǁSenderǁ_run__mutmut['xǁSenderǁ_run__mutmut_8'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_run__mutmut_8') # type: ignore # mutmut generated
mutants_xǁSenderǁ_run__mutmut['xǁSenderǁ_run__mutmut_9'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_run__mutmut_9') # type: ignore # mutmut generated
mutants_xǁSenderǁ_run__mutmut['xǁSenderǁ_run__mutmut_10'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_run__mutmut_10') # type: ignore # mutmut generated
mutants_xǁSenderǁ_run__mutmut['xǁSenderǁ_run__mutmut_11'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_run__mutmut_11') # type: ignore # mutmut generated
mutants_xǁSenderǁ_run__mutmut['xǁSenderǁ_run__mutmut_12'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_run__mutmut_12') # type: ignore # mutmut generated
mutants_xǁSenderǁ_run__mutmut['xǁSenderǁ_run__mutmut_13'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_run__mutmut_13') # type: ignore # mutmut generated

mutants_xǁSenderǁsend_pending__mutmut['_mutmut_orig'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_orig') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_1'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_1') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_2'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_2') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_3'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_3') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_4'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_4') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_5'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_5') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_6'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_6') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_7'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_7') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_8'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_8') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_9'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_9') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_10'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_10') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_11'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_11') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_12'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_12') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_13'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_13') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_14'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_14') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_15'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_15') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_16'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_16') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_17'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_17') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_18'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_18') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_19'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_19') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_20'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_20') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_21'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_21') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_22'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_22') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_23'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_23') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_24'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_24') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_25'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_25') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_26'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_26') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_27'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_27') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_28'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_28') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_29'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_29') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_30'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_30') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_31'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_31') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_32'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_32') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_33'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_33') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_34'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_34') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_35'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_35') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_36'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_36') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_37'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_37') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_38'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_38') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_39'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_39') # type: ignore # mutmut generated
mutants_xǁSenderǁsend_pending__mutmut['xǁSenderǁsend_pending__mutmut_40'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁsend_pending__mutmut_40') # type: ignore # mutmut generated

mutants_xǁSenderǁ_send_signup__mutmut['_mutmut_orig'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_orig') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_1'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_1') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_2'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_2') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_3'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_3') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_4'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_4') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_5'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_5') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_6'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_6') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_7'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_7') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_8'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_8') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_9'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_9') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_10'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_10') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_11'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_11') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_12'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_12') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_13'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_13') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_14'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_14') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_15'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_15') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_16'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_16') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_17'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_17') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_18'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_18') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_19'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_19') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_20'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_20') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_21'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_21') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_22'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_22') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_23'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_23') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_24'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_24') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_25'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_25') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_26'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_26') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_27'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_27') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_28'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_28') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_29'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_29') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_30'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_30') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_31'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_31') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_32'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_32') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_33'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_33') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_34'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_34') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_35'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_35') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_36'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_36') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_37'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_37') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_38'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_38') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_39'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_39') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_40'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_40') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_41'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_41') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_42'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_42') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_43'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_43') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_44'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_44') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_45'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_45') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_46'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_46') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_47'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_47') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_48'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_48') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_49'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_49') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_50'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_50') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_signup__mutmut['xǁSenderǁ_send_signup__mutmut_51'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_signup__mutmut_51') # type: ignore # mutmut generated

mutants_xǁSenderǁ_send_one__mutmut['_mutmut_orig'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_orig') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_1'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_1') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_2'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_2') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_3'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_3') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_4'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_4') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_5'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_5') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_6'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_6') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_7'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_7') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_8'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_8') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_9'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_9') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_10'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_10') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_11'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_11') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_12'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_12') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_13'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_13') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_14'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_14') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_15'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_15') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_16'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_16') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_17'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_17') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_18'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_18') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_19'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_19') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_20'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_20') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_21'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_21') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_22'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_22') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_23'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_23') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_24'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_24') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_25'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_25') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_26'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_26') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_27'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_27') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_28'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_28') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_29'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_29') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_30'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_30') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_31'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_31') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_32'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_32') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_33'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_33') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_34'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_34') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_35'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_35') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_36'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_36') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_37'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_37') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_38'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_38') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_39'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_39') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_40'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_40') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_41'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_41') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_42'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_42') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_43'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_43') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_44'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_44') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_45'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_45') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_46'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_46') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_47'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_47') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_48'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_48') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_49'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_49') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_50'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_50') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_51'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_51') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_52'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_52') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_53'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_53') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_54'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_54') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_55'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_55') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_56'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_56') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_57'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_57') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_58'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_58') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_59'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_59') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_60'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_60') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_61'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_61') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_62'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_62') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_63'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_63') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_64'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_64') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_65'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_65') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_66'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_66') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_67'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_67') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_68'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_68') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_69'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_69') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_70'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_70') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_71'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_71') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_72'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_72') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_73'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_73') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_74'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_74') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_75'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_75') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_76'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_76') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_77'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_77') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_78'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_78') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_79'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_79') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_80'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_80') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_81'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_81') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_82'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_82') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_83'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_83') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_84'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_84') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_85'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_85') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_86'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_86') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_87'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_87') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_88'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_88') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_89'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_89') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_90'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_90') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_91'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_91') # type: ignore # mutmut generated
mutants_xǁSenderǁ_send_one__mutmut['xǁSenderǁ_send_one__mutmut_92'] = _mutmut_get_class_attribute(Sender, 'xǁSenderǁ_send_one__mutmut_92') # type: ignore # mutmut generated
