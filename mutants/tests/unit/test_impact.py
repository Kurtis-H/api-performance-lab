"""Tests for test impact analysis: which tests a diff can affect, and when it runs them all."""

from __future__ import annotations

import pytest

from scripts.impact import parse_diff, select

OLD = '''"""Orders."""

LIMIT = 10


def cancel(order):
    if order.cancelled:
        raise Conflict("already cancelled")
    order.cancelled = True
    return order


def total(order):
    return sum(line.price for line in order.lines)
'''

TESTS = [
    "tests/api/test_cancel.py::test_twice",
    "tests/api/test_cancel.py::test_once",
    "tests/api/test_shop.py::test_total",
    "tests/api/test_other.py::test_unrelated",
]
# line -> tests that ran it (indexes into TESTS), as `impact.py map` writes them
IMPACT = {
    "commit": "abc",
    "tests": TESTS,
    "durations": {TESTS[0]: 2.0, TESTS[1]: 1.0, TESTS[2]: 3.0, TESTS[3]: 10.0},
    "lines": {"app/orders.py": {"7": [0, 1], "8": [0], "9": [1], "10": [1], "14": [2]}},
}


def diff_for(old: str, new: str, path: str = "app/orders.py") -> str:
    import difflib

    lines = difflib.unified_diff(
        old.splitlines(), new.splitlines(), f"a/{path}", f"b/{path}", n=0, lineterm=""
    )
    return "\n".join(lines)


def choose(new: str, old: str = OLD, path: str = "app/orders.py"):
    diff = diff_for(old, new, path)
    return select(IMPACT, diff, base_source=lambda _: old, new_source=lambda _: new)


def test_an_edited_line_runs_only_the_tests_that_ran_it():
    sel = choose(OLD.replace('"already cancelled"', '"cancelled already"'))
    assert sel.tests == [TESTS[0]] and not sel.everything
    assert sel.seconds(IMPACT["durations"]) == 2.0


def test_a_line_added_inside_a_function_runs_that_function_s_tests():
    line = "    order.cancelled = True\n"
    sel = choose(OLD.replace(line, line + "    audit(order)\n"))
    assert sel.tests == sorted([TESTS[0], TESTS[1]])


def test_an_edit_to_a_function_no_line_test_ran_widens_to_the_function():
    # The return in total() wasn't in the map; the function was run by test_total.
    sel = choose(OLD.replace("for line in order.lines)", "for line in order.lines if line)"))
    assert sel.tests == [TESTS[2]]


@pytest.mark.parametrize(
    "new, why",
    [
        (OLD.replace("LIMIT = 10", "LIMIT = 11"), "module level"),
        (OLD + "\n\ndef refund(order):\n    return order\n", "module level"),
        ('"""Orders."""\n\nimport os\n' + OLD.split("\n", 2)[2], "module level"),
    ],
)
def test_changes_outside_functions_run_everything(new, why):
    sel = choose(new)
    assert sel.everything and why in sel.reasons[0]
    assert sel.tests == TESTS


def test_a_new_function_inside_an_existing_one_runs_everything():
    line = "    order.cancelled = True\n"
    new = OLD.replace(line, "    def note():\n        pass\n" + line)
    sel = choose(new)
    assert sel.everything and "is new" in sel.reasons[0]


def test_a_changed_test_file_runs_its_own_tests():
    before, after = "def test_once():\n    pass\n", "def test_once():\n    assert True\n"
    diff = diff_for(before, after, "tests/api/test_cancel.py")
    sel = select(IMPACT, diff)
    assert sel.tests == sorted([TESTS[0], TESTS[1]]) and not sel.everything


@pytest.mark.parametrize(
    "path, why",
    [
        ("tests/api/conftest.py", "shared test setup"),
        ("pyproject.toml", "outside app/"),
        ("app/static/style.css", "not Python"),
        ("app/new_module.py", "no test ran this file"),
    ],
)
def test_what_the_map_can_t_see_into_runs_everything(path, why):
    diff = diff_for("a = 1\n", "a = 2\n", path)
    sel = select(IMPACT, diff, base_source=lambda _: "a = 1\n", new_source=lambda _: "a = 2\n")
    assert sel.everything and why in sel.reasons[0]


def test_docs_alone_run_nothing():
    sel = select(IMPACT, diff_for("old\n", "new\n", "docs/notes.md"))
    assert sel.tests == [] and not sel.everything


def test_parse_diff_reads_old_and_new_line_numbers():
    change = parse_diff(diff_for("a\nb\nc\n", "a\nB\nb2\nc\n", "app/x.py"))["app/x.py"]
    assert change.old_lines == {2} and change.new_lines == {2, 3}
    assert change.hunks == [(range(2, 3), range(2, 4))]


def test_a_deleted_file_is_seen():
    diff = "--- a/app/orders.py\n+++ /dev/null\n@@ -1,2 +0,0 @@\n-x\n-y\n"
    assert parse_diff(diff)["app/orders.py"].deleted
