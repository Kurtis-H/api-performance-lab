"""Fail when the mutation score drops below a floor (docs/mutation-testing.md).

    python scripts/mutation_score.py --floor 95

Reads `mutmut results --all true`. The score is killed / (killed + survived +
timed out); mutants with no test are reported but don't count, since mutmut
only tries the tests configured in pyproject.toml. Equivalent mutants (changes
that can't alter behavior, such as the case of an email header name) are listed
in docs/mutation-testing.md and counted as survivors: the floor allows for them.
"""

from __future__ import annotations

import argparse
import collections
import subprocess
import sys


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--floor", type=float, required=True, help="lowest passing score, in %")
    args = parser.parse_args()
    out = subprocess.run(
        ["mutmut", "results", "--all", "true"],  # noqa: S607 - the installed dev tool
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    counts: collections.Counter[str] = collections.Counter()
    survivors = []
    for line in out.splitlines():
        name, _, status = line.strip().rpartition(": ")
        counts[status] += 1
        if status in ("survived", "timeout"):
            survivors.append(name)
    killed, survived = counts["killed"], counts["survived"] + counts["timeout"]
    total = killed + survived
    score = 100 * killed / total if total else 0.0
    print(f"{killed} killed, {survived} survived, {counts['no tests']} with no test")
    print(f"mutation score {score:.1f}% (floor {args.floor:.0f}%)")
    for name in survivors:
        print(f"  survived: {name}")
    return 0 if score >= args.floor else 1


if __name__ == "__main__":
    sys.exit(main())
