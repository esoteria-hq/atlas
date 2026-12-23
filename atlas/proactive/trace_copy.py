"""Copying Traces: every few seconds the engine sends what waits in the trace outbox to the user's
own Langfuse, oldest first
(docs/adr/2026-12-03-a-self-hosted-atlas-copies-traces-only-to-the-users-own-langfuse.md)."""

import asyncio
import hashlib
import logging
import sqlite3
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

import httpx

from atlas import config
from atlas.connections.reach import Using
from atlas.integrations.langfuse import Langfuse, LangfuseUnavailable
from atlas.langfuse_config import langfuse_settings
from atlas.proactive import trace_spans
from atlas.proactive.jobs import Counts
from atlas.store import desktop_beats, finished_work, run_marks, runs, trace_outbox, traces
from atlas.store.db import FREE_PAGES_AT_ONCE, give_back_free_pages, run_off_loop

logger = logging.getLogger(__name__)

_EACH_RUN = 50
# Seconds between the engine's copies.
EVERY = 5.0
# Local retention for job/side calls matches Atlas's own finished work (30 days); sessionless
# desktop beats keep their 90-day retention (`trace_outbox.KEPT_THERE`).
_LOCAL_KEEP_SECONDS = finished_work.KEEP_DAYS * 86400.0
# Run local retention pruning at most hourly instead of every 5-second copy tick.
_PRUNE_EVERY = 3600.0
_CLIENT_LIMITS = httpx.Limits(
    max_connections=10,
    max_keepalive_connections=5,
    keepalive_expiry=60.0,
)


type Copier = Callable[[Using], Awaitable[Counts]]


class _Copier:
    """Reusable Langfuse trace copier that keeps one `httpx.AsyncClient` alive across copy
    cycles on the same event loop and closes it cleanly when Langfuse is switched off or the
    copier is cancelled/closed."""

    def __init__(self, http: Callable[[], httpx.AsyncClient] | None = None) -> None:
        self._factory = http
        self._client: httpx.AsyncClient | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._looked_for_jobs_left = False
        self._last_pruned: float | None = None

    def _persistent_client(self) -> httpx.AsyncClient:
        loop = asyncio.get_running_loop()
        if self._client is None or self._client.is_closed or self._loop is not loop:
            self._client = (self._factory or _client)()
            self._loop = loop
        return self._client

    async def aclose(self) -> None:
        client, self._client, self._loop = self._client, None, None
        if client is not None and not client.is_closed:
            await client.aclose()

    async def __call__(self, using: Using) -> Counts:
        now = using.clock().timestamp()
        if (
            self._last_pruned is None
            or now - self._last_pruned >= _PRUNE_EVERY
            or now < self._last_pruned
        ):
            self._last_pruned = now
            await run_off_loop(using.database, lambda conn: _prune_local(conn, now))
        if not self._looked_for_jobs_left:
            profile = config.profile_name()
            left = await run_off_loop(
                using.database,
                lambda conn: trace_outbox.queue_jobs_left(
                    conn, lambda job_run_id: traces.job_trace_id(profile, job_run_id), now=now
                ),
            )
            if left:
                logger.warning("queued %d job runs a killed worker never queued for Langfuse", left)
            self._looked_for_jobs_left = True
        settings = await asyncio.to_thread(langfuse_settings)
        if settings is None:
            await self.aclose()
            return {"sent": 0, "failed": 0}
        client = self._persistent_client()
        labels = trace_spans.Labels(settings.environment, settings.release)
        try:
            return await _copy(using, Langfuse(settings, client), config.profile_name(), labels)
        except asyncio.CancelledError:
            await self.aclose()
            raise


def _prune_local(database: sqlite3.Connection, now: float) -> int:
    dropped = traces.drop_job_calls_before(database, now - _LOCAL_KEEP_SECONDS)
    dropped += desktop_beats.drop_sessionless_before(database, now - trace_outbox.KEPT_THERE)
    if dropped:
        while give_back_free_pages(database, pages=FREE_PAGES_AT_ONCE):
            pass
    return dropped


def copier(http: Callable[[], httpx.AsyncClient] | None = None) -> Copier:
    """One copy, made every `EVERY` seconds, reusing a persistent client `http` makes (by default
    one with a 30-second timeout and 60-second keep-alive)."""
    return _Copier(http)


class _MaybeTaken(Exception):
    """An export whose answer was lost: Langfuse files a span sent twice as two, so it is sent."""

    def __init__(self, trace_id: str, error: LangfuseUnavailable) -> None:
        super().__init__(str(error))
        self.trace_id = trace_id


async def _copy(
    using: Using, langfuse: Langfuse, profile: str, labels: trace_spans.Labels
) -> Counts:
    sent = failed = refused = uncertain = 0
    now = using.clock().timestamp()
    trace_outbox.queue_expired(using.database, now=now)
    trace_outbox.queue_side_calls(using.database, now=now)
    trace_outbox.queue_card_presses(using.database, now=now)
    for waiting in trace_outbox.due(using.database, now=now, limit=_EACH_RUN):
        try:
            await _send(using, langfuse, profile, labels, waiting)
        except _MaybeTaken as error:
            logger.warning(
                "Langfuse may or may not have taken %s item %s (trace %s), its answer lost: %s;"
                " counted as sent and never sent again, so Langfuse may be missing it",
                waiting.what,
                waiting.id,
                error.trace_id,
                error,
            )
            trace_outbox.sent(using.database, waiting)
            uncertain += 1
            break
        except LangfuseUnavailable as error:
            if error.refused:
                logger.warning("Langfuse refused %s %s: %s", waiting.what, waiting.id, error)
                trace_outbox.refuse(using.database, waiting, str(error), now=now)
                refused += 1
                continue
            trace_outbox.failed(using.database, waiting, str(error), now=now)
            failed += 1
            # Langfuse links a score that arrives before its trace, so items may go out of order.
            break
        except Exception as error:
            logger.exception("copying %s %s to Langfuse failed", waiting.what, waiting.id)
            trace_outbox.failed(
                using.database, waiting, f"{type(error).__name__}: {error}", now=now
            )
            failed += 1
            continue
        trace_outbox.sent(using.database, waiting)
        sent += 1
    return {"sent": sent, "failed": failed, "refused": refused, "uncertain": uncertain}


async def _export(
    langfuse: Langfuse,
    spans: trace_spans.Json,
    trace_id: str,
    fence: Callable[[trace_outbox.Outcome], None],
) -> None:
    outcome: trace_outbox.Outcome = "not_taken"
    try:
        await langfuse.send_spans(spans)
        outcome = "taken"
    except LangfuseUnavailable as error:
        if error.uncertain:
            outcome = "maybe_taken"
            raise _MaybeTaken(trace_id, error) from error
        outcome = "refused" if error.refused else "not_taken"
        raise
    finally:
        fence(outcome)


async def _send(
    using: Using,
    langfuse: Langfuse,
    profile: str,
    labels: trace_spans.Labels,
    waiting: trace_outbox.Waiting,
) -> None:
    database = using.database
    match waiting.what:
        case "run":
            run = runs.find(database, waiting.run_id or "")
            if run is not None:
                await _export(
                    langfuse,
                    trace_spans.run_spans(database, run, profile=profile, labels=labels),
                    run.id,
                    lambda outcome: trace_outbox.after_run_export(
                        database,
                        run.id,
                        run.id,
                        at=run.started_at,
                        now=using.clock().timestamp(),
                        uncertain=outcome == "maybe_taken",
                    ),
                )
        case "tool":
            await _card_press(using, langfuse, profile, labels, waiting)
        case "job":
            await _job(using, langfuse, profile, labels, waiting)
        case "coding_job" | "side":
            await _side(using, langfuse, profile, labels, waiting)
        case "delete":
            await langfuse.delete_dataset_items_from(waiting.trace_ids)
            await langfuse.delete_traces(waiting.trace_ids)
        case "expire":
            await langfuse.delete_traces(waiting.trace_ids)
        case "score":
            await _score(using, langfuse, waiting.run_id or "", waiting.mark or "")


async def _job(
    using: Using,
    langfuse: Langfuse,
    profile: str,
    labels: trace_spans.Labels,
    waiting: trace_outbox.Waiting,
) -> None:
    database = using.database
    found = traces.jobs_with_calls(database, job_run_id=waiting.job_run_id)
    if not found:
        return
    job = found[0]
    trace_id = traces.job_trace_id(profile, job.job_run_id)
    call_ids = [call.id for call in traces.job_calls(database, job.job_run_id)]
    await _export(
        langfuse,
        trace_spans.job_spans(database, job, profile=profile, labels=labels),
        trace_id,
        lambda outcome: trace_outbox.after_job_export(
            database,
            call_ids,
            trace_id,
            at=job.started_at,
            now=using.clock().timestamp(),
            uncertain=outcome == "maybe_taken",
        ),
    )


async def _side(
    using: Using,
    langfuse: Langfuse,
    profile: str,
    labels: trace_spans.Labels,
    waiting: trace_outbox.Waiting,
) -> None:
    database = using.database
    sending = trace_outbox.side_calls_waiting(database, waiting, now=using.clock().timestamp())
    if not sending:
        return
    if waiting.coding_job_id is not None:
        every = traces.coding_job_calls(database, waiting.coding_job_id)
        calls = [call for call in every if call.id in sending]
        if not calls:
            return
        trace_id = traces.coding_job_trace_id(profile, waiting.coding_job_id)
        spans = trace_spans.coding_job_spans(
            database,
            waiting.coding_job_id,
            calls,
            with_root=not trace_outbox.coding_job_copied(database, waiting.coding_job_id),
            profile=profile,
            labels=labels,
        )
    else:
        every = traces.side_calls(database, call_id=sending[0])
        if not every:
            return
        trace_id = trace_spans.side_trace_id(profile, sending[0])
        spans = trace_spans.side_spans(database, every[0], profile=profile, labels=labels)
    await _export(
        langfuse,
        spans,
        trace_id,
        lambda outcome: trace_outbox.after_side_export(
            database,
            waiting,
            sending,
            trace_id,
            at=every[0].started_at,
            now=using.clock().timestamp(),
            outcome=outcome,
        ),
    )


async def _card_press(
    using: Using,
    langfuse: Langfuse,
    profile: str,
    labels: trace_spans.Labels,
    waiting: trace_outbox.Waiting,
) -> None:
    database = using.database
    run = runs.find(database, waiting.run_id or "")
    tool = traces.tool_call(database, run.id, waiting.call_id or "") if run else None
    if run is None or tool is None:
        return
    await _export(
        langfuse,
        trace_spans.tool_spans(database, run, tool, profile=profile, labels=labels),
        run.id,
        lambda outcome: trace_outbox.after_tool_export(
            database,
            run.id,
            tool.call_id,
            at=run.started_at,
            now=using.clock().timestamp(),
            outcome=outcome,
        ),
    )


async def _score(using: Using, langfuse: Langfuse, run_id: str, name: str) -> None:
    run = runs.find(using.database, run_id)
    if run is None:
        return
    score_id = hashlib.sha256(f"{run_id}:{name}".encode()).hexdigest()[:32]
    value = run_marks.marks_of(using.database, run_id).get(name)
    if value is None:
        await langfuse.delete_score(score_id)
        return
    try:
        await langfuse.score(
            {
                "id": score_id,
                "traceId": run_id,
                "name": name,
                "value": value,
                "dataType": "BOOLEAN",
                "timestamp": datetime.fromtimestamp(run.started_at, UTC).isoformat(),
            }
        )
    finally:
        trace_outbox.after_run_export(
            using.database, run.id, run.id, at=run.started_at, now=using.clock().timestamp()
        )


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=30, limits=_CLIENT_LIMITS)
