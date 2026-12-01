"""Test impact analysis: run only the tests a change can affect.

    python scripts/impact.py map  --coverage .coverage --junit junit.xml --out impact-map.json
    python scripts/impact.py select --map impact-map.json --base origin/main  [--pytest-args]

`map` reads a coverage run made with --cov-context=test, so coverage knows which
test ran each line (the test server runs in the test process, so its lines count
too), and the JUnit report for how long each test takes.

`select` reads `git diff` against the commit the map was built on and picks:

* tests that ran a changed or deleted line of app code;
* for added lines, the tests that ran any line of the function they land in;
* every test in a changed test file;
* every test, when the change is anything the map can't see into: conftest.py,
  dependencies, config, a file no test ran, or a map built on another commit.

The rule is to over-select rather than miss: when in doubt, run everything.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
CODE = ("app/",)
TESTS = ("tests/",)
HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


# ------------------------------------------------------------------- the map


def nodeid(context: str) -> str:
    """'tests/api/test_shop.py::test_x[a]|run' -> 'tests/api/test_shop.py::test_x[a]'."""
    return context.rsplit("|", 1)[0]


def build_map(coverage_file: str, junit: str | None) -> dict:
    import coverage

    cov = coverage.Coverage(data_file=coverage_file)
    cov.load()
    data = cov.get_data()
    timings = durations(junit) if junit else {}
    by_file: dict[str, dict[int, set[str]]] = {}
    tests: set[str] = set(timings)  # every test that ran, even one that touches no app code
    for path in data.measured_files():
        rel = Path(path).resolve().relative_to(ROOT).as_posix()
        if not rel.startswith(CODE):
            continue
        for lineno, contexts in data.contexts_by_lineno(path).items():
            ids = {nodeid(c) for c in contexts if c}
            if ids:
                by_file.setdefault(rel, {})[lineno] = ids
                tests |= ids
    order = sorted(tests)
    index = {t: i for i, t in enumerate(order)}
    return {
        "commit": git("rev-parse", "HEAD"),
        "tests": order,
        "durations": timings,
        # file -> line -> indexes into "tests": a test id per line would be ~10 MB.
        "lines": {
            f: {str(n): sorted(index[t] for t in ids) for n, ids in sorted(lines.items())}
            for f, lines in sorted(by_file.items())
        },
    }


def durations(junit: str) -> dict[str, float]:
    """Seconds per test, keyed like coverage's contexts."""
    out: dict[str, float] = {}
    # Our own pytest's report, not untrusted input.
    for tc in ET.parse(junit).getroot().iter("testcase"):  # noqa: S314
        cls, name = tc.get("classname", ""), tc.get("name", "")
        # junit's classname is the module path in dots; turn it back into a file path.
        file = cls.replace(".", "/") + ".py"
        out[f"{file}::{name}"] = out.get(f"{file}::{name}", 0.0) + float(tc.get("time", 0))
    return out


# ------------------------------------------------------------------ the diff


def git(*args: str) -> str:
    """git with fixed arguments from this script, never from outside input."""
    done = subprocess.run(  # noqa: S603
        ["git", *args],  # noqa: S607
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    return done.stdout.strip()


@dataclass
class FileChange:
    path: str
    old_lines: set[int] = field(default_factory=set)  # changed or deleted, in the old file
    new_lines: set[int] = field(default_factory=set)  # added or changed, in the new file
    # (old lines, new lines) per hunk: a hunk that adds lines can reach code no test ran yet.
    hunks: list[tuple[range, range]] = field(default_factory=list)
    deleted: bool = False
    added: bool = False


def parse_diff(diff: str) -> dict[str, FileChange]:
    changes: dict[str, FileChange] = {}
    current: FileChange | None = None
    old_path = None
    for line in diff.splitlines():
        if line.startswith("--- "):
            old_path = None if line == "--- /dev/null" else line[6:]
        elif line.startswith("+++ "):
            new_path = None if line == "+++ /dev/null" else line[6:]
            path = new_path or old_path or ""
            current = changes.setdefault(path, FileChange(path))
            current.added = old_path is None
            current.deleted = new_path is None
            if old_path and new_path and old_path != new_path:  # a rename: the old name matters too
                changes.setdefault(old_path, FileChange(old_path, deleted=True))
        elif (m := HUNK.match(line)) and current is not None:
            old_start, old_count = int(m[1]), int(m[2] if m[2] is not None else 1)
            new_start, new_count = int(m[3]), int(m[4] if m[4] is not None else 1)
            old = range(old_start, old_start + old_count)
            new = range(new_start, new_start + new_count)
            current.old_lines.update(old)
            current.new_lines.update(new)
            current.hunks.append((old, new))
    return changes


def functions(source: str) -> dict[str, range]:
    """Every function and method by qualified name (Outer.inner), with its lines."""
    found: dict[str, range] = {}

    def visit(node: ast.AST, prefix: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                name = f"{prefix}{child.name}"
                if not isinstance(child, ast.ClassDef):
                    start = min([child.lineno] + [d.lineno for d in child.decorator_list])
                    found[name] = range(start, (child.end_lineno or child.lineno) + 1)
                visit(child, name + ".")

    visit(ast.parse(source), "")
    return found


def innermost(funcs: dict[str, range], line: int) -> str | None:
    """The name of the smallest function containing `line`; None at module level."""
    around = [(len(r), name) for name, r in funcs.items() if line in r]
    return min(around)[1] if around else None


# --------------------------------------------------------------- the choice


@dataclass
class Selection:
    tests: list[str]
    everything: bool
    reasons: list[str]

    def seconds(self, durations: dict[str, float]) -> float:
        return sum(durations.get(t, 0.0) for t in self.tests)


def select(
    impact: dict[str, Any],
    diff: str,
    base_source: Callable[[str], str] | None = None,
    new_source: Callable[[str], str] | None = None,
) -> Selection:
    """Pick the tests for `diff`.

    base_source(path) and new_source(path) return a file before and after the change
    (by default: from git at the map's commit, and from the working tree).
    """
    every = impact["tests"]
    lines = {
        f: {n: [every[i] for i in ids] for n, ids in ls.items()}
        for f, ls in impact["lines"].items()
    }
    chosen: set[str] = set()
    reasons: list[str] = []

    def everything(why: str) -> Selection:
        return Selection(every, True, [why])

    for path, change in sorted(parse_diff(diff).items()):
        if path.startswith(TESTS):
            if path.endswith("conftest.py") or not path.endswith(".py"):
                return everything(f"{path}: shared test setup changed")
            mine = [t for t in every if t.startswith(path + "::")]
            if not mine and not change.added:
                return everything(f"{path}: a test file the map doesn't know")
            chosen.update(mine)
            reasons.append(f"{path}: its own {len(mine)} tests")
            continue
        if not path.startswith(CODE):
            if path.endswith((".md", ".png")) or path.startswith("docs/"):
                reasons.append(f"{path}: documentation, no tests")
                continue
            return everything(f"{path}: outside app/ (config, dependencies, tooling)")
        if not path.endswith(".py"):
            return everything(f"{path}: not Python")
        if change.added or path not in lines:
            return everything(f"{path}: no test ran this file before")
        ran = lines[path]
        hit: set[str] = set()
        for n in change.old_lines:
            hit.update(ran.get(str(n), []))
        # Lines no test "runs" (added lines, docstrings, a def line run at import):
        # use every test that ran the function they're in, found by name, so a
        # line added between two functions can't borrow either one's tests.
        old_src = base_source(path) if base_source else git("show", f"{impact['commit']}:{path}")
        if change.deleted:
            new_src = old_src
        else:
            new_src = new_source(path) if new_source else (ROOT / path).read_text(encoding="utf-8")
        old_funcs, new_funcs = functions(old_src), functions(new_src)
        # An edit to lines that ran is covered by the tests that ran them. A hunk
        # that adds lines, or edits lines no test ran, widens to its function.
        names: set[str | None] = set()
        for old, new in change.hunks:
            if len(new) > len(old) or any(not ran.get(str(n)) for n in old):
                names |= {innermost(new_funcs, n) for n in new}
                names |= {innermost(old_funcs, n) for n in old}
        if None in names:
            return everything(f"{path}: a change at module level (imports, constants, new classes)")
        for name in names:
            if name not in old_funcs:
                return everything(f"{path}: {name} is new, so no test has run it yet")
            for m in old_funcs[name]:
                hit.update(ran.get(str(m), []))
        if not hit:
            return everything(f"{path}: changed lines no test runs")
        chosen.update(hit)
        reasons.append(f"{path}: {len(hit)} tests ran the changed code")
    return Selection(sorted(chosen), False, reasons)


# ----------------------------------------------------------------------- CLI


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("map", help="build the map from a coverage run with --cov-context=test")
    m.add_argument("--coverage", default=".coverage")
    m.add_argument("--junit")
    m.add_argument("--out", default="impact-map.json")
    s = sub.add_parser("select", help="the tests a diff can affect")
    s.add_argument("--map", default="impact-map.json")
    s.add_argument("--base", help="diff against this ref (default: the map's commit)")
    s.add_argument("--pytest-args", action="store_true", help="print node ids for pytest")
    args = p.parse_args(argv)

    if args.cmd == "map":
        impact = build_map(args.coverage, args.junit)
        Path(args.out).write_text(json.dumps(impact, separators=(",", ":")), encoding="utf-8")
        tests, files = len(impact["tests"]), len(impact["lines"])
        print(f"map of {tests} tests over {files} files at {impact['commit'][:7]}")
        return 0

    impact = json.loads(Path(args.map).read_text(encoding="utf-8"))
    base = args.base or impact["commit"]
    if git("rev-parse", base) != impact["commit"]:
        why = f"the map was built on {impact['commit'][:7]}, not {base}"
        sel = Selection(impact["tests"], True, [why])
    else:
        diff = git("diff", "--unified=0", "--no-color", base, "--", ".")
        sel = select(impact, diff, base_source=lambda path: git("show", f"{base}:{path}"))
    if args.pytest_args:
        print("\n".join(sel.tests))
        return 0
    total = sum(impact["durations"].values()) or 1.0
    count = "ALL" if sel.everything else len(sel.tests)
    print(f"{count} of {len(impact['tests'])} tests", file=sys.stderr)
    print(f"about {sel.seconds(impact['durations']):.0f}s of {total:.0f}s", file=sys.stderr)
    for r in sel.reasons:
        print(f"  {r}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
