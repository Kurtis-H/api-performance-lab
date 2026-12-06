"""Order references: their shape, and how typed references are read back."""

from __future__ import annotations

import pytest

from app.reference import ALPHABET, new_reference, normalize, safe_target


def test_new_references_have_the_receipt_shape() -> None:
    for _ in range(200):
        ref = new_reference()
        assert len(ref) == 12 and ref[:3] == "BK-" and ref[7] == "-"
        assert set(ref[3:7] + ref[8:]) <= set(ALPHABET)


def test_the_alphabet_leaves_out_lookalikes() -> None:
    assert not set("01ILO") & set(ALPHABET)
    assert len(ALPHABET) == len(set(ALPHABET)) == 31


@pytest.mark.parametrize(
    "typed", ["BK-7Q4M-2X9C", "bk-7q4m-2x9c", "BK 7Q4M 2X9C", "bk7q4m2x9c", " BK-7Q4M-2X9C "]
)
def test_typed_references_are_read_back(typed: str) -> None:
    assert normalize(typed) == "BK-7Q4M-2X9C"


@pytest.mark.parametrize(
    "typed",
    ["", "BK", "BK-7Q4M-2X9", "BK-7Q4M-2X9CC", "XX-7Q4M-2X9C", "BK-0Q4M-2X9C", "BK-7Q4M_2X9C"],
)
def test_things_that_cant_be_references(typed: str) -> None:
    assert normalize(typed) is None


def test_audit_targets_are_safe_to_store() -> None:
    assert safe_target("bad\x00input'; DROP") == "badinputDROP"
    assert safe_target("\x00") == "(empty)"
    assert len(safe_target("A" * 500)) == 40
