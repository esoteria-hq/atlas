"""Built-in jobs, by kind: what each runs. Their rows are added to every profile by migrations.

None is left: the Rolodex's reading is a run of Atlas's own the engine starts
(`atlas.api.rolodex_reading`), and a job row of a kind no longer here is never claimed."""

from openai import AsyncOpenAI

from atlas.proactive.jobs import JobKind


def builtin_jobs(openai: AsyncOpenAI | None) -> dict[str, JobKind]:
    """Every built-in job's kind."""
    return {}
