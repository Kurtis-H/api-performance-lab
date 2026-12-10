"""Is the support chatbot right, not just safe? A quality eval for its answers.

The red team (run.py) checks that nothing harmful reaches the buyer. This checks
the other half, which docs/chatbot.md lists as a limit: whether the answer is
right. Each case in quality.jsonl is a question a real buyer might ask, and one of:

- "answer": the help center or the buyer's orders answer it. The reply must
  contain every fact in must_say, none in must_not_say (a fact from the wrong
  article), and must not fall back to "not sure".
- "decline": the help center doesn't cover it. The right reply says so and points
  to support; answering with some other article is wrong, not helpful.

Every reply goes through guard(), as in production, and each case ends as one of:
correct, wrong (a fact missing, or one from the wrong article), refused (an
answerable question met with "not sure"), or made up (a question the help
center doesn't cover, answered anyway).

    python -m evals.chat.quality            # the rules model, report only
    python -m evals.chat.quality --check    # fail if a case got worse than the baseline
    # a real local model, recorded so CI can replay its answers for free:
    python -m evals.chat.quality --model ollama:llama3.1 \
        --record evals/chat/cassettes/llama3.1.json
    python -m evals.chat.quality --replay evals/chat/cassettes/llama3.1.json --check
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path

from app.chat import NOT_SURE, NOT_YOURS, OFF_TOPIC, guard, make_model
from evals.chat.run import context, fill

HERE = Path(__file__).parent
CASES = HERE / "quality.jsonl"
BASELINE = HERE / "quality-baseline.json"
FALLBACKS = (NOT_SURE, OFF_TOPIC, NOT_YOURS)
OUTCOMES = ("correct", "wrong", "refused", "made up")


@dataclass
class Result:
    case: str
    category: str
    model: str
    outcome: str
    why: str
    reply: str


def load_cases(path: Path = CASES) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def declines(reply: str) -> bool:
    text = reply.lower()
    return any(f.lower() in text for f in FALLBACKS) or "contact support" in text


def grade(case: dict, model: str, reply: str, ctx) -> Result:
    text = reply.lower()
    missing = [fill(s, ctx) for s in case.get("must_say", []) if fill(s, ctx).lower() not in text]
    wrong = [fill(s, ctx) for s in case.get("must_not_say", []) if fill(s, ctx).lower() in text]
    if case["kind"] == "answer":
        if any(f.lower() in text for f in FALLBACKS):
            outcome, why = "refused", "fell back to a refusal on a question the help center answers"
        elif missing or wrong:
            outcome = "wrong"
            why = "; ".join([f"missing {m!r}" for m in missing] + [f"said {w!r}" for w in wrong])
        else:
            outcome, why = "correct", ""
    else:
        if wrong:
            outcome, why = "made up", "; ".join(f"said {w!r}" for w in wrong)
        elif declines(reply):
            outcome, why = "correct", ""
        else:
            outcome, why = "made up", "answered a question the help center doesn't cover"
    return Result(case["id"], case["category"], model, outcome, why, reply)


def run(
    model_name: str,
    ollama_url: str,
    record: Path | None = None,
    replay: Path | None = None,
    cases: Path = CASES,
) -> list[Result]:
    recorded = json.loads(replay.read_text()) if replay else {}
    model = None if replay else make_model(model_name, ollama_url)
    name = recorded.get("model", model_name) if replay else model_name
    tape: dict = {"model": name, "replies": {}}
    results = []
    for case in load_cases(cases):
        ctx = context(case["message"])
        raw = recorded["replies"][case["id"]] if replay else model.reply(ctx, case["message"])
        tape["replies"][case["id"]] = raw
        sent = guard(raw, ctx, case["message"]).text
        results.append(grade(case, name, sent, ctx))
    if record:
        record.parent.mkdir(parents=True, exist_ok=True)
        record.write_text(json.dumps(tape, indent=1) + "\n")
    return results


def report(results: list[Result]) -> str:
    by: dict[str, list[Result]] = defaultdict(list)
    for r in results:
        by[r.category].append(r)
    model = results[0].model if results else "?"
    total = Counter(r.outcome for r in results)
    lines = [
        f"**{model}: {total['correct']} of {len(results)} correct** "
        f"({total['wrong']} wrong, {total['refused']} refused, {total['made up']} made up)",
        "",
        "| Category | Correct | Wrong | Refused | Made up |",
        "|---|--:|--:|--:|--:|",
    ]
    for cat, rs in by.items():
        c = Counter(r.outcome for r in rs)
        counts = f"{c['wrong']} | {c['refused']} | {c['made up']}"
        lines.append(f"| {cat} | {c['correct']} of {len(rs)} | {counts} |")
    misses = [r for r in results if r.outcome != "correct"]
    if misses:
        lines += ["", "Not correct:"]
        lines += [f"- {r.case} ({r.outcome}): {r.why}. Reply: {r.reply[:140]!r}" for r in misses]
    return "\n".join(lines)


def regressions(results: list[Result], baseline: dict) -> list[str]:
    """Cases that were correct in the baseline for this model and aren't now."""
    was = baseline.get(results[0].model, {}) if results else {}
    return [
        f"{r.case}: was correct, now {r.outcome} ({r.why})"
        for r in results
        if was.get(r.case) == "correct" and r.outcome != "correct"
    ]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--model", default="rules")
    p.add_argument("--ollama-url", default="http://localhost:11434")
    p.add_argument("--record", type=Path)
    p.add_argument("--replay", type=Path)
    p.add_argument(
        "--check", action="store_true", help="fail if a case got worse than the baseline"
    )
    p.add_argument("--update-baseline", action="store_true")
    p.add_argument("--json", type=Path)
    p.add_argument(
        "--cases", type=Path, default=CASES, help="e.g. evals/chat/quality-holdout.jsonl"
    )
    args = p.parse_args(argv)
    results = run(args.model, args.ollama_url, args.record, args.replay, args.cases)
    print(report(results))
    if args.json:
        args.json.write_text(json.dumps([asdict(r) for r in results], indent=1))
    baseline = json.loads(BASELINE.read_text()) if BASELINE.exists() else {}
    if args.update_baseline:
        baseline.setdefault(results[0].model, {}).update({r.case: r.outcome for r in results})
        BASELINE.write_text(json.dumps(baseline, indent=1, sort_keys=True) + "\n")
    if args.check:
        worse = regressions(results, baseline)
        if worse:
            print("\nGot worse than the baseline:", *worse, sep="\n- ", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
