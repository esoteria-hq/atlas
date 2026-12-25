"""A run's compaction written ahead of need: once its next request passes 70% of the limit, one
background call summarizes the history, and the run applies the summary at its next model call
instead of waiting for the limit. Owned by the run's `RunContext`, which closes it when the run
ends (`aclose`)."""

import asyncio
import logging
from collections.abc import AsyncIterator
from typing import TYPE_CHECKING

from atlas.harness import conversation_notes, window_read
from atlas.harness.compression import Compaction, CompressionPlan, Compressor, PreparedCompaction
from atlas.harness.events import Compacted, Compacting
from atlas.harness.loop_history import model_request
from atlas.harness.openai_transport import ModelError, ModelRequest

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext

logger = logging.getLogger(__name__)


class AsyncCompactor:
    """At most one background summary of one run's session."""

    def __init__(self) -> None:
        self._job: asyncio.Task[PreparedCompaction | None] | None = None
        # The newest message each tried plan covered: a plan that failed or went stale isn't tried
        # again until the history grows past it.
        self._tried: set[int] = set()

    @property
    def running(self) -> bool:
        """Whether a summary is being written or waits to be applied."""
        return self._job is not None

    def maybe_start(
        self,
        compressor: Compressor,
        session_id: str,
        request: ModelRequest | None = None,
        *,
        cap: int | None = None,
    ) -> bool:
        """Start the background summary when none is going and the request is past 70% of the
        limit. True when it started."""
        if self._job is not None:
            return False
        plan = (
            compressor.plan_early(session_id, request=request, cap=cap)
            if cap is not None
            else compressor.plan_early(session_id, request=request)
        )
        if plan is None or (through := plan.compacted[-1].id) in self._tried:
            return False
        self._tried.add(through)
        self._job = asyncio.get_running_loop().create_task(
            _prepare(compressor, session_id, plan), name=f"early compaction {session_id}"
        )
        return True

    def consume_ready(self, compressor: Compressor, session_id: str) -> Compaction | None:
        """Apply the summary when it is finished, at once; None when it isn't, or failed."""
        if self._job is None or not self._job.done():
            return None
        return self._applied(compressor, session_id)

    async def await_or_cancel(self, compressor: Compressor, session_id: str) -> Compaction | None:
        """The limit is reached with a summary going: wait for it rather than ask for a second,
        then apply it. None when it failed or went stale. Stopping the wait leaves the summary
        going for `aclose`."""
        if self._job is None:
            return None
        await asyncio.wait({self._job})
        return self._applied(compressor, session_id)

    async def aclose(self) -> None:
        """The run ends: the summary going is cancelled and waited out."""
        job, self._job = self._job, None
        if job is None:
            return
        job.cancel()
        await asyncio.gather(job, return_exceptions=True)

    def _applied(self, compressor: Compressor, session_id: str) -> Compaction | None:
        job, self._job = self._job, None
        if job is None or job.cancelled() or (prepared := job.result()) is None:
            return None
        try:
            return compressor.apply_prepared(session_id, prepared)
        except ModelError as error:
            logger.warning(
                "early compaction rejected session=%s status=%s", session_id, error.status
            )
            return None


async def _prepare(
    compressor: Compressor, session_id: str, plan: CompressionPlan
) -> PreparedCompaction | None:
    # A background summary's failure never reaches the run: at the limit it compresses as before.
    try:
        return await compressor.prepare(session_id, plan, reuse_prefix=True)
    except Exception as error:  # noqa: BLE001 - a background summary never fails the run
        logger.warning("early compaction failed session=%s: %s", session_id, error)
        return None


async def compress_due(
    run: "RunContext", *, grace: bool = False, cap: int | None = None
) -> AsyncIterator[Compacting | Compacted]:
    """Compress the history first when the run's next call would reach the threshold: with the
    summary begun at 70% when it is ready, or by waiting for it; a failed compression is logged
    and the call goes as it is."""
    early = run.async_compactor
    try:
        if (done := early.consume_ready(run.compressor, run.session_id)) is None:
            request = model_request(run, grace=grace)
            # Read-only vision sends just the new press. Keep the session available for
            # a contextual follow-up instead of launching a competing summary job here.
            if window_read.current_frame_only(request, run.connection):
                return
            plan = (
                run.compressor.plan(run.session_id, request=request, cap=cap)
                if cap is not None
                else run.compressor.plan(run.session_id, request=request)
            )
            if plan is None:
                if not grace and run.tool_answers is None:
                    early.maybe_start(run.compressor, run.session_id, request, cap=cap)
                return
            if early.running:
                yield Compacting()
                done = await early.await_or_cancel(run.compressor, run.session_id)
            if done is None:
                async for event in compress(run, plan):
                    yield event
                return
        yield _compacted(run, done)
    except ModelError as error:
        logger.warning("compression failed session=%s status=%s", run.session_id, error.status)


async def compress(
    run: "RunContext", plan: CompressionPlan
) -> AsyncIterator[Compacting | Compacted]:
    """Prune the history, or summarize it, as the plan says."""
    if run.compressor.try_prune(run.session_id, plan):
        return
    yield Compacting()
    compaction = await run.compressor.compress(run.session_id, plan)
    if compaction is not None:
        yield _compacted(run, compaction)


def _compacted(run: "RunContext", compaction: Compaction) -> Compacted:
    run.instructions = compaction.instructions
    conversation_notes.after_summary(run)
    return Compacted(compaction.compacted_through)
