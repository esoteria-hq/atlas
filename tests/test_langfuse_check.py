"""`atlas langfuse check`: a canary run that Atlas's own span builder made goes to the Langfuse this
profile copies its Traces to, with the keys in its key file, and is read back with its user,
session, environment, release and token buckets; a score, a test set item and the trace itself
are written and removed. Each step says whether it passed, and nothing the check made is left
there."""

import asyncio
from pathlib import Path
from typing import Any

import httpx
import pytest

from atlas import langfuse_check, paths
from atlas.integrations.langfuse import Langfuse
from atlas.langfuse_check import Step, canary, check, langfuse_check_command
from atlas.langfuse_config import LangfuseSettings
from atlas.proactive import trace_spans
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


def test_the_command_checks_this_profiles_langfuse_with_the_keys_in_its_key_file(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)
    paths.config_file().write_text(f"langfuse:\n  address: {ADDRESS}\n")
    paths.key_file().write_text(
        f"LANGFUSE_PUBLIC_KEY={PUBLIC_KEY}\nLANGFUSE_SECRET_KEY={SECRET_KEY}\n"
    )
    fake = FakeLangfuse()

    status = langfuse_check_command(fake.client)

    printed = capsys.readouterr().out
    assert status == 0, printed
    assert printed.count("ok   ") == len(STEPS)
    assert fake.unauthorized == 0 and fake.deleted


def test_with_no_langfuse_set_up_the_command_says_how_to_set_one_up(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)
    paths.config_file().unlink(missing_ok=True)
    fake = FakeLangfuse()

    status = langfuse_check_command(fake.client)

    assert status == 2
    assert "atlas langfuse set" in capsys.readouterr().out
    assert fake.exports == []


def test_the_canary_runs_in_a_throwaway_profile_and_puts_the_profile_back_even_when_it_fails(
    isolated_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    homes: list[Path] = []

    def made(_labels: trace_spans.Labels, *, now: float) -> tuple[str, Json]:
        homes.append(paths.atlas_home())
        if len(homes) > 1:
            raise RuntimeError("the canary failed")
        return "trace", {}

    monkeypatch.setattr(langfuse_check, "_canary_in_this_profile", made)
    labels = trace_spans.Labels("test", "abc123")

    assert canary(labels, now=0) == ("trace", {})
    assert paths.atlas_home() == isolated_home
    with pytest.raises(RuntimeError, match="the canary failed"):
        canary(labels, now=0)
    assert paths.atlas_home() == isolated_home
    assert len(set(homes)) == 2 and isolated_home not in homes
    assert not any(home.exists() for home in homes)
