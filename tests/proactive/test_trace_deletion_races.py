"""A deletion wins even when a Langfuse export finishes after its first deletion was drained."""

import asyncio
import json
from contextlib import closing, nullcontext
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from atlas import paths, trace_sets
from atlas.connections.reach import Using
from atlas.harness.openai_transport import ModelRequest, OpenAITransport
from atlas.integrations.langfuse import Langfuse, LangfuseUnavailable
from atlas.integrations.providers import Providers
from atlas.proactive import trace_copy
from atlas.store import jobs, run_marks, runs, trace_outbox, traces
from atlas.store.db import connect
from atlas.store.sessions import Message, delete_session
from atlas.store.usage import Usage
from tests.api.test_test_sets import SETTINGS, saved_then_rerun
from tests.fakes.clock import MovableClock
from tests.fakes.fake_langfuse import ADDRESS, PUBLIC_KEY, SECRET_KEY, FakeLangfuse
from tests.fakes.fake_openai import FakeOpenAI
from tests.trace_command_cases import ANSWER, chat
from tests.waits import HANG_GUARD


class HeldLangfuse(FakeLangfuse):
    def __init__(self, *, uncertain: bool, score: bool = False, dataset: bool = False) -> None:
        super().__init__()
        self.entered = asyncio.Event()
        self.release = asyncio.Event()
        self.live: set[str] = set()
        self.uncertain = uncertain
        self.score = score
        self.dataset = dataset

    def client(self) -> httpx.AsyncClient:
        async def handle(request: httpx.Request) -> httpx.Response:
            export = request.url.path.endswith("/otel/v1/traces")
            writing_score = (
                self.score and request.method == "POST" and request.url.path == "/api/public/scores"
            )
            writing_dataset = (
                self.dataset
                and request.method == "POST"
                and request.url.path == "/api/public/dataset-items"
            )
            held = (
                (export and not self.score and not self.dataset) or writing_score or writing_dataset
            )
            if held:
                self.entered.set()
                await asyncio.wait_for(self.release.wait(), timeout=HANG_GUARD)
            response = self._handle(request)
            if response.is_success:
                if export:
                    body = json.loads(request.content)
                    self.live.update(
                        span["traceId"]
                        for resource in body["resourceSpans"]
                        for scope in resource["scopeSpans"]
                        for span in scope["spans"]
                    )
                if self.uncertain and held:
                    raise httpx.ReadError(
                        "The export arrived but its reply was lost", request=request
                    )
                if request.method == "DELETE" and request.url.path == "/api/public/traces":
                    deleted = set(json.loads(request.content)["traceIds"])
                    self.live.difference_update(deleted)
                    self.scores = [
                        score for score in self.scores if score["traceId"] not in deleted
                    ]
            return response

        return httpx.AsyncClient(transport=httpx.MockTransport(handle))


@pytest.mark.parametrize("experiment", [False, True])
@pytest.mark.parametrize("uncertain", [False, True])
def test_session_deletion_is_requeued_after_an_inflight_export(
    fake_openai: FakeOpenAI,
    monkeypatch: pytest.MonkeyPatch,
    experiment: bool,
    uncertain: bool,
) -> None:
    paths.config_file().write_text(f"profile: dana\nlangfuse:\n  address: {ADDRESS}\n")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", PUBLIC_KEY)
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", SECRET_KEY)
    fake_openai.reply(ANSWER)
    session = chat(fake_openai, "When does Acme renew?")
    if experiment:
        fake_openai.reply("March again.")
    langfuse = HeldLangfuse(uncertain=uncertain)

    async def race() -> None:
        with closing(connect()) as database:
            [run] = runs.recent(database)
            using = Using(database, Providers(), lambda: datetime.now(UTC))
            copy = trace_copy.copier(http=langfuse.client)

            async def export() -> None:
                if experiment:
                    await saved_then_rerun(langfuse, fake_openai, [run.id])
                else:
                    await copy(using)

            sending = asyncio.create_task(export())
            await asyncio.wait_for(langfuse.entered.wait(), timeout=HANG_GUARD)
            delete_session(database, session, now=using.clock().timestamp())
            await copy(using)
            assert not langfuse.live
            langfuse.release.set()
            expected = (
                pytest.raises(LangfuseUnavailable) if experiment and uncertain else nullcontext()
            )
            with expected:
                await sending
            await copy(using)
            assert not langfuse.live
            assert database.execute("SELECT count(*) FROM trace_copies").fetchone() == (0,)

    asyncio.run(race())


@pytest.mark.parametrize("uncertain", [False, True])
def test_forget_everything_is_requeued_after_an_inflight_job_export(
    fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch, uncertain: bool
) -> None:
    paths.config_file().write_text(f"profile: dana\nlangfuse:\n  address: {ADDRESS}\n")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", PUBLIC_KEY)
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", SECRET_KEY)
    fake_openai.reply("Private job result.")
    langfuse = HeldLangfuse(uncertain=uncertain)

    async def race() -> None:
        with closing(connect()) as database:
            now = datetime.now(UTC)
            jobs.add_job(
                database,
                "trace-race",
                "trace-race",
                every_seconds=3600,
                next_run_at=now.timestamp(),
            )
            claim = jobs.claim_due_job(database, now=now.timestamp(), leases={"trace-race": 60})
            assert claim is not None
            token = runs.job.set(runs.InJob(database, claim.run_id, claim.job_id))
            try:
                await OpenAITransport(
                    fake_openai.client(), model="gpt-6-luna", profile="dana"
                ).reply(
                    ModelRequest(
                        "Read this job.",
                        [Message("user", "Private job input")],
                        "low",
                        100,
                        cache_scope="trace-race",
                        runs_own=False,
                    )
                )
            finally:
                runs.job.reset(token)
            jobs.record_success(database, claim, now=now.timestamp(), summary={})
            trace_outbox.queue_job(database, claim.run_id, now=now.timestamp())
            using = Using(database, Providers(), lambda: datetime.now(UTC))
            copy = trace_copy.copier(http=langfuse.client)
            sending = asyncio.ensure_future(copy(using))
            await asyncio.wait_for(langfuse.entered.wait(), timeout=HANG_GUARD)
            traces.forget_all(database, profile="dana", now=now.timestamp())
            await copy(using)
            langfuse.release.set()
            await sending
            await copy(using)
            assert not langfuse.live
            assert database.execute("SELECT count(*) FROM trace_copies").fetchone() == (0,)

    asyncio.run(race())


@pytest.mark.parametrize("uncertain", [False, True])
def test_session_deletion_is_requeued_after_an_inflight_score_write(
    fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch, uncertain: bool
) -> None:
    paths.config_file().write_text(f"profile: dana\nlangfuse:\n  address: {ADDRESS}\n")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", PUBLIC_KEY)
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", SECRET_KEY)
    fake_openai.reply(ANSWER)
    session = chat(fake_openai, "When does Acme renew?")
    langfuse = HeldLangfuse(uncertain=uncertain, score=True)

    async def race() -> None:
        with closing(connect()) as database:
            [run] = runs.recent(database)
            using = Using(database, Providers(), lambda: datetime.now(UTC))
            copy = trace_copy.copier(http=langfuse.client)
            pending = trace_outbox.due(database, now=datetime.now(UTC).timestamp(), limit=10)
            assert [(item.what, item.mark) for item in pending] == [("run", None)]
            await asyncio.wait_for(copy(using), timeout=HANG_GUARD)
            run_marks.mark(database, run.id, run_marks.THUMBS, 0, now=datetime.now(UTC).timestamp())
            sending = asyncio.ensure_future(copy(using))
            await asyncio.wait_for(langfuse.entered.wait(), timeout=HANG_GUARD)
            delete_session(database, session, now=using.clock().timestamp())
            await copy(using)
            langfuse.release.set()
            await sending
            await copy(using)
            assert not langfuse.scores
            assert not langfuse.live
            assert database.execute("SELECT count(*) FROM trace_copies").fetchone() == (0,)

    asyncio.run(race())


@pytest.mark.parametrize("uncertain", [False, True])
def test_session_deletion_is_requeued_after_an_inflight_dataset_save(
    fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch, uncertain: bool
) -> None:
    paths.config_file().write_text(f"profile: dana\nlangfuse:\n  address: {ADDRESS}\n")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", PUBLIC_KEY)
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", SECRET_KEY)
    fake_openai.reply(ANSWER)
    session = chat(fake_openai, "When does Acme renew?")
    langfuse = HeldLangfuse(uncertain=uncertain, dataset=True)

    async def race() -> None:
        with closing(connect()) as database:
            [run] = runs.recent(database)
            using = Using(database, Providers(), lambda: datetime.now(UTC))
            copy = trace_copy.copier(http=langfuse.client)
            async with langfuse.client() as http:
                sending = asyncio.create_task(
                    trace_sets.save(
                        Langfuse(SETTINGS, http),
                        database,
                        run.id,
                        test_set="race-set",
                        profile="dana",
                    )
                )
                await asyncio.wait_for(langfuse.entered.wait(), timeout=HANG_GUARD)
                delete_session(database, session, now=using.clock().timestamp())
                await copy(using)
                langfuse.release.set()
                expected = pytest.raises(LangfuseUnavailable) if uncertain else nullcontext()
                with expected:
                    await sending
            await copy(using)
            assert langfuse.datasets["race-set"] == {}

    asyncio.run(race())


@pytest.mark.parametrize("uncertain", [False, True])
def test_forget_everything_is_requeued_after_an_inflight_side_call_export(
    fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch, uncertain: bool
) -> None:
    from tests.proactive.test_side_call_copy import side_call

    paths.config_file().write_text(f"profile: dana\nlangfuse:\n  address: {ADDRESS}\n")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", PUBLIC_KEY)
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", SECRET_KEY)
    side_call(fake_openai)
    langfuse = HeldLangfuse(uncertain=uncertain)

    async def race() -> None:
        with closing(connect()) as database:
            now = datetime.now(UTC)
            using = Using(database, Providers(), lambda: datetime.now(UTC))
            copy = trace_copy.copier(http=langfuse.client)
            sending = asyncio.ensure_future(copy(using))
            await asyncio.wait_for(langfuse.entered.wait(), timeout=HANG_GUARD)
            traces.forget_all(database, profile="dana", now=now.timestamp())
            await copy(using)
            langfuse.release.set()
            await sending
            await copy(using)
            assert not langfuse.live
            assert database.execute("SELECT count(*) FROM trace_copies").fetchone() == (0,)

    asyncio.run(race())


@pytest.mark.parametrize("uncertain", [False, True])
def test_session_deletion_is_requeued_after_an_inflight_coding_job_export(
    monkeypatch: pytest.MonkeyPatch, uncertain: bool
) -> None:
    from tests.api.test_coding_job_traces import launched

    paths.config_file().write_text(f"profile: dana\nlangfuse:\n  address: {ADDRESS}\n")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", PUBLIC_KEY)
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", SECRET_KEY)
    langfuse = HeldLangfuse(uncertain=uncertain)

    async def race() -> None:
        with closing(connect()) as database:
            started = datetime.now(UTC) - timedelta(minutes=5)
            session, _, _ = launched(database, MovableClock(started))
            begun = traces.begin(
                database,
                {"input": [{"role": "user", "content": "Private repository code"}]},
                model="gpt-6-luna",
                now=started.timestamp(),
                coding_job_id="job-7",
            )
            traces.ended(
                begun,
                status="answered",
                output=traces.Output("Fixed."),
                usage=Usage(),
                first_token_at=None,
                now=started.timestamp() + 1,
            )
            using = Using(database, Providers(), lambda: datetime.now(UTC))
            copy = trace_copy.copier(http=langfuse.client)
            sending = asyncio.ensure_future(copy(using))
            await asyncio.wait_for(langfuse.entered.wait(), timeout=HANG_GUARD)
            delete_session(database, session, now=using.clock().timestamp())
            await copy(using)
            langfuse.release.set()
            await sending
            await copy(using)
            assert not langfuse.live
            assert database.execute("SELECT count(*) FROM trace_copies").fetchone() == (0,)

    asyncio.run(race())
