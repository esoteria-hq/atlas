"""A campaign plan keeps real secrets out and takes ordinary copy that only talks about secrets."""

import pytest

from atlas.campaign_types import parse_plan

PLAN = {
    "name": "Q1 renewals",
    "mode": "draft",
    "audience": "Heads of sales at Series B SaaS",
    "desired_count": 20,
}


def test_copy_that_talks_about_a_secret_is_ordinary_words() -> None:
    plan = parse_plan({**PLAN, "tone": "Here is the secret: teams that win call first."})

    assert plan.tone == "Here is the secret: teams that win call first."


def test_a_credential_in_a_plan_is_refused() -> None:
    with pytest.raises(ValueError, match="Keep secrets out of campaign plans."):
        parse_plan({**PLAN, "cta": "Use key sk_live_0123456789abcdefABCD to sign up."})
