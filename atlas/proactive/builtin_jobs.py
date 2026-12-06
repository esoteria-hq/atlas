"""Built-in jobs, by kind: what each runs. Their rows are added to every profile by migrations."""

from openai import AsyncOpenAI

from atlas.proactive.jobs import JobKind


def builtin_jobs(openai: AsyncOpenAI | None) -> dict[str, JobKind]:
    """Every built-in job's kind."""
    return {}
