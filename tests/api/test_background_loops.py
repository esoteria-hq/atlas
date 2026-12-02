"""Forget everything's stop of the engine's loops (`BackgroundLoops.paused`): no run of any loop
begins while a pause holds, two pauses back to back included; the work a pass handed to a task
of its own stops with it; and a loop that won't stop turns the pause away rather than hang it
(docs/adr/2026-11-09-forget-everything-holds-new-work.md)."""

import asyncio

import pytest

from atlas.api import background_loops
from atlas.api.background_loops import BackgroundLoops, NotStopped, part_of_pass
from atlas.one_off_tasks import ForgetEverythingRuns

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def _turns(count: int = 20) -> None:
    """Let every task the event loop has ready run, `count` times over."""
    for _ in range(count):
        await asyncio.sleep(0)


async def test_no_run_begins_in_a_pause_that_follows_another_at_once() -> None:
    loops = BackgroundLoops()
    began: list[bool] = []
    pausing = False

    async def run() -> None:
        began.append(pausing)
        await asyncio.Event().wait()

    supervised = loops.start("watch", run)
    await _turns()
    async with loops.paused():
        pass
    pausing = True
    async with loops.paused():
        await _turns()
    pausing = False
    await _turns()
    supervised.cancel()
    await asyncio.gather(supervised, return_exceptions=True)

    assert began == [False, False]


async def test_work_a_pass_handed_to_a_task_of_its_own_stops_with_the_loop() -> None:
    loops = BackgroundLoops()
    handed: list[asyncio.Task[object]] = []

    async def run() -> None:
        handed.append(asyncio.create_task(asyncio.Event().wait()))
        part_of_pass(handed[-1])
        await asyncio.Event().wait()

    supervised = loops.start("pickup", run)
    await _turns()
    async with loops.paused():
        stopped = handed[0].cancelled()
    supervised.cancel()
    await asyncio.gather(supervised, *handed, return_exceptions=True)

    assert stopped


async def test_a_loop_that_wont_stop_turns_the_pause_away_and_the_loops_go_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(background_loops, "STOPS_WITHIN", 0.05)
    loops = BackgroundLoops()
    let_go = asyncio.Event()
    others: list[str] = []

    async def stubborn() -> None:
        while not let_go.is_set():
            try:
                await let_go.wait()
            except asyncio.CancelledError:
                continue
        await asyncio.Event().wait()  # let go: a loop that stops when told

    async def other() -> None:
        others.append("began")
        await asyncio.Event().wait()

    supervised = [loops.start("stubborn", stubborn), loops.start("other", other)]
    await _turns()
    ran_under_it = False
    with pytest.raises(NotStopped, match="stubborn"):
        async with loops.paused():
            ran_under_it = True
    await _turns()
    let_go.set()
    await _turns()
    for each in supervised:
        each.cancel()
    await asyncio.gather(*supervised, return_exceptions=True)

    assert not ran_under_it
    assert others == ["began", "began"]


async def test_forget_everything_stops_the_one_off_tasks_that_read_and_starts_again_what_must() -> (
    None
):
    loops = BackgroundLoops()
    one_offs = loops.one_offs
    began: list[str] = []
    again: list[str] = []

    async def waits(kind: str) -> None:
        began.append(kind)
        await asyncio.Event().wait()

    transcript = one_offs.spawn("transcript", waits("transcript"), again=lambda: again.append("t"))
    action = one_offs.spawn("card_action", waits("card_action"))
    await _turns()
    async with loops.paused():
        overview = one_offs.spawn("overview", waits("overview"), again=lambda: again.append("o"))
        await _turns()
        assert transcript.cancelled() and overview.cancelled()
        assert not action.done()
        assert again == []
    await one_offs.aclose()

    # The overview, started during the pause, never began; each cut off starts again after it.
    assert began == ["transcript", "card_action"]
    assert again == ["t", "o"]
    assert action.cancelled()


async def test_forget_everything_waits_only_for_a_card_action_writing_the_users_data() -> None:
    loops = BackgroundLoops()
    one_offs = loops.one_offs
    wrote: list[str] = []
    let_go = asyncio.Event()

    async def writes() -> None:
        async with one_offs.writing():
            await let_go.wait()
            wrote.append("before")
        # A later look at whether it went: it writes nothing, so nothing waits for it.
        await asyncio.Event().wait()

    async def waits_on_a_run() -> None:
        # An Allow carried on once the run that made the card ends: it writes nothing meanwhile.
        await asyncio.Event().wait()

    writing = one_offs.spawn("card_action", writes())
    waiting = one_offs.spawn("card_action", waits_on_a_run())
    await _turns()
    asyncio.get_running_loop().call_later(0.05, let_go.set)
    async with loops.paused():
        # The write ended before anything ran under the pause; the waits go on untouched.
        assert wrote == ["before"] and not writing.done()
        assert not waiting.done()
        late = one_offs.spawn("card_action", writes())
        await _turns()
        assert isinstance(late.exception(), ForgetEverythingRuns)
    await one_offs.aclose()

    assert wrote == ["before"]


async def test_the_engines_stop_cancels_every_one_off_task_and_starts_none_after() -> None:
    loops = BackgroundLoops()
    began: list[str] = []

    async def waits(kind: str) -> None:
        began.append(kind)
        await asyncio.Event().wait()

    going = loops.one_offs.spawn("card_action", waits("card_action"))
    await _turns()
    await loops.one_offs.aclose()
    late = loops.one_offs.spawn("title", waits("title"), again=lambda: began.append("again"))
    await _turns()

    assert going.cancelled() and late.cancelled()
    assert began == ["card_action"]


async def test_a_one_off_task_that_wont_stop_turns_the_pause_away_by_its_kind(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(background_loops, "STOPS_WITHIN", 0.05)
    loops = BackgroundLoops()
    let_go = asyncio.Event()

    async def stubborn() -> None:
        while not let_go.is_set():
            try:
                await let_go.wait()
            except asyncio.CancelledError:
                continue

    loops.one_offs.spawn("write_up_reading", stubborn())
    await _turns()
    with pytest.raises(NotStopped, match="write_up_reading"):
        async with loops.paused():
            pass
    let_go.set()
    await _turns()
    await loops.one_offs.aclose()


async def test_a_loop_that_never_pauses_goes_on_through_forget_everything() -> None:
    loops = BackgroundLoops()
    ticks: list[int] = []

    async def run() -> None:
        while True:
            ticks.append(len(ticks))
            await asyncio.sleep(0)

    supervised = loops.start("outbound_watchdog", run, pauses=False)
    await _turns()
    async with loops.paused():
        before = len(ticks)
        await _turns()
        during = len(ticks) - before
    supervised.cancel()
    await asyncio.gather(supervised, return_exceptions=True)

    assert during > 0, "a loop that tells systemd the engine is alive kept going while paused"
