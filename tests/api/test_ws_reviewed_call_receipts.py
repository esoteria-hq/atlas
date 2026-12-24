"""Every call Auto Review checks as it runs leaves a receipt once it ran, over /ws with a
scripted reviewer."""

import json
import sqlite3
from contextlib import closing
from typing import Any

import pytest

import atlas.tools
from atlas import files_computer
from atlas.files_computer import FilesComputers
from atlas.store import (
    approvals,
    coding_job_repositories,
    coding_jobs,
    meetings,
    page_asks,
    requested_actions,
    reviewed_calls,
    routines,
    sessions,
    tasks,
)
from atlas.store.coding_job_repositories import JobRepository
from atlas.store.coding_jobs import Job
from atlas.store.db import connect
from atlas.store.requested_actions import ASKED
from atlas.store.reviewed_calls import LetGo, on_the_cloud_computer
from atlas.tools import declarations
from atlas.tools.registry import AsItRuns
from tests.api.cloud_computers import name_cloud_computer
from tests.api.routine_tool_calls import READ_THE_SKILL
from tests.api.rpc import Rpc
from tests.api.tool_runs import browse
from tests.crm_week.hubspot import MAYAS_RECORDS
from tests.fakes.clock import MovableClock
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_hubspot import FakeHubSpot
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, prompt_sent
from tests.fakes.reviewer import allowed, blocked, review
from tests.fakes.side_calls import is_side_call
from tests.tools import crm_cards
from tests.tools.crm_cards import PILOT, updates_until_settled

assert atlas.tools

type Json = dict[str, Any]

NOW = 1791532800.0
LEADS = "https://crm.test/leads/priya"
RULE = "Save my own routines and skills without asking"
REASON = "This sets up work the user never asked for."
SKILL = (
    "---\nname: pricing-notes\ndescription: How the user writes pricing notes\n---\n"
    "Lead with the number."
)
ROUTINE: Json = {
    "action": "create",
    "name": "Acme pricing watch",
    "prompt": "Check Acme's pricing page for changes",
    "schedule": "0 9 * * 1",
}


@pytest.fixture(autouse=True)
def cloud_computer(fake_cloud_computer: FakeCloudComputer) -> None:
    name_cloud_computer()
    fake_cloud_computer.page(
        LEADS, title="Edit Priya", snapshot="[7]<input id=title />\n[21]<button />Save title"
    )


def _is_child(body: Json) -> bool:
    return "Your assignment:" in prompt_sent(body)


def _parent(body: Json) -> bool:
    return not _is_child(body) and not is_side_call(body)


def _chat(fake_openai: FakeOpenAI, rpc: Rpc, *calls: ToolCall, text: str) -> list[Json]:
    if any(call.name == "UpdateRoutine" for call in calls):
        fake_openai.reply(READ_THE_SKILL, when=_parent)
    for call in calls:
        fake_openai.reply(call, when=_parent)
    fake_openai.reply("Done.", when=_parent)
    fake_openai.fallback_reply("Done.", when=lambda body: not is_side_call(body))
    return rpc.submit(rpc.call("session.create")["session_id"], text)


def _receipts(rpc: Rpc) -> list[Json]:
    records = rpc.call("trail.list", {"kind": "did"})["records"]
    return [record for record in records if not record["answer"]]


def test_one_runs_actions_on_a_website_from_chat_are_one_receipt_linked_to_the_chat(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    chat_id = browse(
        fake_openai,
        rpc,
        "Save Priya's new title on this CRM record",
        ToolCall("OpenUrl", {"url": LEADS}),
        ToolCall("ClickElement", {"ref": 7, "mode": "hover"}),
        ToolCall("TypeIntoElement", {"ref": 7, "text": "VP Sales"}),
        ToolCall("ClickElement", {"ref": 21}),
    )

    [receipt] = _receipts(rpc)
    assert receipt["text"] == "Acted on crm.test on the cloud computer"
    assert receipt["detail"] == "2 steps"
    assert receipt["by"] == {"kind": "asked", "name": None}
    assert (receipt["out"], receipt["went_without_card"]) == (False, False)
    assert receipt["link"] == {"to": "session", "id": chat_id, "tab": None}
    assert rpc.call("trail.list", {"unseen_results": True})["records"] == []


def _seed_task(
    database: sqlite3.Connection,
    *,
    session_id: str,
    source: sessions.Source,
    trigger: str,
    parent_id: str | None = None,
    now: float = NOW,
) -> tasks.Task:
    sessions.create_session(database, session_id, source=source, model="gpt-6-luna", now=now)
    message_id = sessions.add_message(
        database, session_id, sessions.Message(role="user", content="Handle this"), now=now
    )
    task = tasks.begin(
        database,
        session_id=session_id,
        message_id=message_id,
        instruction="Handle this",
        trigger=trigger,
        toolset="chat",
        owner="test",
        now=now,
        parent_id=parent_id,
    )
    tasks.finish(database, task, "completed", now=now)
    return task


def _record_cloud_action(
    database: sqlite3.Connection, task: tasks.Task, *, now: float = NOW
) -> None:
    reviewed_calls.record(
        database,
        session_id=task.session_id,
        task_id=task.id,
        tool="ClickElement",
        about=None,
        url=LEADS,
        let_go=LetGo("auto_review"),
        now=now,
    )


def test_a_multi_hop_subagents_cloud_action_links_to_the_root_chat(rpc: Rpc) -> None:
    with closing(connect()) as database:
        root = _seed_task(database, session_id="chat-root", source="chat", trigger="chat")
        executor = _seed_task(
            database, session_id="job-exec", source="job", trigger="job", parent_id=root.id
        )
        browser = _seed_task(
            database, session_id="job-cu", source="job", trigger="job", parent_id=executor.id
        )
        _record_cloud_action(database, browser)

    [receipt] = _receipts(rpc)
    assert receipt["by"] == {"kind": "asked", "name": None}
    assert (receipt["out"], receipt["went_without_card"]) == (False, False)
    assert receipt["link"] == {"to": "session", "id": "chat-root", "tab": None}


def test_a_meeting_ask_subagents_cloud_action_links_to_the_meeting(rpc: Rpc) -> None:
    with closing(connect()) as database:
        meetings.save_meeting(
            database,
            {"id": "meeting-1", "title": "Acme sync", "start": "2026-10-09T14:00:00Z"},
            connection_id=None,
        )
        root = _seed_task(database, session_id="meeting-chat", source="chat", trigger="chat")
        meetings.bind_chat(database, "meeting-1", root.session_id)
        browser = _seed_task(
            database, session_id="job-cu", source="job", trigger="job", parent_id=root.id
        )
        _record_cloud_action(database, browser)

    [receipt] = _receipts(rpc)
    assert receipt["by"] == {"kind": "asked", "name": None}
    assert (receipt["out"], receipt["went_without_card"]) == (False, False)
    assert receipt["link"] == {"to": "meeting", "id": "meeting-1", "tab": None}


def test_a_document_ask_subagents_cloud_action_links_to_the_document(rpc: Rpc) -> None:
    with closing(connect()) as database:
        root = _seed_task(database, session_id="doc-chat", source="chat", trigger="chat")
        page_asks.bind(database, "document", "brief-1", root.session_id)
        browser = _seed_task(
            database, session_id="job-cu", source="job", trigger="job", parent_id=root.id
        )
        _record_cloud_action(database, browser)

    [receipt] = _receipts(rpc)
    assert receipt["by"] == {"kind": "asked", "name": None}
    assert (receipt["out"], receipt["went_without_card"]) == (False, False)
    assert receipt["link"] == {"to": "document", "id": "brief-1", "tab": None}


@pytest.mark.parametrize(("source", "trigger"), [("job", "job"), ("event", "event")])
def test_a_routine_or_event_subagents_cloud_action_keeps_auto_review_and_stays_off_home(
    rpc: Rpc, clock: MovableClock, source: sessions.Source, trigger: str
) -> None:
    now = clock().timestamp()
    with closing(connect()) as database:
        root = _seed_task(database, session_id="bg-root", source=source, trigger=trigger, now=now)
        browser = _seed_task(
            database,
            session_id="job-cu",
            source="job",
            trigger="job",
            parent_id=root.id,
            now=now,
        )
        _record_cloud_action(database, browser, now=now)

    trail = rpc.call("trail.list", {"kind": "did"})
    [receipt] = [record for record in trail["records"] if not record["answer"]]
    assert receipt["by"] == {"kind": "auto_review", "name": None}
    assert receipt["link"] is None
    assert (receipt["out"], receipt["went_without_card"]) == (False, False)
    assert trail["month"] == []
    assert rpc.call("trail.list", {"unseen_results": True})["records"] == []


def test_a_card_proposed_in_a_chat_subagent_links_to_the_parent_chat(rpc: Rpc) -> None:
    with closing(connect()) as database:
        root = _seed_task(database, session_id="chat-root", source="chat", trigger="chat")
        child = _seed_task(
            database, session_id="job-child", source="job", trigger="job", parent_id=root.id
        )
        payload = {"to": ["sam@acme.com"], "subject": "Hello", "body": "Hi Sam."}
        card = approvals.create_card(
            database,
            session_id=child.session_id,
            tool_call_id="call-1",
            connection_id=None,
            account="rowan@example.com",
            kind="email.send",
            payload=payload,
            summary="Email Sam",
            now=NOW,
        )
        requested_actions.record(database, card.id, child.id, ASKED)
        approvals.start_sending(database, card.id, payload, now=NOW)
        approvals.finish(database, card.id, "sent")

    records = rpc.call("trail.list", {"kind": "did"})["records"]
    [receipt] = [r for r in records if r["id"] == f"card:{card.id}"]
    assert receipt["link"] == {"to": "session", "id": "chat-root", "tab": None}


def test_a_coding_job_from_a_chat_subagent_links_to_the_parent_chat_and_is_asked(
    rpc: Rpc,
) -> None:
    with closing(connect()) as database:
        root = _seed_task(database, session_id="chat-root", source="chat", trigger="chat")
        child = _seed_task(
            database, session_id="job-child", source="job", trigger="job", parent_id=root.id
        )
        coding_jobs.started(
            database,
            Job(
                job_id="job-1",
                task_id=child.id,
                agent="pi",
                place="cloud_computer",
                repo="acme/private",
                title="Fix the login",
                work_branch="atlas/job-1",
                started_at=NOW,
                result=None,
            ),
            give_up_at=NOW + 3600,
        )
        repo = JobRepository(
            job_id="job-1",
            task_id=child.id,
            connection_id="gh-1",
            repository_id=1,
            full_name="acme/private",
            base_branch="main",
            base_commit="a" * 40,
            draft=False,
            made_at=NOW,
        )
        coding_job_repositories.keep(database, repo)
        coding_job_repositories.opened(
            database, repo, number=9, url="https://github.com/acme/private/pull/9", now=NOW + 10
        )

    by_id = {record["id"]: record for record in _receipts(rpc)}
    assert by_id["coding:job-1"]["link"] == {"to": "session", "id": "chat-root", "tab": None}
    assert by_id["coding-pr:job-1"]["link"] == {"to": "session", "id": "chat-root", "tab": None}
    assert by_id["coding-pr:job-1"]["by"] == {"kind": "asked", "name": None}


def test_a_coding_job_from_a_routine_subagent_names_the_routine(rpc: Rpc) -> None:
    with closing(connect()) as database:
        routine = routines.save(
            database,
            routine_id="routine-1",
            name="Site health",
            instruction="Fix site bugs",
            schedule="0 9 * * 1",
            timezone="UTC",
            enabled=True,
            next_at=None,
            now=NOW,
        )
        root = _seed_task(database, session_id="routine-run", source="job", trigger="job")
        database.execute(
            "INSERT INTO routine_runs(routine_id, task_id, scheduled_at, occurrence) "
            "VALUES (?, ?, ?, ?)",
            (routine.id, root.id, NOW, "scheduled:1"),
        )
        database.commit()
        child = _seed_task(
            database, session_id="job-child", source="job", trigger="job", parent_id=root.id
        )
        coding_jobs.started(
            database,
            Job(
                job_id="job-2",
                task_id=child.id,
                agent="pi",
                place="cloud_computer",
                repo="acme/private",
                title="Fix the header",
                work_branch="atlas/job-2",
                started_at=NOW,
                result=None,
            ),
            give_up_at=NOW + 3600,
        )
        repo = JobRepository(
            job_id="job-2",
            task_id=child.id,
            connection_id="gh-1",
            repository_id=1,
            full_name="acme/private",
            base_branch="main",
            base_commit="b" * 40,
            draft=False,
            made_at=NOW,
        )
        coding_job_repositories.keep(database, repo)
        coding_job_repositories.opened(
            database, repo, number=10, url="https://github.com/acme/private/pull/10", now=NOW + 10
        )

    by_id = {record["id"]: record for record in _receipts(rpc)}
    assert by_id["coding-pr:job-2"]["by"] == {"kind": "routine", "name": "Site health"}
    assert by_id["coding-pr:job-2"]["link"] is None


def test_pages_atlas_only_opened_leave_no_line_and_are_no_result(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    browse(fake_openai, rpc, "Read Priya's CRM record", ToolCall("OpenUrl", {"url": LEADS}))

    assert _receipts(rpc) == []
    assert rpc.call("trail.list", {"unseen_results": True})["records"] == []


def test_a_routine_saved_under_the_users_rule_names_the_rule_and_is_no_result(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    rpc.call("auto_review.add_rule", {"text": RULE, "kind": "allow_automatically"})
    review(fake_openai, allowed("The user's rule covers this.", allow_rule=RULE))

    _chat(fake_openai, rpc, ToolCall("UpdateRoutine", ROUTINE), text="Watch Acme's pricing")

    [receipt] = _receipts(rpc)
    assert receipt["text"] == "Saved the routine “Acme pricing watch”"
    assert receipt["by"] == {"kind": "rule", "name": RULE}
    assert (receipt["out"], receipt["went_without_card"]) == (False, False)


def test_a_skill_auto_review_allowed_is_no_result(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    _chat(
        fake_openai,
        rpc,
        ToolCall("UpdateSkill", {"files": {"SKILL.md": SKILL}}),
        text="Save how I write pricing notes",
    )

    [receipt] = _receipts(rpc)
    assert receipt["text"] == "Learned how to do “Pricing notes”"
    assert receipt["by"] == {"kind": "asked", "name": None}
    assert receipt["went_without_card"] is False
    assert receipt["done_for_you"] is True
    assert receipt["link"]["to"] == "session"


def test_a_skill_saved_by_a_name_in_words_keeps_its_hyphen(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    write = {
        "action": "write",
        "name": "Renewal one-pager",
        "description": "Use this when writing a renewal one-pager",
        "body": "Lead with the renewal date.",
    }

    _chat(fake_openai, rpc, ToolCall("UpdateSkill", write), text="Save how I write one-pagers")

    [receipt] = _receipts(rpc)
    assert receipt["text"] == "Learned how to do “Renewal one-pager”"


def test_a_subagent_start_leaves_no_receipt_as_it_changes_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    job = {
        "subagent_type": "executor",
        "description": "Find Acme's pricing page",
        "prompt": "Find Acme's pricing page and report its link.",
    }

    _chat(fake_openai, rpc, ToolCall("Task", job), text="Find Acme's pricing page")

    assert _receipts(rpc) == []


def _kept(rpc: Rpc, tool: str, about: str | None = None) -> Json:
    session_id = "chat-1"
    with closing(connect()) as database:
        sessions.create_session(database, session_id, source="chat", model="gpt-6-luna", now=NOW)
        reviewed_calls.record(
            database,
            session_id=session_id,
            task_id="task-1",
            tool=tool,
            about=about,
            url=None,
            let_go=LetGo("auto_review"),
            now=NOW,
        )
    [receipt] = _receipts(rpc)
    return receipt


def test_a_start_kept_before_starts_went_unreviewed_still_reads_started_on(rpc: Rpc) -> None:
    receipt = _kept(rpc, "Task", "Find Acme's pricing page")

    assert receipt["text"] == "Started on “Find Acme's pricing page”"
    assert receipt["origin"] == "subagent"


def test_a_cloud_action_whose_task_row_is_gone_falls_back_to_its_session(rpc: Rpc) -> None:
    with closing(connect()) as database:
        sessions.create_session(database, "chat-1", source="chat", model="gpt-6-luna", now=NOW)
        reviewed_calls.record(
            database,
            session_id="chat-1",
            task_id="missing-task",
            tool="ClickElement",
            about=None,
            url=LEADS,
            let_go=LetGo("auto_review"),
            now=NOW,
        )

    [receipt] = _receipts(rpc)
    assert receipt["by"] == {"kind": "asked", "name": None}
    assert (receipt["out"], receipt["went_without_card"]) == (False, False)
    assert receipt["link"] == {"to": "session", "id": "chat-1", "tab": None}


def test_new_direction_kept_before_it_went_unreviewed_still_reads_gave_new_direction(
    rpc: Rpc,
) -> None:
    receipt = _kept(rpc, "MessageSubagent", "Use the 2026 price list")

    assert receipt["text"] == "Gave new direction on “Use the 2026 price list”"
    assert receipt["origin"] == "subagent"


@pytest.mark.parametrize(
    ("tool", "words"),
    [
        ("ClickInComputerApp", "Clicked in an app on your Mac"),
        ("TypeInComputerApp", "Typed in an app on your Mac"),
        ("RunComputerCommand", "Ran a command on your computer"),
        ("WebFetch", "Read a web page"),
        ("EnterSignInCode", "Used a sign-in code or link from your inbox"),
        ("UsePasswordManager", "Used your password manager"),
    ],
)
def test_a_reviewed_call_reads_as_what_it_did(rpc: Rpc, tool: str, words: str) -> None:
    receipt = _kept(rpc, tool)

    assert receipt["text"] == words
    assert receipt["origin"] != "subagent"


@pytest.mark.parametrize(
    ("computers", "computer"),
    [
        (FilesComputers(), "Mac"),
        (FilesComputers(mac=False, commands=False, windows_app=True), "PC"),
        (FilesComputers(mac=True, windows_app=True), "computer"),
    ],
    ids=["a Mac", "a PC", "a Mac and a PC"],
)
@pytest.mark.parametrize(
    ("tool", "did"),
    [("ClickInComputerApp", "Clicked in an app"), ("TypeInComputerApp", "Typed in an app")],
)
def test_a_call_in_an_app_names_the_computer_whose_apps_apps_drives(
    monkeypatch: pytest.MonkeyPatch,
    rpc: Rpc,
    computers: FilesComputers,
    computer: str,
    tool: str,
    did: str,
) -> None:
    monkeypatch.setattr(files_computer, "_computers", computers)

    receipt = _kept(rpc, tool)

    assert receipt["text"] == f"{did} on your {computer}"


def _reviewed_off_the_cloud_computer() -> list[str]:
    return sorted(
        name
        for name in declarations.registered_names()
        if isinstance(declarations.effects(name).auto_review, AsItRuns)
        and not on_the_cloud_computer(name)
        and name not in {"CodingAgent", "UpdateRoutine"}
    )


@pytest.mark.parametrize("tool", _reviewed_off_the_cloud_computer())
def test_no_reviewed_call_reads_as_a_start(rpc: Rpc, tool: str) -> None:
    receipt = _kept(rpc, tool)

    assert not receipt["text"].startswith("Started on")
    assert receipt["text"] != "Worked on your ask"
    assert receipt["origin"] != "subagent"


def test_a_routine_the_user_allowed_on_its_card_is_one_receipt_on_their_yes(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    review(
        fake_openai,
        blocked(REASON, "Let Atlas set up its own work"),
        blocked(REASON, "Let Atlas set up its own work"),
    )
    retry = {**ROUTINE, "request_approval": True, "block_reason": REASON}
    events = _chat(
        fake_openai,
        rpc,
        ToolCall("UpdateRoutine", ROUTINE, call_id="call-1"),
        ToolCall("UpdateRoutine", retry, call_id="call-2"),
        text="Keep an eye on Acme's pricing",
    )
    [card] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    assert _receipts(rpc) == []
    fake_openai.reply(ToolCall("UpdateRoutine", ROUTINE, call_id="call-3"), when=_parent)
    fake_openai.reply("It's set up.", when=_parent)

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    rpc.events_until_complete(session_id=card["session_id"])

    [receipt] = _receipts(rpc)
    assert receipt["text"] == "Saved the routine “Acme pricing watch”"
    assert receipt["by"] == {"kind": "yes", "name": None}
    assert receipt["went_without_card"] is False


def test_another_routine_after_allow_once_in_the_same_request_names_that_allow_once(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    review(
        fake_openai,
        blocked(REASON, "Let Atlas set up its own work"),
        blocked(REASON, "Let Atlas set up its own work"),
    )
    retry = {**ROUTINE, "request_approval": True, "block_reason": REASON}
    events = _chat(
        fake_openai,
        rpc,
        ToolCall("UpdateRoutine", ROUTINE, call_id="call-1"),
        ToolCall("UpdateRoutine", retry, call_id="call-2"),
        text="Keep an eye on Acme's and Globex's pricing",
    )
    [card] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    globex = {**ROUTINE, "name": "Globex pricing watch"}
    fake_openai.reply(ToolCall("UpdateRoutine", ROUTINE, call_id="call-3"), when=_parent)
    fake_openai.reply(ToolCall("UpdateRoutine", globex, call_id="call-4"), when=_parent)
    fake_openai.reply("Both are set up.", when=_parent)

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    rpc.events_until_complete(session_id=card["session_id"])

    by = {r["text"]: (r["by"], r["went_without_card"]) for r in _receipts(rpc)}
    assert by == {
        "Saved the routine “Acme pricing watch”": ({"kind": "yes", "name": None}, False),
        "Saved the routine “Globex pricing watch”": (
            {"kind": "allowed_once", "name": None},
            False,
        ),
    }


def test_an_app_change_after_allow_once_in_the_same_request_names_that_allow_once(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_hubspot: FakeHubSpot
) -> None:
    fake_hubspot.crm.add(*MAYAS_RECORDS)
    crm_cards.seed_pages(fake_hubspot)
    first = {"record": PILOT, "changes": {"stage": "Contract sent"}}
    then = {"record": PILOT, "changes": {"stage": "Qualified to buy"}}
    review(fake_openai, blocked(REASON), blocked(REASON))
    hold = Hold()
    fake_openai.reply(ToolCall("EditCrmRecord", first, call_id="call-1"))
    fake_openai.reply(
        ToolCall(
            "EditCrmRecord",
            {**first, "request_approval": True, "block_reason": REASON},
            call_id="call-2",
        )
    )
    fake_openai.reply(hold, ToolCall("EditCrmRecord", then, call_id="call-3"))
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "Move the Acme pilot along"})
    event = rpc.event()
    while event["type"] != "approval.request":
        event = rpc.event()
    card = event["payload"]["card"]
    hold.wait_reached()

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    hold.release()
    rpc.events_until_complete(session_id=session_id)

    assert len(fake_hubspot.writes) == 2
    by = [r["by"] for r in _receipts(rpc) if r["id"].startswith("card:")]
    assert sorted(each["kind"] for each in by) == ["allowed_once", "yes"]


def test_a_blocked_call_that_never_ran_leaves_no_receipt(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    review(fake_openai, blocked(REASON))

    _chat(fake_openai, rpc, ToolCall("UpdateRoutine", ROUTINE), text="Watch Acme's pricing")

    assert _receipts(rpc) == []
    assert json.dumps(rpc.call("approval.list")["cards"]) == "[]"
