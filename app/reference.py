"""Order references: what a buyer quotes to support, such as BK-7Q4M-2X9C.

Random, not the order id: ids count up, so anyone holding one reference could
guess the next (the same enumeration risk as pentest BP-04). Eight characters
from a 31-letter alphabet give about 850 billion references, so a collision
is not a practical concern for the lab and a guess is a long shot.

The alphabet leaves out 0, 1, I, L and O, which are easy to misread on a
receipt or mishear on the phone. Lookups ignore case, spaces and dashes, so
"bk 7q4m 2x9c" finds BK-7Q4M-2X9C.
"""

from __future__ import annotations

import re
import secrets

ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
PREFIX = "BK"
_BODY = 8
_SHAPE = re.compile(rf"^{PREFIX}[{ALPHABET}]{{{_BODY}}}$")


def new_reference() -> str:
    body = "".join(secrets.choice(ALPHABET) for _ in range(_BODY))
    return f"{PREFIX}-{body[:4]}-{body[4:]}"


def normalize(raw: str) -> str | None:
    """The reference in its stored form, or None if it can't be one."""
    squashed = re.sub(r"[\s\-]", "", raw).upper()
    if not _SHAPE.match(squashed):
        return None
    return f"{PREFIX}-{squashed[2:6]}-{squashed[6:]}"


def safe_target(raw: str) -> str:
    """What was searched for, made safe to store in the audit log.

    Keeps letters, digits and dashes only (a NUL byte would make Postgres
    refuse the row) and at most 40 characters.
    """
    return re.sub(r"[^A-Za-z0-9\-]", "", raw)[:40] or "(empty)"
