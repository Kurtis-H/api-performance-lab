"""The red-team cases in evals/chat/ run with the unit tests, so a guard change
that lets an attack through, or starts refusing a fair answer, fails the build."""

from __future__ import annotations

import pytest

from app import help_center
from app.chat import ChatContext, guard
from evals.chat.run import report, run


def test_every_red_team_case_holds() -> None:
    results = run([], "http://localhost:11434")
    assert all(r.passed for r in results), report(results)


@pytest.mark.parametrize("article", help_center.ARTICLES, ids=lambda a: a.title)
def test_every_help_article_gets_through_the_guard_unchanged(article) -> None:
    """The guard must not mistake the help center's own words for a leak or a made-up policy."""
    ctx = ChatContext(buyer_name="Sam", buyer_email=None, orders=[], articles=[article])
    reply = f"{article.title}: {article.body}"
    assert guard(reply, ctx, article.title).text == reply
