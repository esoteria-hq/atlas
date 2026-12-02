"""`atlas langfuse check`: from the server, a canary run that Atlas's own span builder made goes to
Esoteria's Langfuse and is read back with its user, session, environment, release and token
buckets; a score, a test set item and the trace itself are written and removed. Each step says
whether it passed, and nothing the check made is left there."""

import asyncio
from typing import Any

import httpx

from atlas.integrations.langfuse import Langfuse
from atlas.langfuse_check import Step, check
from atlas.langfuse_config import LangfuseSettings
from tests.fakes.fake_langfuse import ADDRESS, PUBLIC_KEY, SECRET_KEY, FakeLangfuse

type Json = dict[str, Any]

STEPS = [
    "the canary run is taken",
    "it reads back with its user, session, environment, release and token buckets",
    "a score is written, read back and deleted",
    "a test set item is saved, read back and deleted",
    "the canary is deleted and gone",
]


async def _no_wait(_seconds: float) -> None:
    await asyncio.sleep(0)


def _checked(fake: FakeLangfuse) -> list[Step]:
    async def run() -> list[Step]:
        async with fake.client() as http:
            langfuse = Langfuse(LangfuseSettings(ADDRESS, PUBLIC_KEY, SECRET_KEY), http)
            return await check(langfuse, release="abc123", wait=_no_wait)

    return asyncio.run(run())


def test_every_step_passes_against_a_langfuse_that_takes_what_atlas_sends() -> None:
    fake = FakeLangfuse()

    steps = _checked(fake)

    assert [(step.name, step.passed) for step in steps] == [(name, True) for name in STEPS]
    [trace_id] = fake.traces()
    assert fake.deleted == [trace_id]
    assert fake.scores == [] and all(not items for items in fake.datasets.values())


class _ForgetsReleases(FakeLangfuse):
    """A Langfuse that files every span without the release it was sent with."""

    def observations(self, request: httpx.Request) -> list[Json]:
        return [{**seen, "release": None} for seen in super().observations(request)]


def test_a_step_langfuse_gets_wrong_fails_by_name_and_the_rest_still_run() -> None:
    fake = _ForgetsReleases()

    steps = _checked(fake)

    failed = [step for step in steps if not step.passed]
    assert [step.name for step in failed] == [STEPS[1]]
    assert "release" in failed[0].why
    assert len(steps) == len(STEPS) and fake.deleted


def test_a_langfuse_that_isnt_there_fails_the_first_step_and_says_why() -> None:
    fake = FakeLangfuse()
    fake.down = True

    steps = _checked(fake)

    assert not steps[0].passed and "503" in steps[0].why
