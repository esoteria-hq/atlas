"""The hourly memory upkeep (`memory.upkeep`, `harness.memory_upkeep`), the weekly skill review
(`skill.review`, `api.skill_review`) and the weekly Lessons review (`lessons.review`,
`api.lessons_review`) as jobs the engine runs: built-in rows in `jobs`, each run
recorded in `job_runs`, a failed one tried again after its backoff and a day of them the job's
stuck card, like every job (docs/adr/2026-10-09-jobs-are-rows-not-timers.md). Each runs on a worker
of its own, of its one kind, so an hour's model call never holds back a purchase or an offer on
the engine's other jobs' worker (`api.engine_jobs`); the engine's list of its own work
(`api.own_work`) looks for each every pass (`concern`), so a due pass starts within half a second
(.scratch/upkeep-job-rows/spec.md)."""

from datetime import timedelta

from atlas.api import engine_work
from atlas.api.background_loops import passed
from atlas.api.engine_clock import GLANCE, EngineClock
from atlas.api.engine_work import Concern, Every
from atlas.api.lessons_review import EVERY as LESSONS_EVERY
from atlas.api.lessons_review import LessonsReview
from atlas.api.skill_review import EVERY as REVIEW_EVERY
from atlas.api.skill_review import SkillReview
from atlas.connections.reach import Using
from atlas.harness.memory_upkeep import EVERY as UPKEEP_EVERY
from atlas.harness.memory_upkeep import MemoryUpkeep
from atlas.proactive.jobs import Counts, JobKind
from atlas.proactive.worker import Worker
from atlas.store import lessons_review as lessons_records
from atlas.store import memory_upkeep as upkeep_records
from atlas.store import skill_review as review_records

# How long a run of either stays held once the engine stops renewing it (it crashed; stopping, it
# lets go at once), as the engine's other jobs.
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

    async def run(_: Using) -> Counts:
        return await upkeep.run()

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
    """The concern looking for `worker`'s due job every pass; stopping, it cuts its run off and
    lets go of the job at once."""
    return Concern(
        name,
        cadence=Every(
            lambda: engine_work.PASS_EVERY,
            worker.look,
            failed=f"looking for the {name.replace('_', ' ')} failed",
            stalls_after=STALLS_AFTER,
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
