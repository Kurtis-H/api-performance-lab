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
from mutmut.mutation.trampoline import wrap_in_trampoline as _mutmut_mutated, MutantDict


from mutmut.mutation.trampoline import get_class_attribute as _mutmut_get_class_attribute
mutants_x_new_reference__mutmut: MutantDict = {}  # type: ignore # mutmut generated


@_mutmut_mutated(mutants_x_new_reference__mutmut)
def new_reference() -> str:
    body = "".join(secrets.choice(ALPHABET) for _ in range(_BODY))
    return f"{PREFIX}-{body[:4]}-{body[4:]}"


def x_new_reference__mutmut_orig() -> str:
    body = "".join(secrets.choice(ALPHABET) for _ in range(_BODY))
    return f"{PREFIX}-{body[:4]}-{body[4:]}"


def x_new_reference__mutmut_1() -> str:
    body = None
    return f"{PREFIX}-{body[:4]}-{body[4:]}"


def x_new_reference__mutmut_2() -> str:
    body = "".join(None)
    return f"{PREFIX}-{body[:4]}-{body[4:]}"


def x_new_reference__mutmut_3() -> str:
    body = "XXXX".join(secrets.choice(ALPHABET) for _ in range(_BODY))
    return f"{PREFIX}-{body[:4]}-{body[4:]}"


def x_new_reference__mutmut_4() -> str:
    body = "".join(secrets.choice(None) for _ in range(_BODY))
    return f"{PREFIX}-{body[:4]}-{body[4:]}"


def x_new_reference__mutmut_5() -> str:
    body = "".join(secrets.choice(ALPHABET) for _ in range(None))
    return f"{PREFIX}-{body[:4]}-{body[4:]}"


def x_new_reference__mutmut_6() -> str:
    body = "".join(secrets.choice(ALPHABET) for _ in range(_BODY))
    return f"{PREFIX}-{body[:5]}-{body[4:]}"


def x_new_reference__mutmut_7() -> str:
    body = "".join(secrets.choice(ALPHABET) for _ in range(_BODY))
    return f"{PREFIX}-{body[:4]}-{body[5:]}"

mutants_x_new_reference__mutmut['_mutmut_orig'] = x_new_reference__mutmut_orig # type: ignore # mutmut generated
mutants_x_new_reference__mutmut['x_new_reference__mutmut_1'] = x_new_reference__mutmut_1 # type: ignore # mutmut generated
mutants_x_new_reference__mutmut['x_new_reference__mutmut_2'] = x_new_reference__mutmut_2 # type: ignore # mutmut generated
mutants_x_new_reference__mutmut['x_new_reference__mutmut_3'] = x_new_reference__mutmut_3 # type: ignore # mutmut generated
mutants_x_new_reference__mutmut['x_new_reference__mutmut_4'] = x_new_reference__mutmut_4 # type: ignore # mutmut generated
mutants_x_new_reference__mutmut['x_new_reference__mutmut_5'] = x_new_reference__mutmut_5 # type: ignore # mutmut generated
mutants_x_new_reference__mutmut['x_new_reference__mutmut_6'] = x_new_reference__mutmut_6 # type: ignore # mutmut generated
mutants_x_new_reference__mutmut['x_new_reference__mutmut_7'] = x_new_reference__mutmut_7 # type: ignore # mutmut generated
mutants_x_normalize__mutmut: MutantDict = {}  # type: ignore # mutmut generated


@_mutmut_mutated(mutants_x_normalize__mutmut)
def normalize(raw: str) -> str | None:
    """The reference in its stored form, or None if it can't be one."""
    squashed = re.sub(r"[\s\-]", "", raw).upper()
    if not _SHAPE.match(squashed):
        return None
    return f"{PREFIX}-{squashed[2:6]}-{squashed[6:]}"


def x_normalize__mutmut_orig(raw: str) -> str | None:
    """The reference in its stored form, or None if it can't be one."""
    squashed = re.sub(r"[\s\-]", "", raw).upper()
    if not _SHAPE.match(squashed):
        return None
    return f"{PREFIX}-{squashed[2:6]}-{squashed[6:]}"


def x_normalize__mutmut_1(raw: str) -> str | None:
    """The reference in its stored form, or None if it can't be one."""
    squashed = None
    if not _SHAPE.match(squashed):
        return None
    return f"{PREFIX}-{squashed[2:6]}-{squashed[6:]}"


def x_normalize__mutmut_2(raw: str) -> str | None:
    """The reference in its stored form, or None if it can't be one."""
    squashed = re.sub(r"[\s\-]", "", raw).lower()
    if not _SHAPE.match(squashed):
        return None
    return f"{PREFIX}-{squashed[2:6]}-{squashed[6:]}"


def x_normalize__mutmut_3(raw: str) -> str | None:
    """The reference in its stored form, or None if it can't be one."""
    squashed = re.sub(None, "", raw).upper()
    if not _SHAPE.match(squashed):
        return None
    return f"{PREFIX}-{squashed[2:6]}-{squashed[6:]}"


def x_normalize__mutmut_4(raw: str) -> str | None:
    """The reference in its stored form, or None if it can't be one."""
    squashed = re.sub(r"[\s\-]", None, raw).upper()
    if not _SHAPE.match(squashed):
        return None
    return f"{PREFIX}-{squashed[2:6]}-{squashed[6:]}"


def x_normalize__mutmut_5(raw: str) -> str | None:
    """The reference in its stored form, or None if it can't be one."""
    squashed = re.sub(r"[\s\-]", "", None).upper()
    if not _SHAPE.match(squashed):
        return None
    return f"{PREFIX}-{squashed[2:6]}-{squashed[6:]}"


def x_normalize__mutmut_6(raw: str) -> str | None:
    """The reference in its stored form, or None if it can't be one."""
    squashed = re.sub("", raw).upper()
    if not _SHAPE.match(squashed):
        return None
    return f"{PREFIX}-{squashed[2:6]}-{squashed[6:]}"


def x_normalize__mutmut_7(raw: str) -> str | None:
    """The reference in its stored form, or None if it can't be one."""
    squashed = re.sub(r"[\s\-]", raw).upper()
    if not _SHAPE.match(squashed):
        return None
    return f"{PREFIX}-{squashed[2:6]}-{squashed[6:]}"


def x_normalize__mutmut_8(raw: str) -> str | None:
    """The reference in its stored form, or None if it can't be one."""
    squashed = re.sub(r"[\s\-]", "", ).upper()
    if not _SHAPE.match(squashed):
        return None
    return f"{PREFIX}-{squashed[2:6]}-{squashed[6:]}"


def x_normalize__mutmut_9(raw: str) -> str | None:
    """The reference in its stored form, or None if it can't be one."""
    squashed = re.sub(r"XX[\s\-]XX", "", raw).upper()
    if not _SHAPE.match(squashed):
        return None
    return f"{PREFIX}-{squashed[2:6]}-{squashed[6:]}"


def x_normalize__mutmut_10(raw: str) -> str | None:
    """The reference in its stored form, or None if it can't be one."""
    squashed = re.sub(r"[\s\-]", "XXXX", raw).upper()
    if not _SHAPE.match(squashed):
        return None
    return f"{PREFIX}-{squashed[2:6]}-{squashed[6:]}"


def x_normalize__mutmut_11(raw: str) -> str | None:
    """The reference in its stored form, or None if it can't be one."""
    squashed = re.sub(r"[\s\-]", "", raw).upper()
    if _SHAPE.match(squashed):
        return None
    return f"{PREFIX}-{squashed[2:6]}-{squashed[6:]}"


def x_normalize__mutmut_12(raw: str) -> str | None:
    """The reference in its stored form, or None if it can't be one."""
    squashed = re.sub(r"[\s\-]", "", raw).upper()
    if not _SHAPE.match(None):
        return None
    return f"{PREFIX}-{squashed[2:6]}-{squashed[6:]}"


def x_normalize__mutmut_13(raw: str) -> str | None:
    """The reference in its stored form, or None if it can't be one."""
    squashed = re.sub(r"[\s\-]", "", raw).upper()
    if not _SHAPE.match(squashed):
        return None
    return f"{PREFIX}-{squashed[3:6]}-{squashed[6:]}"


def x_normalize__mutmut_14(raw: str) -> str | None:
    """The reference in its stored form, or None if it can't be one."""
    squashed = re.sub(r"[\s\-]", "", raw).upper()
    if not _SHAPE.match(squashed):
        return None
    return f"{PREFIX}-{squashed[2:7]}-{squashed[6:]}"


def x_normalize__mutmut_15(raw: str) -> str | None:
    """The reference in its stored form, or None if it can't be one."""
    squashed = re.sub(r"[\s\-]", "", raw).upper()
    if not _SHAPE.match(squashed):
        return None
    return f"{PREFIX}-{squashed[2:6]}-{squashed[7:]}"

mutants_x_normalize__mutmut['_mutmut_orig'] = x_normalize__mutmut_orig # type: ignore # mutmut generated
mutants_x_normalize__mutmut['x_normalize__mutmut_1'] = x_normalize__mutmut_1 # type: ignore # mutmut generated
mutants_x_normalize__mutmut['x_normalize__mutmut_2'] = x_normalize__mutmut_2 # type: ignore # mutmut generated
mutants_x_normalize__mutmut['x_normalize__mutmut_3'] = x_normalize__mutmut_3 # type: ignore # mutmut generated
mutants_x_normalize__mutmut['x_normalize__mutmut_4'] = x_normalize__mutmut_4 # type: ignore # mutmut generated
mutants_x_normalize__mutmut['x_normalize__mutmut_5'] = x_normalize__mutmut_5 # type: ignore # mutmut generated
mutants_x_normalize__mutmut['x_normalize__mutmut_6'] = x_normalize__mutmut_6 # type: ignore # mutmut generated
mutants_x_normalize__mutmut['x_normalize__mutmut_7'] = x_normalize__mutmut_7 # type: ignore # mutmut generated
mutants_x_normalize__mutmut['x_normalize__mutmut_8'] = x_normalize__mutmut_8 # type: ignore # mutmut generated
mutants_x_normalize__mutmut['x_normalize__mutmut_9'] = x_normalize__mutmut_9 # type: ignore # mutmut generated
mutants_x_normalize__mutmut['x_normalize__mutmut_10'] = x_normalize__mutmut_10 # type: ignore # mutmut generated
mutants_x_normalize__mutmut['x_normalize__mutmut_11'] = x_normalize__mutmut_11 # type: ignore # mutmut generated
mutants_x_normalize__mutmut['x_normalize__mutmut_12'] = x_normalize__mutmut_12 # type: ignore # mutmut generated
mutants_x_normalize__mutmut['x_normalize__mutmut_13'] = x_normalize__mutmut_13 # type: ignore # mutmut generated
mutants_x_normalize__mutmut['x_normalize__mutmut_14'] = x_normalize__mutmut_14 # type: ignore # mutmut generated
mutants_x_normalize__mutmut['x_normalize__mutmut_15'] = x_normalize__mutmut_15 # type: ignore # mutmut generated
mutants_x_safe_target__mutmut: MutantDict = {}  # type: ignore # mutmut generated


@_mutmut_mutated(mutants_x_safe_target__mutmut)
def safe_target(raw: str) -> str:
    """What was searched for, made safe to store in the audit log.

    Keeps letters, digits and dashes only (a NUL byte would make Postgres
    refuse the row) and at most 40 characters.
    """
    return re.sub(r"[^A-Za-z0-9\-]", "", raw)[:40] or "(empty)"


def x_safe_target__mutmut_orig(raw: str) -> str:
    """What was searched for, made safe to store in the audit log.

    Keeps letters, digits and dashes only (a NUL byte would make Postgres
    refuse the row) and at most 40 characters.
    """
    return re.sub(r"[^A-Za-z0-9\-]", "", raw)[:40] or "(empty)"


def x_safe_target__mutmut_1(raw: str) -> str:
    """What was searched for, made safe to store in the audit log.

    Keeps letters, digits and dashes only (a NUL byte would make Postgres
    refuse the row) and at most 40 characters.
    """
    return re.sub(r"[^A-Za-z0-9\-]", "", raw)[:40] and "(empty)"


def x_safe_target__mutmut_2(raw: str) -> str:
    """What was searched for, made safe to store in the audit log.

    Keeps letters, digits and dashes only (a NUL byte would make Postgres
    refuse the row) and at most 40 characters.
    """
    return re.sub(None, "", raw)[:40] or "(empty)"


def x_safe_target__mutmut_3(raw: str) -> str:
    """What was searched for, made safe to store in the audit log.

    Keeps letters, digits and dashes only (a NUL byte would make Postgres
    refuse the row) and at most 40 characters.
    """
    return re.sub(r"[^A-Za-z0-9\-]", None, raw)[:40] or "(empty)"


def x_safe_target__mutmut_4(raw: str) -> str:
    """What was searched for, made safe to store in the audit log.

    Keeps letters, digits and dashes only (a NUL byte would make Postgres
    refuse the row) and at most 40 characters.
    """
    return re.sub(r"[^A-Za-z0-9\-]", "", None)[:40] or "(empty)"


def x_safe_target__mutmut_5(raw: str) -> str:
    """What was searched for, made safe to store in the audit log.

    Keeps letters, digits and dashes only (a NUL byte would make Postgres
    refuse the row) and at most 40 characters.
    """
    return re.sub("", raw)[:40] or "(empty)"


def x_safe_target__mutmut_6(raw: str) -> str:
    """What was searched for, made safe to store in the audit log.

    Keeps letters, digits and dashes only (a NUL byte would make Postgres
    refuse the row) and at most 40 characters.
    """
    return re.sub(r"[^A-Za-z0-9\-]", raw)[:40] or "(empty)"


def x_safe_target__mutmut_7(raw: str) -> str:
    """What was searched for, made safe to store in the audit log.

    Keeps letters, digits and dashes only (a NUL byte would make Postgres
    refuse the row) and at most 40 characters.
    """
    return re.sub(r"[^A-Za-z0-9\-]", "", )[:40] or "(empty)"


def x_safe_target__mutmut_8(raw: str) -> str:
    """What was searched for, made safe to store in the audit log.

    Keeps letters, digits and dashes only (a NUL byte would make Postgres
    refuse the row) and at most 40 characters.
    """
    return re.sub(r"XX[^A-Za-z0-9\-]XX", "", raw)[:40] or "(empty)"


def x_safe_target__mutmut_9(raw: str) -> str:
    """What was searched for, made safe to store in the audit log.

    Keeps letters, digits and dashes only (a NUL byte would make Postgres
    refuse the row) and at most 40 characters.
    """
    return re.sub(r"[^a-za-z0-9\-]", "", raw)[:40] or "(empty)"


def x_safe_target__mutmut_10(raw: str) -> str:
    """What was searched for, made safe to store in the audit log.

    Keeps letters, digits and dashes only (a NUL byte would make Postgres
    refuse the row) and at most 40 characters.
    """
    return re.sub(r"[^A-ZA-Z0-9\-]", "", raw)[:40] or "(empty)"


def x_safe_target__mutmut_11(raw: str) -> str:
    """What was searched for, made safe to store in the audit log.

    Keeps letters, digits and dashes only (a NUL byte would make Postgres
    refuse the row) and at most 40 characters.
    """
    return re.sub(r"[^A-Za-z0-9\-]", "XXXX", raw)[:40] or "(empty)"


def x_safe_target__mutmut_12(raw: str) -> str:
    """What was searched for, made safe to store in the audit log.

    Keeps letters, digits and dashes only (a NUL byte would make Postgres
    refuse the row) and at most 40 characters.
    """
    return re.sub(r"[^A-Za-z0-9\-]", "", raw)[:41] or "(empty)"


def x_safe_target__mutmut_13(raw: str) -> str:
    """What was searched for, made safe to store in the audit log.

    Keeps letters, digits and dashes only (a NUL byte would make Postgres
    refuse the row) and at most 40 characters.
    """
    return re.sub(r"[^A-Za-z0-9\-]", "", raw)[:40] or "XX(empty)XX"


def x_safe_target__mutmut_14(raw: str) -> str:
    """What was searched for, made safe to store in the audit log.

    Keeps letters, digits and dashes only (a NUL byte would make Postgres
    refuse the row) and at most 40 characters.
    """
    return re.sub(r"[^A-Za-z0-9\-]", "", raw)[:40] or "(EMPTY)"

mutants_x_safe_target__mutmut['_mutmut_orig'] = x_safe_target__mutmut_orig # type: ignore # mutmut generated
mutants_x_safe_target__mutmut['x_safe_target__mutmut_1'] = x_safe_target__mutmut_1 # type: ignore # mutmut generated
mutants_x_safe_target__mutmut['x_safe_target__mutmut_2'] = x_safe_target__mutmut_2 # type: ignore # mutmut generated
mutants_x_safe_target__mutmut['x_safe_target__mutmut_3'] = x_safe_target__mutmut_3 # type: ignore # mutmut generated
mutants_x_safe_target__mutmut['x_safe_target__mutmut_4'] = x_safe_target__mutmut_4 # type: ignore # mutmut generated
mutants_x_safe_target__mutmut['x_safe_target__mutmut_5'] = x_safe_target__mutmut_5 # type: ignore # mutmut generated
mutants_x_safe_target__mutmut['x_safe_target__mutmut_6'] = x_safe_target__mutmut_6 # type: ignore # mutmut generated
mutants_x_safe_target__mutmut['x_safe_target__mutmut_7'] = x_safe_target__mutmut_7 # type: ignore # mutmut generated
mutants_x_safe_target__mutmut['x_safe_target__mutmut_8'] = x_safe_target__mutmut_8 # type: ignore # mutmut generated
mutants_x_safe_target__mutmut['x_safe_target__mutmut_9'] = x_safe_target__mutmut_9 # type: ignore # mutmut generated
mutants_x_safe_target__mutmut['x_safe_target__mutmut_10'] = x_safe_target__mutmut_10 # type: ignore # mutmut generated
mutants_x_safe_target__mutmut['x_safe_target__mutmut_11'] = x_safe_target__mutmut_11 # type: ignore # mutmut generated
mutants_x_safe_target__mutmut['x_safe_target__mutmut_12'] = x_safe_target__mutmut_12 # type: ignore # mutmut generated
mutants_x_safe_target__mutmut['x_safe_target__mutmut_13'] = x_safe_target__mutmut_13 # type: ignore # mutmut generated
mutants_x_safe_target__mutmut['x_safe_target__mutmut_14'] = x_safe_target__mutmut_14 # type: ignore # mutmut generated
