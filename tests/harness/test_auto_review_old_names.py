"""Auto Review on a tool that was renamed: the reviewer reads a rule the user saved against the
tool's old name as this tool's (`tool_formerly_named`)."""

from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from typing import Any

import pytest

from atlas.harness import auto_review
from atlas.harness.auto_review import Excerpt, RuleSentences
from atlas.store.db import connect
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.side_calls import is_auto_review_call
from tests.harness.test_auto_review import (
    NO_RULES,
    SEND_TO_SAM,
    answer,
    reviewer_on,
    section,
)

pytestmark = pytest.mark.anyio


@pytest.fixture
def database() -> Iterator[Any]:
    with closing(connect()) as connection:
        yield connection


@pytest.mark.parametrize(
    ("tool", "rule", "formerly"),
    [
        ("Task", "Always allow subagent_spawn", ["subagent_spawn", "subagent_start"]),
        ("RunComputerCommand", "Always allow RunMacCommand", ["RunMacCommand", "mac_shell"]),
        ("ClickInComputerApp", "Always allow ClickInMacApp", ["ClickInMacApp", "mac_app_click"]),
    ],
)
async def test_a_rule_saved_against_a_tools_old_name_is_matched_by_the_tool_renamed(
    fake_openai: FakeOpenAI, database: Any, tool: str, rule: str, formerly: list[str]
) -> None:
    fake_openai.reply(answer(), when=is_auto_review_call)
    rules = RuleSentences(allow_automatically=(rule,), ask_first=())
    start = replace(SEND_TO_SAM, tool=tool, effect="changes", account=None)

    await auto_review.check(
        reviewer_on(fake_openai, database),
        start,
        Excerpt(user_messages=(), question_answers=(), atlas_messages=()),
        rules,
    )

    [body] = fake_openai.side_requests
    proposed = section(body, "proposed_tool_call")
    assert proposed["tool"] == tool
    # The reviewer reads the rule's old name as this tool's.
    assert proposed["tool_formerly_named"] == formerly
    policy = section(body, "trusted_auto_run_policy")["project_permissions"]["auto_run"]
    assert policy["allow_instructions"] == [rule]


async def test_a_tool_never_renamed_reaches_the_reviewer_with_no_old_names(
    fake_openai: FakeOpenAI, database: Any
) -> None:
    fake_openai.reply(answer(), when=is_auto_review_call)

    await auto_review.check(
        reviewer_on(fake_openai, database),
        SEND_TO_SAM,
        Excerpt(user_messages=(), question_answers=(), atlas_messages=()),
        NO_RULES,
    )

    [body] = fake_openai.side_requests
    assert "tool_formerly_named" not in section(body, "proposed_tool_call")
