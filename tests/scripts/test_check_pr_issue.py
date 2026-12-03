"""A PR's title starts with its Linear issue, or the check fails and says how to fix it."""

import pytest
from check_pr_issue import problem


@pytest.mark.parametrize(
    "title",
    ["ESO-155: a reply's To fills with whom it answers", "ESO-184 Dates read the same", "ESO-7"],
)
def test_a_title_that_starts_with_its_issue_passes(title: str) -> None:
    assert problem(title, "rowanvholland") is None


@pytest.mark.parametrize(
    "title",
    [
        "Plan: reset the Jordan Atlas test profile",
        "Fix ESO-155 the To field",  # the issue isn't first
        "eso-155: lower case",
        "ESO155: no dash",
        "",
    ],
)
def test_a_title_without_its_issue_first_fails_with_the_fix(title: str) -> None:
    found = problem(title, "sashaswamynathan-founder")
    assert found and "ESO-155:" in found and "AGENTS.md" in found


def test_a_bots_pr_needs_no_issue() -> None:
    assert problem("Update dependency vitest to v4", "renovate[bot]") is None
