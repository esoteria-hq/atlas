"""The memory upkeep, the skill review and the Lessons review as jobs the engine runs.

See docs/adr/2026-10-09-jobs-are-rows-not-timers.md."""

import logging
from datetime import timedelta

from atlas.api import engine_work
from atlas.api.background_loops import passed
from atlas.api.engine_clock import GLANCE, EngineClock
from atlas.api.engine_work import Concern, Every
from atlas.api.lessons_review import EVERY as LESSONS_EVERY
from atlas.api.lessons_review import LessonsReview
from atlas.api.skill_review import EVERY as REVIEW_EVERY
from atlas.api.skill_review import SkillReview
from atlas.api.wake_queue import IDLE_HEARTBEAT_EVERY, for_database
from atlas.connections.reach import Using
from atlas.harness import refinement_evaluator
from atlas.harness.memory_upkeep import EVERY as UPKEEP_EVERY
from atlas.harness.memory_upkeep import MemoryUpkeep
from atlas.proactive.jobs import Counts, JobKind
from atlas.proactive.worker import Worker
from atlas.store import lessons_review as lessons_records
from atlas.store import memory_upkeep as upkeep_records
from atlas.store import skill_review as review_records

logger = logging.getLogger(__name__)

_DEFAULT_PASS_EVERY = 0.5

_LEASE = timedelta(minutes=5)
# The longest a run may honestly take: the upkeep's side calls, each over at most 40,000 characters
# of the user's words and as much Glance text, never more than its `GLANCE_CALLS_A_RUN` a run, or
# the review's one over a week's requests; a call's own timeouts end it sooner.
LONGEST_RUN = timedelta(minutes=15)
# Seconds without a look finished after which either reads stalled on /health: past the longest a
# run may take, when the worker cuts it off.
STALLS_AFTER = LONGEST_RUN.total_seconds() + 5 * 60


def memory_upkeep(using: Using, upkeep: MemoryUpkeep) -> Worker:
    """The memory upkeep's worker, running its job every hour."""

    async def run(job_using: Using) -> Counts:
        counts = dict(await upkeep.run())
        try:
            eval_counts = refinement_evaluator.evaluate_pending(
                job_using.database, now=job_using.clock().timestamp()
            )
        except Exception:
            logger.exception("refinement evaluator pass failed")
        else:
            for key, value in eval_counts.items():
                if key != "held" and value > 0:
                    counts[f"refinement_{key}"] = value
        return counts

    kind = JobKind(run, LONGEST_RUN, lease=_LEASE, every=lambda: UPKEEP_EVERY)
    return _worker(using, upkeep_records.JOB, kind)


def skill_review(using: Using, review: SkillReview) -> Worker:
    """The skill review's worker, running its job every week."""

    async def run(_: Using) -> Counts:
        return await review.run()

    kind = JobKind(run, LONGEST_RUN, lease=_LEASE, every=lambda: REVIEW_EVERY)
    return _worker(using, review_records.JOB, kind)


def lessons_review(using: Using, review: LessonsReview) -> Worker:
    """The Lessons review's worker, running its job every week."""

    async def run(_: Using) -> Counts:
        return await review.run()

    kind = JobKind(run, LONGEST_RUN, lease=_LEASE, every=lambda: LESSONS_EVERY)
    return _worker(using, lessons_records.JOB, kind)


def concern(name: str, worker: Worker) -> Concern:
    """The concern looking for `worker`'s due job; when a `WakeQueue` owns the engine's database,
    sleeps until the job's `next_run_at` or a database/clock wake instead of polling twice a
    second."""

    def wait_seconds() -> float:
        wake = for_database(worker.database)
        if wake is None or engine_work.PASS_EVERY < _DEFAULT_PASS_EVERY:
            return engine_work.PASS_EVERY
        remaining = worker.seconds_until_due()
        if remaining is None:
            return IDLE_HEARTBEAT_EVERY
        return max(engine_work.PASS_EVERY, min(remaining, IDLE_HEARTBEAT_EVERY))

    return Concern(
        name,
        cadence=Every(
            wait_seconds,
            worker.look,
            failed=f"looking for the {name.replace('_', ' ')} failed",
            stalls_after=STALLS_AFTER,
            wake_on_event=True,
        ),
    )


def _worker(using: Using, job: str, kind: JobKind) -> Worker:
    return Worker(
        using.database,
        using.providers,
        EngineClock(using.clock, glance=min(GLANCE, engine_work.PASS_EVERY)),
        kinds={job: kind},
        ran=passed,
    )
