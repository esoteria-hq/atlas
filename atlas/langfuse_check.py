"""`atlas langfuse check`: proves, from the server, what Atlas relies on in Esoteria's Langfuse. A
canary run made in a throwaway profile and built by Atlas's own span builder is sent and read
back with its user, session, environment, release and token buckets; a score and a test set item
are written, read back and deleted; the canary is deleted and confirmed gone. Everything it makes
is in the `conformance` environment and removed, whichever steps fail, but the empty `conformance`
test set its item goes in, which Langfuse's API can't delete and every check reuses
(.scratch/langfuse-live/spec.md, The machine)."""

import asyncio
import json
import os
import tempfile
import time
import uuid
from collections.abc import Awaitable, Callable
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx

from atlas import paths, trace_profiles
from atlas.integrations.langfuse import Langfuse, LangfuseUnavailable
from atlas.langfuse_config import LangfuseSettings, langfuse_settings
from atlas.proactive import trace_spans
from atlas.release import release as running_release
from atlas.store import runs, traces
from atlas.store.db import connect
from atlas.store.sessions import create_session
from atlas.store.usage import Usage

type Json = dict[str, Any]
type Wait = Callable[[float], Awaitable[None]]

PROFILE = "conformance"
ENVIRONMENT = "conformance"
_MODEL = "gpt-6-luna"
# The canary's one model call: 80 uncached and 20 cached input tokens, 12 out of which 4 reasoned.
_USED = Usage(input_tokens=80, cached_tokens=20, output_tokens=12, reasoning_tokens=4)
_BUCKETS = {"input": 80, "input_cached_tokens": 20, "output": 8, "output_reasoning_tokens": 4}
# How long Langfuse may take to file what it was sent, and to carry out a deletion.
_FILED_WITHIN = 120.0
_DELETED_WITHIN = 1200.0
_EVERY = 5.0


@dataclass(frozen=True)
class Step:
    name: str
    passed: bool
    why: str = ""


def langfuse_check_command() -> int:
    """Run the check against the server's Langfuse (its record, else this profile's config) with
    the server's keys; print each step; 0 when all passed."""
    trace_profiles.server_keys()
    settings = _server_settings()
    if settings is None:
        print("No Langfuse to check: no address (profilectl langfuse-address) or keys (set-key).")
        return 2
    steps = asyncio.run(_checked(settings))
    for step in steps:
        print(("ok   " if step.passed else "FAIL ") + step.name)
        if step.why:
            print(f"     {step.why}")
    return 0 if all(step.passed for step in steps) else 1


def _server_settings() -> LangfuseSettings | None:
    settings = langfuse_settings()
    try:
        address = json.loads(paths.LANGFUSE_RECORD.read_text())["address"]
    except (OSError, ValueError, KeyError):
        return settings
    public_key = os.environ.get("LANGFUSE_PUBLIC_KEY")
    secret_key = os.environ.get("LANGFUSE_SECRET_KEY")
    if not public_key or not secret_key:
        return None
    return LangfuseSettings(str(address).rstrip("/"), public_key, secret_key, ENVIRONMENT)


async def _checked(settings: LangfuseSettings) -> list[Step]:
    async with httpx.AsyncClient(timeout=30) as http:
        return await check(Langfuse(settings, http), release=running_release(), wait=asyncio.sleep)  # noqa: TID251 - a developer command, stamped with real time


async def check(langfuse: Langfuse, *, release: str, wait: Wait) -> list[Step]:
    """Each step in order, whether it passed and, when not, why; `wait` sleeps between reads."""
    trace_id, export = canary(trace_spans.Labels(ENVIRONMENT, release), now=time.time())  # noqa: TID251 - a developer command, stamped with real time
    score_id, item_id = uuid.uuid4().hex, f"conformance-{trace_id}"
    steps: list[Step] = []

    async def step(name: str, proves: Callable[[], Awaitable[str | None]]) -> None:
        try:
            why = await proves()
        except LangfuseUnavailable as error:
            why = str(error)
        steps.append(Step(name, why is None, why or ""))

    async def taken() -> str | None:
        await langfuse.send_spans(export)
        return None

    async def read_back() -> str | None:
        seen = await _until(lambda: langfuse.observations(trace_id), 3, _FILED_WITHIN, wait)
        return _mismatch(seen, release) if seen else "Langfuse never filed the canary's 3 spans"

    async def scored() -> str | None:
        await langfuse.score(_score(score_id, trace_id))
        if not await _until(lambda: langfuse.scores(score_id), 1, _FILED_WITHIN, wait):
            return "the score was taken but never read back"
        await langfuse.delete_score(score_id)
        deadline = time.monotonic() + _FILED_WITHIN  # real clock: a developer command's time limit
        while await langfuse.scores(score_id):
            if time.monotonic() > deadline:  # real clock: a developer command's time limit
                return "the score was deleted but is still there"
            await wait(_EVERY)
        return None

    async def saved() -> str | None:
        await langfuse.save_dataset_item(_item(item_id, trace_id))
        if await langfuse.dataset_item(item_id) is None:
            return "the item was taken but isn't there"
        await langfuse.delete_dataset_item(item_id)
        return None if await langfuse.dataset_item(item_id) is None else "the item wasn't deleted"

    async def gone() -> str | None:
        await langfuse.delete_traces([trace_id])
        # real clock: a developer command's time limit
        deadline = time.monotonic() + _DELETED_WITHIN
        while await langfuse.observations(trace_id):
            if time.monotonic() > deadline:  # real clock: a developer command's time limit
                return f"the canary was still there {_DELETED_WITHIN / 60:.0f} minutes later"
            await wait(_EVERY)
        return None

    await step("the canary run is taken", taken)
    await step(
        "it reads back with its user, session, environment, release and token buckets", read_back
    )
    await step("a score is written, read back and deleted", scored)
    await step("a test set item is saved, read back and deleted", saved)
    await step("the canary is deleted and gone", gone)
    await _clean_up(langfuse, trace_id, score_id, item_id, deleted=steps[-1].passed)
    return steps


def canary(labels: trace_spans.Labels, *, now: float) -> tuple[str, Json]:
    """A run of one model call and one tool call, made in a throwaway profile and exported as
    every run's Trace is; returns its trace id and the export."""
    previous = os.environ.get("ATLAS_HOME")
    with tempfile.TemporaryDirectory() as home:
        os.environ["ATLAS_HOME"] = home
        try:
            return _canary_in_this_profile(labels, now=now)
        finally:
            if previous is None:
                os.environ.pop("ATLAS_HOME", None)
            else:
                os.environ["ATLAS_HOME"] = previous


def _canary_in_this_profile(labels: trace_spans.Labels, *, now: float) -> tuple[str, Json]:
    with closing(connect()) as database:
        session_id = f"conformance-{uuid.uuid4().hex[:12]}"
        create_session(database, session_id, source="chat", model=_MODEL, now=now)
        run = runs.begin(
            database,
            session_id=session_id,
            task_id=None,
            trigger="chat",
            toolset="chat",
            surface="chat",
            prompt_version="conformance",
            model=_MODEL,
            now=now,
        )
        token = runs.current.set(run)
        try:
            begun = traces.begin(None, {"model": _MODEL, "input": []}, model=_MODEL, now=now)
            traces.ended(
                begun,
                status="answered",
                output=traces.Output(text="Checked."),
                usage=_USED,
                first_token_at=None,
                now=now + 1,
            )
            traces.tool_called(
                database,
                call_id="call-conformance",
                name="UpdateMemory",
                arguments="{}",
                output="{}",
                ok=True,
                summary="checked",
                started_at=now,
                now=now + 1,
            )
        finally:
            runs.current.reset(token)
        runs.end(database, run.id, ending="answered", detail=None, usage=_USED, now=now + 2)
        ended = runs.find(database, run.id)
        assert ended is not None
        return run.id, trace_spans.run_spans(database, ended, profile=PROFILE, labels=labels)


async def _until(
    read: Callable[[], Awaitable[list[Json]]], count: int, within: float, wait: Wait
) -> list[Json]:
    """What `read` returns once it holds `count`, or the last it returned when `within` ran out."""
    deadline = time.monotonic() + within  # real clock: a developer command's time limit
    seen = await read()
    # real clock: a developer command's time limit
    while len(seen) < count and time.monotonic() < deadline:
        await wait(_EVERY)
        seen = await read()
    return seen


def _mismatch(seen: list[Json], release: str) -> str | None:
    """What the canary's spans, as Langfuse filed them, got wrong; None when nothing."""
    expected = {"userId": PROFILE, "environment": ENVIRONMENT, "release": release}
    for observation in seen:
        for field, value in expected.items():
            if observation.get(field) != value:
                return f"a span's {field} is {observation.get(field)!r}, not {value!r}"
        if not observation.get("sessionId"):
            return "a span has no session"
    generations = [each for each in seen if str(each.get("type")).upper() == "GENERATION"]
    if len(generations) != 1:
        return f"{len(generations)} generations, not 1"
    buckets = dict(generations[0].get("usageDetails") or {})
    total = buckets.pop("total", None)
    if buckets != _BUCKETS or total not in (None, sum(_BUCKETS.values())):
        return f"the generation's token buckets are {generations[0].get('usageDetails')}"
    return None


def _score(score_id: str, trace_id: str) -> Json:
    return {
        "id": score_id,
        "traceId": trace_id,
        "name": "conformance",
        "value": 1,
        "dataType": "BOOLEAN",
        "environment": ENVIRONMENT,
        "timestamp": datetime.now(UTC).isoformat(),  # noqa: TID251 - a developer command, stamped with real time
    }


def _item(item_id: str, trace_id: str) -> Json:
    return {
        "id": item_id,
        "datasetName": "conformance",
        "sourceTraceId": trace_id,
        "input": {"canary": trace_id},
        "expectedOutput": "Checked.",
    }


async def _clean_up(
    langfuse: Langfuse, trace_id: str, score_id: str, item_id: str, *, deleted: bool
) -> None:
    """Remove whatever a failed step left; what is gone already is fine."""
    for remove in (
        lambda: langfuse.delete_score(score_id),
        lambda: langfuse.delete_dataset_item(item_id),
        *(() if deleted else (lambda: langfuse.delete_traces([trace_id]),)),
    ):
        try:
            await remove()
        except LangfuseUnavailable:
            continue
