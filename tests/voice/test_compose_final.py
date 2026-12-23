"""A preliminary recognition must never authorize a Compose action on its own."""

import asyncio
from typing import Literal

import pytest

from atlas.voice.whole_takes import A_SECOND, WholeTakeStream
from tests.waits import HANG_GUARD


@pytest.mark.anyio
@pytest.mark.parametrize("kind", ["compose", "dictation"])
async def test_blank_final_does_not_turn_a_partial_into_a_command(
    kind: Literal["compose", "dictation"],
) -> None:
    prefix = "Check the Calendar checkbox."
    heard = asyncio.Event()

    async def recognize(pcm: bytes) -> str:
        return prefix if len(pcm) == A_SECOND else ""

    async def partial(words: str) -> None:
        if words == prefix:
            heard.set()

    stream = WholeTakeStream(
        recognize, partial, by="test", sent=False, kind=kind, take_id="two-clauses"
    )
    await stream.send(bytes([1]) * A_SECOND)
    await asyncio.wait_for(heard.wait(), timeout=HANG_GUARD)
    await stream.send(bytes([2]) * A_SECOND)
    assert await stream.finish() == ("" if kind == "compose" else prefix)
