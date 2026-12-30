"""ResponseStream streams held Reasoning items that also emit summary or reasoning_text events."""

import asyncio
import itertools
from typing import Any

import pytest

from tests.fakes.fake_openai_stream import Reasoning, Reply, ResponseStream, Usage
from tests.fakes.holds import Hold


@pytest.mark.parametrize(
    ("request_body", "part", "expected_middle"),
    [
        (
            {"model": "gpt-6-luna", "reasoning": {"summary": "auto"}},
            Reasoning("enc-1", summary=("thinking",)),
            "response.reasoning_summary_text.delta",
        ),
        (
            {"model": "kimi-k3.1-pro"},
            Reasoning("enc-1", summary=("thinking",), plain=True),
            "response.reasoning_summary_text.delta",
        ),
        (
            {"model": "deepseek-flash"},
            Reasoning("enc-1", summary=("thinking",), as_text=True),
            "response.reasoning_text.delta",
        ),
    ],
)
def test_held_reasoning_with_summary_or_text_emits_all_events(
    request_body: dict[str, Any],
    part: Reasoning,
    expected_middle: str,
) -> None:
    hold = Hold()
    held_part = Reasoning(
        part.encrypted_content,
        hold=hold,
        summary=part.summary,
        plain=part.plain,
        as_text=part.as_text,
    )
    stream = ResponseStream(
        request_body, Reply((held_part,), Usage()), itertools.count(1), holder=None
    )

    async def collect() -> list[dict[str, Any]]:
        collected: list[dict[str, Any]] = []
        iterator = stream.events()
        async for event in iterator:
            collected.append(event)
            if event["type"] == "response.output_item.added":
                hold.release()
        return collected

    events = asyncio.run(collect())
    types = [event["type"] for event in events]
    assert "response.output_item.added" in types
    assert expected_middle in types
    assert "response.output_item.done" in types
    assert types.index("response.output_item.added") < types.index(expected_middle)
    assert types.index(expected_middle) < types.index("response.output_item.done")
