"""Copying Traces: every few seconds the engine sends what waits in the trace outbox to the
user's own Langfuse, oldest first. It is no job, so it adds no job run every few seconds. No run
waits on it: while Langfuse is away, Traces wait and go later; with no Langfuse set up, nothing is
sent and nothing is lost
(docs/adr/2026-12-03-a-self-hosted-atlas-copies-traces-only-to-the-users-own-langfuse.md)."""

import hashlib
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

import httpx

from atlas import config
from atlas.connections.reach import Using
from atlas.integrations.langfuse import Langfuse, LangfuseUnavailable
from atlas.langfuse_config import langfuse_settings
from atlas.proactive import trace_spans
from atlas.proactive.jobs import Counts
from atlas.store import desktop_beats, run_marks, runs, trace_outbox, traces

logger = logging.getLogger(__name__)

# At most this many things one copy sends, so a copy is never held up long.
_EACH_RUN = 50
# Seconds between the engine's copies.
EVERY = 5.0


type Copier = Callable[[Using], Awaitable[Counts]]


def copier(http: Callable[[], httpx.AsyncClient] | None = None) -> Copier:
    """One copy, made every `EVERY` seconds, on a client `http` makes (by default one with a
    30-second timeout)."""

    looked_for_jobs_left: list[bool] = []

    async def copy(using: Using) -> Counts:
        # Job runs' calls have no session: they last 90 days whether or not they are copied.
        now = using.clock().timestamp()
        traces.drop_job_calls_before(using.database, now - trace_outbox.KEPT_THERE)
        desktop_beats.drop_sessionless_before(using.database, now - trace_outbox.KEPT_THERE)
        if not looked_for_jobs_left:
            # Once a process: the job runs the one before it was killed during.
            profile = config.profile_name()
            left = trace_outbox.queue_jobs_left(
                using.database, lambda job_run_id: traces.job_trace_id(profile, job_run_id), now=now
            )
            if left:
                logger.warning("queued %d job runs a killed worker never queued for Langfuse", left)
            looked_for_jobs_left.append(True)
        settings = langfuse_settings()
        if settings is None:
            return {"sent": 0, "failed": 0}
        async with (http or _client)() as client:
            labels = trace_spans.Labels(settings.environment, settings.release)
            return await _copy(using, Langfuse(settings, client), config.profile_name(), labels)

    return copy


class _MaybeTaken(Exception):
    """An export went out and its answer was lost: Langfuse may have taken it, and since it
    files a span sent twice as two, it counts as sent."""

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
            # Never sent again (its spans were noted copied by its fence), and counted.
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
            # Langfuse is struggling: this copy stops, as for one away.
            break
        except LangfuseUnavailable as error:
            if error.refused:
                # Malformed as it is: set aside for `atlas trace outbox`, holding up nothing.
                logger.warning("Langfuse refused %s %s: %s", waiting.what, waiting.id, error)
                trace_outbox.refuse(using.database, waiting, str(error), now=now)
                refused += 1
                continue
            # Certainly not taken, or a deletion, an expiry or a score, which is the same however
            # often it goes: tried again later.
            trace_outbox.failed(using.database, waiting, str(error), now=now)
            failed += 1
            # Langfuse is away: this copy stops. The failed item waits for its own retry, and the
            # next copy sends what is due before it, so items may arrive out of order (a score
            # before its trace, which Langfuse links when the trace comes).
            break
        except Exception as error:
            # A fault of Atlas's own in this one item (a Trace it can't read back): it waits for
            # its own retry, longer each time, and what is behind it goes on. The alarm on the
            # oldest waiting copy says so within the hour.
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
    """Send an export of `trace_id`'s spans, then fence it with how it went, however it went.
    Raises LangfuseUnavailable when Langfuse certainly didn't take it, and _MaybeTaken when it
    may have."""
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
            # A run whose session went before it was sent has nothing left to send.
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
            # The user's deletion wins over a test set: an item made from it goes too.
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
    """A job run's model calls as a trace of their own."""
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
    """A coding job's calls never copied, into its one trace (its root span with the first), or
    a lone side call as its own trace. Calls gone with their chat or Forget everything send
    nothing."""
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
    """A card's press kept in its run's Trace, alone into the run's trace; a run gone with its
    session sends nothing."""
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
    """The run's mark as it is now, as a score on its trace (its id and time fixed, so a changed
    mark replaces it); a mark taken off deletes it. A run gone with its session sends nothing."""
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
    return httpx.AsyncClient(timeout=30)
