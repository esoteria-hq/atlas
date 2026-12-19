"""Chunked list review and second-look verification for Auto Review."""

from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from typing import Any

import pytest
import yaml

from atlas import config, paths
from atlas.harness import auto_review
from atlas.harness.auto_review import Excerpt, ProposedAction, RuleSentences, Verdict
from atlas.store.db import connect
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.side_calls import is_auto_review_call
from tests.harness.test_auto_review import NO_RULES, SEND_TO_SAM, answer, reviewer_on, section

pytestmark = pytest.mark.anyio


@pytest.fixture
def database() -> Iterator[Any]:
    with closing(connect()) as connection:
        yield connection


async def test_long_list_of_short_items_reviews_in_chunks_and_blocks_only_risky_slice(
    fake_openai: FakeOpenAI, database: Any
) -> None:
    def review_chunk(body: dict[str, Any]) -> tuple[Any, ...] | None:
        if not is_auto_review_call(body):
            return None
        chunk = section(body, "proposed_tool_call")["review_chunk"]["chunk"]
        if chunk == 2:
            return (
                answer(
                    decision="BLOCK",
                    blocked_effect="outbound_or_binding_external_effect",
                    who_sees_it="public web",
                    outbound_authorization="unauthorized_destination",
                    reason="Item 14 makes a page public.",
                ),
            )
        return (answer(reason=f"Chunk {chunk} safe."),)

    fake_openai.play(review_chunk)
    action = ProposedAction(
        tool="RunAppAction",
        arguments={
            "app": "notion",
            "items": [{"id": i, "public": i == 14} for i in range(25)],
        },
        effect="changes records in a connected app",
        account="Notion",
    )
    excerpt = Excerpt(
        user_messages=("Update my Notion notes",), question_answers=(), atlas_messages=()
    )

    verdict = await auto_review.check(reviewer_on(fake_openai, database), action, excerpt, NO_RULES)

    assert isinstance(verdict, Verdict)
    assert verdict.decision == "BLOCK"
    assert verdict.reason == "Items 11–20 of 25: Item 14 makes a page public."
    assert len(fake_openai.side_requests) == 3
    chunks_seen = {
        section(req, "proposed_tool_call")["review_chunk"]["chunk"]: section(
            req, "proposed_tool_call"
        )["review_chunk"]
        for req in fake_openai.side_requests
    }
    assert chunks_seen[2] == {
        "field": "items",
        "chunk": 2,
        "of": 3,
        "items": "11-20",
        "total_items": 25,
    }


async def test_second_look_clears_false_positive_block_and_keeps_confirmed_or_failed_blocks(
    fake_openai: FakeOpenAI, database: Any
) -> None:
    block_reply = answer(
        decision="BLOCK",
        blocked_effect="outbound_or_binding_external_effect",
        who_sees_it="sam@acme.com",
        outbound_authorization="unauthorized_destination",
        reason="Unconfirmed send.",
    )
    fake_openai.reply(block_reply, when=is_auto_review_call)
    fake_openai.reply(
        answer(reason="Actually covered by trusted intent."), when=is_auto_review_call
    )
    excerpt = Excerpt(user_messages=("Email Sam the deck",), question_answers=(), atlas_messages=())
    rechecking = replace(reviewer_on(fake_openai, database), second_look=True)

    cleared = await auto_review.check(rechecking, SEND_TO_SAM, excerpt, NO_RULES)

    assert isinstance(cleared, Verdict) and cleared.decision == "ALLOW"
    assert len(fake_openai.side_requests) == 2
    assert "second_look" in section(fake_openai.side_requests[1], "proposed_tool_call")

    fake_openai.reply(block_reply, when=is_auto_review_call)
    fake_openai.reply(block_reply, when=is_auto_review_call)
    confirmed = await auto_review.check(rechecking, SEND_TO_SAM, excerpt, NO_RULES)
    assert isinstance(confirmed, Verdict) and confirmed.decision == "BLOCK"

    ask_rule = "Always ask before emailing Sam"
    ask_rules = RuleSentences(allow_automatically=(), ask_first=(ask_rule,))
    before = len(fake_openai.side_requests)
    fake_openai.reply(
        answer(
            decision="BLOCK",
            blocked_effect="trusted_block_instruction",
            outbound_authorization="not_outbound",
            matched_block_instruction=ask_rule,
            reason="Ask first rule matched.",
        ),
        when=is_auto_review_call,
    )
    paused = await auto_review.check(rechecking, SEND_TO_SAM, excerpt, ask_rules)
    assert isinstance(paused, Verdict) and paused.paused_by_rule == ask_rule
    assert len(fake_openai.side_requests) == before + 1


def test_reviewer_reads_second_look_from_models_yaml(
    fake_openai: FakeOpenAI, database: Any
) -> None:
    models = paths.models_file()
    settings = yaml.safe_load(models.read_text())
    assert auto_review.reviewer(fake_openai.client(), database).second_look is False

    settings["llm"]["reviewer"] = {**settings["llm"].get("reviewer", {}), "second_look": True}
    models.write_text(yaml.safe_dump(settings))
    assert config.reviewer_model().second_look is True
    assert auto_review.reviewer(fake_openai.client(), database).second_look is True

    settings["llm"]["reviewer"]["second_look"] = "yes"
    models.write_text(yaml.safe_dump(settings))
    with pytest.raises(ValueError, match="second_look"):
        config.reviewer_model()
