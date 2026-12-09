"""A message sent to a stuck model call cuts it short, never one still answering
(docs/adr/2026-11-07-a-message-sent-to-a-stuck-model-call-cuts-it-short.md)."""

import asyncio
from collections.abc import AsyncGenerator

import pytest

from atlas.harness import control
from atlas.harness.control import CallCancelled, RunControl
from atlas.harness.model_call_limits import Silence
from tests.waits import HANG_GUARD

pytestmark = pytest.mark.anyio

STUCK = 0.2


@pytest.fixture(autouse=True)
def short_stuck(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(control, "STUCK_SECONDS", STUCK)


async def _call(
    run: RunControl, events: list[tuple[float, Silence]], then: float
) -> AsyncGenerator[str]:
    for wait, silence in events:
        await asyncio.sleep(wait)
        run.heard(silence)
        yield silence
    await asyncio.sleep(then)
    yield "done"


async def _parts(run: RunControl, events: list[tuple[float, Silence]], then: float) -> list[str]:
    return [part async for part in run.model_call(_call(run, events, then), cut_when_stuck=True)]


async def test_a_correction_cuts_short_a_call_silent_past_the_stuck_time() -> None:
    run = RunControl()
    calling = asyncio.create_task(_parts(run, [(0.0, "idle")], then=STUCK * 10))
    await asyncio.sleep(0.01)
    correction = run.correct("Globex first")

    with pytest.raises(CallCancelled):
        await asyncio.wait_for(calling, HANG_GUARD)
    assert correction.status == "redirected"


async def test_a_correction_waits_for_a_call_still_answering() -> None:
    run = RunControl()
    answering: list[tuple[float, Silence]] = [(STUCK / 2, "idle")] * 6
    calling = asyncio.create_task(_parts(run, answering, then=0.0))
    await asyncio.sleep(0.01)
    correction = run.correct("Globex first")

    assert await calling == ["idle"] * 6 + ["done"]
    assert correction.status == "steered"


async def test_a_correction_waits_for_a_model_thinking_quietly() -> None:
    run = RunControl()
    calling = asyncio.create_task(_parts(run, [(0.0, "thinking")], then=STUCK * 3))
    await asyncio.sleep(0.01)
    correction = run.correct("Globex first")

    assert await calling == ["thinking", "done"]
    assert correction.status == "steered"


async def test_a_redirect_correction_cuts_short_an_answering_call_immediately() -> None:
    run = RunControl()
    answering: list[tuple[float, Silence]] = [(STUCK / 2, "idle")] * 6
    calling = asyncio.create_task(_parts(run, answering, then=0.0))
    await asyncio.sleep(0.01)
    correction = run.correct("Globex first", redirect=True)

    with pytest.raises(CallCancelled):
        await asyncio.wait_for(calling, HANG_GUARD)
    assert correction.status == "redirected"


async def test_a_redirect_correction_cuts_short_a_model_thinking_quietly_immediately() -> None:
    run = RunControl()
    calling = asyncio.create_task(_parts(run, [(0.0, "thinking")], then=STUCK * 10))
    await asyncio.sleep(0.01)
    correction = run.correct("Globex first", redirect=True)

    with pytest.raises(CallCancelled):
        await asyncio.wait_for(calling, HANG_GUARD)
    assert correction.status == "redirected"


async def test_a_call_without_the_cut_waits_however_long_it_is_silent() -> None:
    run = RunControl()

    async def call() -> AsyncGenerator[str]:
        await asyncio.sleep(STUCK * 3)
        yield "done"

    calling = asyncio.create_task(_collect(run.model_call(call())))
    await asyncio.sleep(0.01)
    correction = run.correct("Globex first")

    assert await calling == ["done"]
    assert correction.status == "steered"


async def _collect(parts: AsyncGenerator[str]) -> list[str]:
    return [part async for part in parts]
