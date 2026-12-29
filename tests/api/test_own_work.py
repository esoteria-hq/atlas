"""The engine's services and its own work as one list (`api.own_work.concerns`)."""

from collections.abc import Iterator, Sequence
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from atlas.api.approval_cards import ApprovalDesk
from atlas.api.background_loops import BackgroundLoops
from atlas.api.card_publications import CardPublications
from atlas.api.custom_mcp import HostedMcp
from atlas.api.engine_jobs import EngineJobs
from atlas.api.engine_work import Concern, Every, EveryPass, Loop, Passes, start_order
from atlas.api.live_sessions import LiveSessions
from atlas.api.own_work import ALL_OWN_WORK, Engine, OwnWork, concerns
from atlas.api.recordings import RecordingProcessor
from atlas.api.rolodex_changes import RolodexFollowers
from atlas.api.sign_ins import SignIns
from atlas.api.teaching_processor import TeachingProcessor
from atlas.config import language_model
from atlas.connections.reach import Using
from atlas.devices.devices import Devices
from atlas.harness.agent import Agent
from atlas.harness.openai_transport import OpenAITransport
from atlas.integrations.providers import Providers
from atlas.side_model import SideModel
from atlas.store.db import connect
from atlas.store.event_numbers import StoredEventNumbers
from atlas.voice.meeting_stt import MeetingTranscript
from atlas.your_voice.learn import YourVoice
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_systemd import FakeSystemd

EVERY_PASS = [
    "heartbeat",
    "subagent_reports",
    "background_commands",
    "coding_jobs",
    "github_events",
    "task_progress",
    "model_holds",
    "warm_chats",
    "resumes",
    "card_attention",
    "failed_yeses",
    "stuck_fixes",
    "login_cards",
    "secure_form_fills",
    "onepassword_leases",
    "lost_access",
    "connected_carry_on",
    "execution_cards",
    "teammate_routines",
    "routine_runs_expire",
    "routine_runs_wake",
    "open_item_controls",
    "retired_routine_sources",
    "scheduler",
    "next_checks",
    "guest_asks",
    "approval_reveals",
    "engine_files",
    "rounds",
    "day_starters",
    "coordinator",
    "notification_settle",
    "card_endings",
    "tidy_up",
    "rolodex_readings",
    "glance_prune",
    "glance_bridge",
    "command_wakes",
    "reviews",
    "ready_work",
]
SERVICES = [
    "database",
    "paid_clients",
    "cloud_computer",
    "providers",
    "rolodex_followers",
    "desk",
    "ssh_nodes",
    "your_voice_learning",
    "agent",
    "task_leases",
    "sessions",
    "coding_job_cards",
    "model_relay",
    "recording_processor",
    "custom_mcp",
    "one_off_tasks",
]
EVERYTHING = [
    *SERVICES,
    "skill_catalog",
    "old_memory_files",
    "brief_notes_moved",
    "how_much_moved",
    "eager_offer",
    "your_voice",
    "cloud_secrets",
    "desk_carry_on",
    "cut_off_logins",
    "engine_jobs",
    "recordings",
    "comeback_hand_backs",
    "financial_research",
    "hand_over_expiry",
    "teaching",
    "task_recovery",
    "linear_events",
    "github_routines",
    "routine_rewrites",
    "routine_descriptions",
    "waiting_chats",
    "warm_side_calls",
    *EVERY_PASS[: EVERY_PASS.index("command_wakes")],
    "page_vectors",
    "page_changes",
    "rolodex_overviews",
    "memory_upkeep",
    "skill_review",
    "lessons_review",
    "trace_copy",
    "local_models",
    *EVERY_PASS[EVERY_PASS.index("command_wakes") : -1],
    "restart_yield",
    "cloud_upkeep",
    "command_ends",
    "campaign_exclusions",
    "finished_work_expiry",
    "rolodex_envelopes",
    "ready_work",
]


class _NoTranscriber:
    async def transcribe(
        self,
        audio: Path,
        speakers: list[dict[str, Any]],
        asides: list[dict[str, Any]],
        *,
        keyterms: Sequence[str] = (),
    ) -> MeetingTranscript:
        raise AssertionError("no meeting is transcribed here")


@pytest.fixture
def engine(fake_openai: FakeOpenAI) -> Iterator[Engine]:
    clock = MovableClock(datetime(2026, 11, 6, 9, 0, tzinfo=UTC))
    model = language_model()
    with closing(connect()) as database:
        using = Using(database, Providers(), clock)
        agent = Agent(
            database, fake_openai.client(), language_model=model, profile="dana", clock=clock
        )
        transport = OpenAITransport(
            fake_openai.client(), model=model.model, profile="dana", database=database
        )
        sessions = LiveSessions(numbers=StoredEventNumbers(database))
        sessions.approvals = CardPublications(database, sessions, clock)
        devices = Devices(database, clock)
        loops = BackgroundLoops()
        desk = ApprovalDesk(
            using,
            sessions.approvals,
            devices,
            rolodex_written=lambda: None,
            one_offs=loops.one_offs,
        )
        yield Engine(
            loops=loops,
            using=using,
            agent=agent,
            sessions=sessions,
            devices=devices,
            desk=desk,
            voice=YourVoice(using, transport, effort=model.effort.memory_upkeep, learns=False),
            recordings=RecordingProcessor(database, _NoTranscriber(), loops.one_offs),
            teaching=TeachingProcessor(
                database, computer=None, clock=clock, agent=agent, sessions=sessions, desk=desk
            ),
            engine_jobs=EngineJobs(using, print, print, model=None, look_every=5),
            web=None,
            side=SideModel(transport, model.effort.rolodex),
            transport=transport,
            language_model=model,
            write_ups=None,
            instant=None,
            discover_mail=False,
            decider=None,
            restart_within=0,
            followers=RolodexFollowers(loops, check_every=5),
            hosted=HostedMcp(database, using.providers, clock, "dana"),
            sign_ins=SignIns(database, using.providers, profile="dana", clock=clock),
        )


def _names(listed: list[Concern]) -> list[str]:
    return [concern.name for concern in listed]


def test_with_all_its_own_work_the_engine_lists_every_concern_in_start_order(
    engine: Engine,
) -> None:
    listed = concerns(engine, ALL_OWN_WORK)

    assert _names(listed) == EVERYTHING
    assert [c.name for c in listed if isinstance(c.cadence, EveryPass)] == EVERY_PASS
    assert [c.name for c in listed if isinstance(c.cadence, Passes)] == ["task_recovery"]
    assert [c.name for c in listed if isinstance(c.cadence, Every)] == [
        "custom_mcp",
        "engine_jobs",
        "hand_over_expiry",
        "github_routines",
        "page_vectors",
        "memory_upkeep",
        "skill_review",
        "lessons_review",
        "trace_copy",
        "local_models",
        "cloud_upkeep",
        "command_ends",
        "campaign_exclusions",
    ]
    assert [c.name for c in listed if isinstance(c.cadence, Loop)] == [
        "financial_research",
        "teaching",
        "linear_events",
        "routine_rewrites",
        "routine_descriptions",
        "page_changes",
        "rolodex_overviews",
        "finished_work_expiry",
        "rolodex_envelopes",
    ]


@pytest.mark.parametrize("name", sorted(ALL_OWN_WORK))
def test_each_optional_name_adds_its_one_concern_in_its_place(
    engine: Engine, name: OwnWork
) -> None:
    alone = _names(concerns(engine, {name}))

    assert alone == [each for each in EVERYTHING if each not in ALL_OWN_WORK - {name}]


def test_the_list_already_starts_each_concern_after_what_it_needs(engine: Engine) -> None:
    listed = concerns(engine, ALL_OWN_WORK)

    assert _names(start_order(listed)) == _names(listed)


def _closes_before_what_it_needs(listed: list[Concern]) -> None:
    closing = _names(start_order(listed))[::-1]
    for concern in listed:
        for need in concern.needs:
            assert closing.index(concern.name) < closing.index(need), (concern.name, need)


def test_each_concern_closes_before_everything_it_needs(engine: Engine) -> None:
    listed = concerns(engine, ALL_OWN_WORK)

    _closes_before_what_it_needs(listed)
    closing = _names(start_order(listed))[::-1]
    assert closing[-len(SERVICES) :] == SERVICES[::-1]
    assert closing.index("ready_work") < closing.index("restart_yield")


def test_the_order_comes_from_what_each_needs_not_from_where_it_is_listed(engine: Engine) -> None:
    backwards = concerns(engine, ALL_OWN_WORK)[::-1]

    _closes_before_what_it_needs(backwards)
    closing = _names(start_order(backwards))[::-1]
    assert closing[-1] == "database"
    assert closing.index("sessions") < closing.index("task_leases") < closing.index("agent")
    assert closing.index("rolodex_envelopes") < closing.index("restart_yield")


def test_none_of_the_optional_work_runs_unless_asked(engine: Engine) -> None:
    assert not set(_names(concerns(engine))) & ALL_OWN_WORK


def test_an_unknown_name_is_refused(engine: Engine) -> None:
    with pytest.raises(ValueError, match="do_rounds"):
        concerns(engine, {"rounds", "do_rounds"})  # pyright: ignore[reportArgumentType] - an unknown name, on purpose


def test_under_systemds_watchdog_the_outbound_check_goes_on_through_forget_everything(
    engine: Engine,
) -> None:
    listed = concerns(engine, ALL_OWN_WORK, FakeSystemd())

    assert _names(listed) == [*SERVICES, "outbound_watchdog", *EVERYTHING[len(SERVICES) :]]
    watchdog = next(concern for concern in listed if concern.name == "outbound_watchdog")
    assert isinstance(watchdog.cadence, Every)
    assert not watchdog.cadence.pauses, "Forget everything mustn't silence systemd's watchdog"
    assert "providers" in watchdog.needs


def test_skill_catalog_warm_does_not_block_engine_startup(
    engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio
    import threading

    from atlas.skills import catalog as skill_catalog
    from tests.waits import HANG_GUARD

    started = threading.Event()
    release = threading.Event()

    def slow_catalog(*_args: Any, **_kwargs: Any) -> list[Any]:
        started.set()
        release.wait(timeout=HANG_GUARD)
        return []

    monkeypatch.setattr(skill_catalog, "catalog", slow_catalog)
    concern = next(c for c in concerns(engine) if c.name == "skill_catalog")
    start = concern.start
    assert start is not None

    async def run() -> None:
        try:
            result = start()
            if asyncio.iscoroutine(result):
                await asyncio.wait_for(result, timeout=HANG_GUARD)
            assert not release.is_set()
            assert await asyncio.to_thread(started.wait, HANG_GUARD), (
                "expected background catalog warm to run"
            )
        finally:
            release.set()
            await engine.loops.one_offs.aclose()

    asyncio.run(run())
