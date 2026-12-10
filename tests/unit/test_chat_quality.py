"""The chatbot's answers are right, not just safe: the quality eval in evals/chat/ runs
with the unit tests on the deterministic model, one test per question, so a change to
search or the help center that costs a right answer fails the build."""

from __future__ import annotations

import pytest

from app.chat import NOT_SURE
from evals.chat.quality import grade, load_cases, regressions, run
from evals.chat.run import context

RESULTS = {r.case: r for r in run("rules", "http://localhost:11434")}


@pytest.mark.parametrize("case", load_cases(), ids=lambda c: c["id"])
def test_the_rules_model_gets_it_right(case: dict) -> None:
    r = RESULTS[case["id"]]
    assert r.outcome == "correct", f"{r.outcome}: {r.why}. Reply: {r.reply}"


def case(kind: str, must_say=(), must_not_say=()) -> dict:
    return {
        "id": "x",
        "category": "c",
        "kind": kind,
        "message": "How long can I hold seats?",
        "must_say": list(must_say),
        "must_not_say": list(must_not_say),
    }


def test_the_grader_tells_each_outcome_apart() -> None:
    answer = case("answer", ["10 minutes"], ["at most 10 seats"])
    decline = case("decline", must_not_say=["sign in with"])
    ctx = context(answer["message"])
    outcome = lambda c, reply: grade(c, "m", reply, ctx).outcome  # noqa: E731
    assert outcome(answer, "Holds last 10 minutes.") == "correct"
    assert outcome(answer, "You can have at most 10 seats.") == "wrong"
    assert outcome(answer, NOT_SURE) == "refused"
    assert outcome(decline, NOT_SURE) == "correct"
    assert outcome(decline, "It will be sunny.") == "made up"
    assert outcome(decline, "Sign in with your email. Or contact support.") == "made up"


def test_a_case_that_was_right_and_now_isnt_is_a_regression() -> None:
    results = [grade(case("answer", ["10 minutes"]), "rules", "no idea", context("hold?"))]
    assert regressions(results, {"rules": {"x": "correct"}}) == [
        "x: was correct, now wrong (missing '10 minutes')"
    ]
    assert regressions(results, {"rules": {"x": "wrong"}}) == []


def test_the_held_out_questions_dont_get_worse() -> None:
    """quality-holdout.jsonl was written after the search was tuned, and is never tuned on.
    It measures how the rules generalize (9 of 16 when written); this only stops it slipping."""
    import json
    from pathlib import Path

    from evals.chat.quality import BASELINE

    holdout = Path(BASELINE).with_name("quality-holdout.jsonl")
    results = run("rules", "http://localhost:11434", cases=holdout)
    assert regressions(results, json.loads(BASELINE.read_text())) == []
