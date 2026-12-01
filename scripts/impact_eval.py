"""Does running only the impacted tests still catch bugs? Measure it with mutants.

    python scripts/impact_eval.py --map impact-map.json --mutants 15 --out impact-eval.json

Each mutant is one small, realistic bug in app code, on a line some test runs:
a flipped comparison (== to !=, < to <=), `and` to `or`, or a `raise` removed.
For each, the full suite runs (stopping at the first failure); a mutant the full
suite doesn't catch is skipped, since nothing could catch it. Then only the tests
`impact.py select` picks for that change run. The report says how often the
selection caught what the full suite caught, and how much time it took.
"""

from __future__ import annotations

import argparse
import ast
import json
import random
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from impact import ROOT, git, select  # noqa: E402

FLIPS = {ast.Eq: "!=", ast.NotEq: "==", ast.Lt: "<=", ast.LtE: "<", ast.Gt: ">=", ast.GtE: ">"}
TIMEOUT = 600


def candidates(path: str, ran: dict[str, list[int]]) -> list[tuple[int, str, str]]:
    """(line, old text, new text) for each one-line mutation on a line some test ran."""
    source = (ROOT / path).read_text(encoding="utf-8")
    lines = source.splitlines()
    out = []
    for node in ast.walk(ast.parse(source)):
        line = getattr(node, "lineno", None)
        if line is None or str(line) not in ran or line != getattr(node, "end_lineno", line):
            continue
        text = lines[line - 1]
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in FLIPS:
            seg = ast.get_source_segment(source, node)
            left = ast.get_source_segment(source, node.left)
            right = ast.get_source_segment(source, node.comparators[0])
            if seg and left and right and text.count(seg) == 1:
                flipped = f"{left} {FLIPS[type(node.ops[0])]} {right}"
                out.append((line, text, text.replace(seg, flipped)))
        elif (
            isinstance(node, ast.BoolOp)
            and isinstance(node.op, ast.And)
            and text.count(" and ") == 1
        ):
            out.append((line, text, text.replace(" and ", " or ")))
        elif isinstance(node, ast.Raise) and text.strip().startswith("raise "):
            indent = text[: len(text) - len(text.lstrip())]
            out.append((line, text, f"{indent}pass  # mutant: raise removed"))
    return out


def run(tests: list[str] | None) -> tuple[bool, float]:
    """(caught, seconds). tests=None runs everything."""
    args = [sys.executable, "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider", "--no-header"]
    args += tests if tests else []
    start = time.monotonic()
    try:
        # pytest with node ids from the map; nothing from outside this repo.
        proc = subprocess.run(  # noqa: S603
            args, cwd=ROOT, capture_output=True, text=True, timeout=TIMEOUT
        )
        caught = proc.returncode != 0
    except subprocess.TimeoutExpired:
        caught = True  # a hang fails CI too
    return caught, time.monotonic() - start


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--map", default="impact-map.json")
    p.add_argument("--mutants", type=int, default=15)
    p.add_argument("--seed", type=int, default=2026)
    p.add_argument("--out", default="impact-eval.json")
    args = p.parse_args()
    impact = json.loads(Path(args.map).read_text(encoding="utf-8"))
    if git("status", "--porcelain", "--", "app"):
        sys.exit("app/ has uncommitted changes; mutants need a clean tree")

    pool = [(f, *c) for f, ran in impact["lines"].items() for c in candidates(f, ran)]
    random.Random(args.seed).shuffle(pool)
    results: list[dict[str, Any]] = []
    for path, line, old, new in pool:
        if len(results) >= args.mutants:
            break
        file = ROOT / path
        original = file.read_text(encoding="utf-8")
        lines = original.split("\n")
        lines[line - 1] = new
        file.write_text("\n".join(lines), encoding="utf-8")
        try:
            diff = git("diff", "--unified=0", "--no-color", "--", path)
            sel = select(impact, diff, base_source=lambda p: git("show", f"HEAD:{p}"))
            full_caught, full_s = run(None)
            if not full_caught:
                print(f"skip  {path}:{line} (the full suite doesn't catch it)", flush=True)
                continue
            if not sel.tests:
                sel_caught, sel_s = False, 0.0
            else:
                sel_caught, sel_s = run(None if sel.everything else sel.tests)
        finally:
            file.write_text(original, encoding="utf-8")
        results.append(
            {
                "where": f"{path}:{line}",
                "change": f"{old.strip()}  ->  {new.strip()}",
                "selected": "all" if sel.everything else len(sel.tests),
                "caught_by_selection": sel_caught,
                "full_seconds": round(full_s, 1),
                "selected_seconds": round(sel_s, 1),
            }
        )
        print(json.dumps(results[-1]), flush=True)

    caught = sum(r["caught_by_selection"] for r in results)
    summary = {
        "mutants": len(results),
        "caught_by_full_suite": len(results),
        "caught_by_selection": caught,
        "full_seconds_total": round(sum(r["full_seconds"] for r in results), 1),
        "selected_seconds_total": round(sum(r["selected_seconds"] for r in results), 1),
        "results": results,
    }
    Path(args.out).write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    print(f"{caught} of {len(results)} caught by the selection", flush=True)
    return 0 if caught == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
