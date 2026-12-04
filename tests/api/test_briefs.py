"""Brief delivery through authenticated engine calls and retained documents."""

from typing import Any

import pytest

from atlas import config
from tests.api.rpc import Rpc
from tests.api.test_ws_notifications import stalls
from tests.api.tool_runs import run_tool
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import HANG_GUARD, until


def test_default_brief_skills_load_without_optional_connectors(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    for name in ("morning-brief", "meeting-brief", "meeting-write-up"):
        loaded = run_tool(fake_openai, rpc, "Skill", {"name": name})
        assert loaded.result.get("id") == "bundled:" + name
        assert "Source" in loaded.result["content"]


def test_personal_brief_replaces_default_in_live_index_and_reset_restores_it(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    import base64

    content = (
        "---\nname: morning-brief\ndescription: CRM-only morning\nsources: "
        "[crm]\n---\nUse CRM only; never Slack."
    )
    identity = rpc.call(
        "skill.import", {"files": {"SKILL.md": base64.b64encode(content.encode()).decode()}}
    )["id"]
    loaded = run_tool(fake_openai, rpc, "Skill", {"name": "morning-brief"})
    assert loaded.result["content"] == "Use CRM only; never Slack."
    found = run_tool(fake_openai, rpc, "Skill", {"query": "morning brief"}).result
    assert "- morning-brief: CRM-only morning" in found["matches"].splitlines()
    assert "bundled:morning-brief" not in found["matches"]
    assert rpc.call("skill.read", {"id": "bundled:morning-brief"})["content"] != content
    rpc.call("skill.remove", {"id": identity})
    assert (
        run_tool(fake_openai, rpc, "Skill", {"name": "morning-brief"}).result["id"]
        == "bundled:morning-brief"
    )


def test_on_demand_morning_is_retained_and_can_be_read(rpc: Rpc, fake_openai: FakeOpenAI) -> None:

    config.save_rep_timezone("Asia/Kolkata")
    fake_openai.reply(
        "# First move\nCall Acme about their decision.\n\n# Coverage\nNo mailbox is connected."
    )
    run = rpc.call("brief.generate", {"kind": "morning"})
    assert run["task_id"]
    documents: list[dict[str, Any]] = until(lambda: rpc.call("document.list")["documents"])
    assert len(documents) == 1
    assert documents[0]["kind"] == "morning"
    assert documents[0]["for_date"] == "2026-10-09"
    opened = rpc.call("document.get", {"id": documents[0]["id"]})["document"]
    assert "Call Acme" in opened["body"]
    assert opened["skill_id"] == "bundled:morning-brief"
    stamp = rpc.call("document.read", {"id": opened["id"]})["read_at"]
    assert stamp
    assert rpc.call("document.list")["documents"][0]["read_at"] == stamp


def test_a_documents_preview_line_reads_as_words_not_markdown(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    fake_openai.reply(
        "# Morning brief\n**As of 12:44 IST**, [Acme](https://acme.com) waits on `pricing`."
    )
    rpc.call("brief.generate", {"kind": "morning"})

    (document,) = wait_documents(rpc, 1)

    assert document["preview"] == "As of 12:44 IST, Acme waits on pricing."


def wait_documents(rpc: Rpc, count: int) -> list[dict[str, Any]]:
    import time

    end = time.monotonic() + HANG_GUARD
    documents: list[dict[str, Any]] = []
    while time.monotonic() < end:
        documents = rpc.call("document.list")["documents"]
        if len(documents) >= count:
            return documents
        time.sleep(0.05)
    raise AssertionError(f"Expected {count} documents, got {documents}")


def test_morning_runs_once_at_rep_local_time_and_obeys_its_switch(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    from datetime import UTC, datetime

    config.save_rep_timezone("Asia/Kolkata")
    settings = rpc.call("brief.settings")
    assert settings["morning_time"] == "06:00"
    clock.now = datetime(2026, 10, 10, 0, 29, tzinfo=UTC)
    assert rpc.call("document.list")["documents"] == []
    fake_openai.reply("Morning on October 10.")
    clock.now = datetime(2026, 10, 10, 0, 30, tzinfo=UTC)
    docs = wait_documents(rpc, 1)
    assert docs[0]["for_date"] == "2026-10-10"
    clock.now = datetime(2026, 10, 10, 0, 32, tzinfo=UTC)
    assert len(rpc.call("document.list")["documents"]) == 1
    rpc.call("brief.configure", {"morning": False})
    clock.now = datetime(2026, 10, 11, 0, 30, tzinfo=UTC)
    assert rpc.call("brief.settings")["morning"] is False
    assert len(rpc.call("document.list")["documents"]) == 1


def test_saved_late_morning_time_controls_delivery_in_the_reps_timezone(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    from datetime import UTC, datetime

    config.save_rep_timezone("Asia/Kolkata")
    clock.now = datetime(2026, 10, 10, 18, 28, tzinfo=UTC)
    assert rpc.call("brief.configure", {"morning_time": "23:59"})["morning_time"] == "23:59"
    assert rpc.call("document.list")["documents"] == []
    fake_openai.reply("Morning at the user's chosen 23:59 local time.")
    clock.now = datetime(2026, 10, 10, 18, 29, tzinfo=UTC)
    docs = wait_documents(rpc, 1)
    assert docs[0]["for_date"] == "2026-10-10"
    clock.now = datetime(2026, 10, 10, 18, 30, tzinfo=UTC)
    assert len(rpc.call("document.list")["documents"]) == 1


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": True}


def test_a_brief_routines_runs_name_the_document_each_wrote(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    # Live 2026-10-22 a brief's Open the result went to Approvals, where no brief is.
    config.save_rep_timezone("Asia/Kolkata")
    fake_openai.reply("Today: call Acme first.")
    run = rpc.call("brief.generate", {"kind": "morning"})
    wait_documents(rpc, 1)

    [brief] = [r for r in rpc.call("routine.list")["routines"] if r["id"] == "brief:morning"]

    assert brief["documents"] == {run["task_id"]: run["document_id"]}


def test_disabled_personal_brief_fails_closed_without_running_default(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    import base64

    from tests.api.rpc import RpcError

    config.save_rep_timezone("Asia/Kolkata")
    content = (
        "---\nname: morning-brief\ndescription: Only CRM\nsources: [crm]\n---\nOnly show deals."
    )
    identity = rpc.call(
        "skill.import", {"files": {"SKILL.md": base64.b64encode(content.encode()).decode()}}
    )["id"]
    rpc.call("skill.enable", {"id": identity, "enabled": False})
    with pytest.raises(RpcError, match="disabled"):
        rpc.call("brief.generate", {"kind": "morning"})
    assert not fake_openai.requests
    assert rpc.call("document.list")["documents"] == []


def test_unavailable_morning_workflow_records_one_failed_execution(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    import base64
    import time
    from datetime import UTC, datetime

    config.save_rep_timezone("Asia/Kolkata")
    content = "---\nname: morning-brief\ndescription: Unavailable\nsources: [crm]\n---\nUse CRM."
    identity = rpc.call(
        "skill.import", {"files": {"SKILL.md": base64.b64encode(content.encode()).decode()}}
    )["id"]
    rpc.call("skill.enable", {"id": identity, "enabled": False})
    clock.now = datetime(2026, 10, 10, 0, 30, tzinfo=UTC)
    end = time.monotonic() + HANG_GUARD
    runs: list[dict[str, Any]] = []
    while time.monotonic() < end:
        routines = rpc.call("routine.list")["routines"]
        runs = next(r["runs"] for r in routines if r["id"] == "brief:morning")
        if runs:
            break
        time.sleep(0.05)
    assert len(runs) == 1
    assert runs[0]["status"] == "failed"
    assert "disabled" in runs[0]["result"]
    assert not fake_openai.requests
    assert rpc.call("document.list")["documents"] == []


def test_a_broken_config_pauses_automatic_briefs_until_it_is_fixed(
    rpc: Rpc, clock: MovableClock, caplog: pytest.LogCaptureFixture
) -> None:
    import logging
    import time
    from datetime import UTC, datetime

    from atlas import paths

    config.save_rep_timezone("Asia/Kolkata")
    rpc.call("brief.configure", {"pre": False, "post": False})
    working = paths.config_file().read_text()
    paths.config_file().write_text("timezone: [Asia/Kolkata\n")
    caplog.set_level(logging.ERROR, logger="atlas.api.brief_delivery")
    clock.now = datetime(2026, 10, 10, 0, 30, tzinfo=UTC)

    def delivery_failures() -> list[logging.LogRecord]:
        return [r for r in caplog.records if r.name == "atlas.api.brief_delivery"]

    end = time.monotonic() + HANG_GUARD
    while time.monotonic() < end and not delivery_failures():
        time.sleep(0.05)
    assert "delivering briefs failed" in delivery_failures()[0].getMessage()
    paths.config_file().write_text(working)
    end = time.monotonic() + HANG_GUARD
    runs: list[dict[str, Any]] = []
    while time.monotonic() < end and not runs:
        routines = rpc.call("routine.list")["routines"]
        runs = next(r["runs"] for r in routines if r["id"] == "brief:morning")
        time.sleep(0.05)
    assert len(runs) == 1


def wait_new_document(rpc: Rpc, previous: set[str]) -> dict[str, Any]:
    import time

    end = time.monotonic() + HANG_GUARD
    while time.monotonic() < end:
        for doc in rpc.call("document.list")["documents"]:
            if doc["id"] not in previous:
                return doc
        time.sleep(0.05)
    raise AssertionError("No fresh document arrived")


def test_builtin_run_reports_missing_timezone_as_a_request_error(rpc: Rpc) -> None:
    from tests.api.rpc import RpcError

    rpc.call("brief.settings")
    with pytest.raises(RpcError, match="timezone") as caught:
        rpc.call("routine.run", {"routine_id": "brief:morning"})
    assert caught.value.code == -32602


def test_run_now_makes_a_morning_brief_while_its_schedule_is_off(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    rpc.call("brief.configure", {"morning": False})
    fake_openai.reply("Morning brief the rep asked for.")
    run = rpc.call("routine.run", {"routine_id": "brief:morning"})
    assert run["status"] == "started"
    assert wait_documents(rpc, 1)[0]["task_id"] == run["task_id"]


def test_routines_switch_stops_waiting_automatic_briefs_but_allows_explicit_requests(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    import time
    from datetime import UTC, datetime

    config.save_rep_timezone("Asia/Kolkata")
    # A brief's run has a routine run's tools and can't ask, so it waits by getting stuck.
    stalls(fake_openai)
    clock.now = datetime(2026, 10, 10, 0, 30, tzinfo=UTC)
    end = time.monotonic() + HANG_GUARD
    runs: list[dict[str, Any]] = []
    while time.monotonic() < end:
        runs = next(
            r["runs"] for r in rpc.call("routine.list")["routines"] if r["id"] == "brief:morning"
        )
        if runs and runs[0]["status"] == "waiting":
            break
        time.sleep(0.05)
    assert runs[0]["status"] == "waiting"
    rpc.call("routine.set", {"routine_id": "brief:morning", "enabled": False})
    runs = next(
        r["runs"] for r in rpc.call("routine.list")["routines"] if r["id"] == "brief:morning"
    )
    assert runs[0]["status"] == "stopped"
    fake_openai.reply("Requested morning edition while the schedule is off.")
    run = rpc.call("brief.generate", {"kind": "morning"})
    assert wait_documents(rpc, 1)[0]["task_id"] == run["task_id"]


def test_retained_brief_and_read_stamp_are_visible_to_another_engine(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    from atlas.api.app import create_app
    from atlas.integrations.providers import Providers
    from tests.api.rep_client import rep_client

    config.save_rep_timezone("Asia/Kolkata")
    fake_openai.reply("Persist this morning edition.")
    run = rpc.call("brief.generate", {"kind": "morning"})
    wait_documents(rpc, 1)
    stamp = rpc.call("document.read", {"id": run["document_id"]})["read_at"]
    second = create_app(
        openai=fake_openai.client(),
        clock=clock,
        providers=Providers(),
        run_briefs=False,
        learn_your_voice=False,
    )
    with rep_client(second) as client, client.websocket_connect("/ws") as socket:
        doc = Rpc(socket).call("document.get", {"id": run["document_id"]})["document"]
        assert doc["body"] == "Persist this morning edition."
        assert doc["read_at"] == stamp


def test_viewing_a_brief_settles_its_notice_for_another_engine(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    from atlas.api.app import create_app
    from atlas.integrations.providers import Providers
    from tests.api.rep_client import rep_client

    config.save_rep_timezone("Asia/Kolkata")
    fake_openai.reply("Morning edition open on the rep's screen.")
    run = rpc.call("brief.generate", {"kind": "morning"})
    wait_documents(rpc, 1)
    rpc.call(
        "notification.claim", {"device_id": "viewer", "viewing_document_id": run["document_id"]}
    )
    second = create_app(
        openai=fake_openai.client(),
        clock=clock,
        providers=Providers(),
        run_briefs=False,
        learn_your_voice=False,
    )
    with rep_client(second) as client, client.websocket_connect("/ws") as socket:
        notices = Rpc(socket).call("notification.claim", {"device_id": "other"})["notifications"]
    assert all(n["task_id"] != run["task_id"] for n in notices)
