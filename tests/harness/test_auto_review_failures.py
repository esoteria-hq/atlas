"""A failed Auto Review: a try that times out, fails or answers no verdict isn't tried again, and
the failure says what failed (`ReviewFailed.failure`), read from the model error's own kind."""

from collections.abc import Iterator
from contextlib import closing
from typing import Any, cast

import pytest

from atlas.harness import auto_review
from atlas.harness.auto_review import Excerpt, Reviewer, ReviewFailed
from atlas.harness.model_errors import (
    AllowanceUsedUp,
    ModelError,
    ModelNotSetUp,
    ModelTooSlow,
    UsedUpUntil,
    YourKeyNeeded,
)
from atlas.harness.openai_transport import ModelReply, ModelRequest, OpenAITransport
from atlas.store.db import connect
from atlas.tools.tool_context import ReviewFailure
from tests.fakes.fake_openai import FakeOpenAI, Hold
from tests.fakes.side_calls import is_auto_review_call
from tests.harness.test_auto_review import NO_RULES, SEND_TO_SAM, answer, reviewer_on

pytestmark = pytest.mark.anyio


@pytest.fixture
def database() -> Iterator[Any]:
    with closing(connect()) as connection:
        yield connection


async def test_a_review_that_times_out_fails_for_the_caller_to_make_a_card(
    fake_openai: FakeOpenAI, database: Any
) -> None:
    fake_openai.reply(Hold(), answer(), when=is_auto_review_call)
    excerpt = Excerpt(user_messages=("Email Sam the deck",), question_answers=(), atlas_messages=())

    verdict = await auto_review.check(
        reviewer_on(fake_openai, database, timeout_seconds=0.2), SEND_TO_SAM, excerpt, NO_RULES
    )

    assert verdict == ReviewFailed("timed_out")


@pytest.mark.parametrize(
    "first_try", ["error", "I think it's fine.", "MAYBE"], ids=["error", "prose", "no-decision"]
)
async def test_a_failed_or_unreadable_try_is_not_tried_again(
    fake_openai: FakeOpenAI, database: Any, first_try: str
) -> None:
    if first_try == "error":
        fake_openai.fail(500, when=is_auto_review_call)
    elif first_try == "MAYBE":
        fake_openai.reply(answer(decision="MAYBE"), when=is_auto_review_call)
    else:
        fake_openai.reply(first_try, when=is_auto_review_call)
    fake_openai.reply(answer(reason="Asked for."), when=is_auto_review_call)
    excerpt = Excerpt(user_messages=("Email Sam the deck",), question_answers=(), atlas_messages=())

    verdict = await auto_review.check(
        reviewer_on(fake_openai, database), SEND_TO_SAM, excerpt, NO_RULES
    )

    assert isinstance(verdict, ReviewFailed)
    assert len(fake_openai.side_requests) == 1


@pytest.mark.parametrize(
    ("failing", "failure"),
    [
        ("busy", "model_busy"),
        ("refused key", "model_unavailable"),
        ("server error", "model_error"),
        ("prose", "unreadable"),
    ],
)
async def test_a_failed_review_says_what_failed(
    fake_openai: FakeOpenAI, database: Any, failing: str, failure: ReviewFailure
) -> None:
    match failing:
        case "busy":
            fake_openai.fail(503, when=is_auto_review_call)
        case "refused key":
            fake_openai.fail(401, when=is_auto_review_call)
        case "server error":
            fake_openai.fail(500, when=is_auto_review_call)
        case _:
            fake_openai.reply("I think it's fine.", when=is_auto_review_call)
    excerpt = Excerpt(user_messages=("Email Sam the deck",), question_answers=(), atlas_messages=())

    verdict = await auto_review.check(
        reviewer_on(fake_openai, database), SEND_TO_SAM, excerpt, NO_RULES
    )

    assert verdict == ReviewFailed(failure)


class _Failing:
    model = "gpt-6-luna"

    def __init__(self, error: ModelError) -> None:
        self.error = error

    async def reply(self, _request: ModelRequest) -> ModelReply:
        raise self.error


@pytest.mark.parametrize(
    ("error", "failure"),
    [
        (ModelError("took too long", status=408), "timed_out"),
        (ModelError("gateway timed out", status=504), "timed_out"),
        (ModelTooSlow(), "timed_out"),
        (ModelNotSetUp("not set up", cause="no key in the key file"), "model_unavailable"),
        (YourKeyNeeded("save your key", cause="the user's key was refused"), "model_unavailable"),
        (AllowanceUsedUp(), "allowance_used_up"),
        (
            UsedUpUntil(
                "used up for today", plan="Gemini", resets_at=1_791_536_400.0, now=1_791_532_800.0
            ),
            "used_up_today",
        ),
    ],
)
async def test_a_failed_model_call_names_what_the_user_can_do_about_it(
    database: Any, error: ModelError, failure: ReviewFailure
) -> None:
    reviewer = Reviewer(cast(OpenAITransport, _Failing(error)), "low", database)
    excerpt = Excerpt(user_messages=("Email Sam the deck",), question_answers=(), atlas_messages=())

    verdict = await auto_review.check(reviewer, SEND_TO_SAM, excerpt, NO_RULES)

    assert verdict == ReviewFailed(failure)
