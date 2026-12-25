"""The action decision before a call runs, asked at its interface (`decide_call`), one test per
rule it applies."""

import asyncio
import json
import sqlite3
import uuid
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from atlas.card_kinds import AUTO_REVIEW_CARD
from atlas.memory.store import MemoryStore
from atlas.store import approvals, auto_review_blocks, permission_levels, sessions, tasks
from atlas.store.approvals import find_card
from atlas.store.auto_review_rules import add_rule
from atlas.store.connections import save_connection
from atlas.store.mac_app_grants import MAC_APP_CARD
from atlas.store.reviewed_calls import LetGo
from atlas.tools import auto_review_gate, mac_app_permission, permission_gate
from atlas.tools.account_actions import CallAction, ConnectorAction
from atlas.tools.action_decision import levels
from atlas.tools.action_decision.before_a_call import NO_LEVEL_CHECK, NO_PREPARER, decide_call
from atlas.tools.action_decision.decision import (
    Decision,
    Held,
    LeftToCheck,
    Refused,
    Repeats,
    RunsNow,
    WaitsOnCard,
)
from atlas.tools.action_decision.floor import COMMAND_REFUSED
from atlas.tools.action_decision.run_rules import ROUND, ROUND_SUBAGENT
from atlas.tools.mac_app_permission import USES_AN_APP
from atlas.tools.no_cloud_computer import NO_CLOUD_COMPUTER
from atlas.tools.registry import (
    AutoReviewer,
    DecisionContext,
    JsonObject,
    RunContext,
    ToolContext,
    ToolOutcome,
    tool_error,
)
from atlas.tools.subagent_types import offered_in
from atlas.tools.toolsets import TOOLSETS
from tests.api.cloud_computers import name_atlas_chrome, name_cloud_computer
from tests.fakes.fake_cloud_computer import Unasked
from tests.fakes.scripted_reviewer import ScriptedReviewer, allow, block, fail, on

NOW = 1791532800.0
ROUTINE = {"action": "create", "name": "Acme pricing watch", "prompt": "Check Acme's pricing"}
CLONE = {"repository": "northwind/site"}
ISSUE = {"title": "Pilot follow-up", "team": "Sales"}
START = {
    "subagent_type": "executor",
    "description": "Acme pricing",
    "prompt": "Find Acme's pricing",
}


@pytest.fixture
def database(database_in_memory: sqlite3.Connection) -> sqlite3.Connection:
    return database_in_memory


def _context(
    database: sqlite3.Connection,
    reviewer: AutoReviewer | None = None,
    *,
    trigger: str = "chat",
    parent: str | None = None,
    scope: str | None = None,
    call: str = "call-1",
) -> ToolContext:
    """A call in a run `trigger` started (in its own session of that source), or in an executor
    Subagent's of a run `parent` started, whose scope gate refuses for `scope` when given, with
    `reviewer` as the run's and a preparer that makes the call's card."""
    assigner = _begin(database, parent) if parent is not None else None
    task = _begin(database, "job" if assigner else trigger, parent=assigner)
    session = task.session_id

    async def authorize(_name: str, _arguments: JsonObject, _context: ToolContext) -> str | None:
        return scope

    async def prepare_review(name: str, arguments: JsonObject, context: ToolContext) -> str:
        return json.dumps({"approval_id": f"card-for-{name}", "message": "It waits."})

    return ToolContext(
        session_id=session,
        memory=MemoryStore(),
        database=database,
        clock=lambda: datetime.fromtimestamp(NOW, UTC),
        run_state=RunContext(trigger=task.trigger, tool_call_id=call, task=task),
        decision=DecisionContext(
            authorize=authorize, prepare_review=prepare_review, auto_review=reviewer
        ),
    )


def _begin(
    database: sqlite3.Connection, trigger: str, *, parent: tasks.Task | None = None
) -> tasks.Task:
    session = uuid.uuid4().hex
    source = "chat" if trigger == "chat" else "job"
    sessions.create_session(database, session, source=source, model="gpt-6-luna", now=NOW)
    message = sessions.add_message(database, session, sessions.Message("user", "Go"), now=NOW)
    return tasks.begin(
        database,
        session_id=session,
        message_id=message,
        instruction="Go",
        trigger=trigger,
        toolset="child" if parent else "round" if trigger == "round" else "chat",
        owner="runner",
        now=NOW,
        parent_id=parent.id if parent else None,
        subagent_type="executor" if parent else None,
    )


def _with_cloud(base: ToolContext) -> ToolContext:
    return replace(base, services=replace(base.services, cloud_computer=Unasked()))


def _with_coding(base: ToolContext) -> ToolContext:
    return replace(
        _with_cloud(base), catalog=replace(base.catalog, offered=frozenset({"CodingAgent"}))
    )


def _decide(name: str, arguments: JsonObject, context: ToolContext) -> Decision:
    return asyncio.run(decide_call(name, arguments, context))


def _call(context: ToolContext, name: str, arguments: JsonObject, call: str) -> ToolContext:
    assert context.run_state.task is not None
    tasks.start_step(context.database, context.run_state.task, call, name, json.dumps(arguments))
    return replace(context, run_state=replace(context.run_state, tool_call_id=call))


@pytest.fixture
def account(database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> str:
    connection = save_connection(
        database, provider="github", address="maya@northwind.io", name="GitHub", scopes=(), now=NOW
    )

    async def gate(name: str, _parsed: JsonObject, context: ToolContext) -> ToolContext | str:
        action = ConnectorAction(name, "Check out code", "changes")
        return permission_gate.for_connection(name, CallAction(connection.id, action), context)

    monkeypatch.setattr(levels, "_gate", gate)
    return connection.id


def test_a_campaigns_own_effect_made_outside_its_dispatcher_is_refused(
    database: sqlite3.Connection,
) -> None:
    context = _context(database)
    assert context.run_state.task is not None
    database.execute(
        "INSERT INTO campaigns (id, revision, status, origin_task_id, session_id, created_at,"
        " updated_at) VALUES ('c1', 1, 'running', ?, ?, ?, ?)",
        (context.run_state.task.id, context.session_id, NOW, NOW),
    )
    database.execute(
        "INSERT INTO campaign_tasks (campaign_id, task_id) VALUES ('c1', ?)",
        (context.run_state.task.id,),
    )

    decision = _decide("SendEmail", {"to": ["sam@acme.com"], "body": "Hi"}, context)

    assert isinstance(decision, Refused)
    assert decision.reason.startswith("Use the retained campaign's RunCampaignStep")


JOB = "job-e34d0a1b2c3d4e5f"
MAC_REPOSITORY = f"~/Atlas/coding-jobs/{JOB}/repo"
IN_A_JOBS_FOLDER = [
    ("Shell", {"command": f"cd ~/coding-jobs/{JOB}/ && git show --stat HEAD"}),
    (
        "Shell",
        {
            "command": "python3 -m venv .venv && .venv/bin/pytest",
            "working_directory": f"/data/home/coding-jobs/{JOB}",
        },
    ),
    ("Shell", {"command": f"zip -r ~/uploads/deals.zip ~/coding-jobs/{JOB}"}),
    ("Shell", {"command": f"ls ~/coding-jobs/{JOB}.tmp"}),
    ("Shell", {"command": f"ls -1 ~/Atlas/coding-jobs/{JOB}/", "machineId": "mac-1"}),
    ("Shell", {"command": f"tail -n 1 ~/coding-jobs/{JOB}.transcript.jsonl"}),
    ("RunComputerCommand", {"command": f"tail -n 1 ~/Atlas/coding-jobs/{JOB}/transcript.jsonl"}),
    ("RunComputerCommand", {"command": "npm test", "cwd": MAC_REPOSITORY}),
    ("ListComputerFolder", {"path": f"~/Atlas/coding-jobs/{JOB}", "machineId": "mac-1"}),
    ("ListComputerFolder", {"path": "~/Atlas/coding-jobs"}),
    (
        "SearchComputerFiles",
        {"name": "desktop.png", "folder": f"{MAC_REPOSITORY}/screenshots", "machineId": "mac-1"},
    ),
    ("Read", {"path": f"{MAC_REPOSITORY}/README.md", "machineId": "mac-1"}),
    ("Read", {"path": f"~/coding-jobs/{JOB}/src/login.py"}),
    ("SearchFiles", {"pattern": "TODO", "path": f"/data/home/coding-jobs/{JOB}"}),
    ("OpenComputerFile", {"path": f"{MAC_REPOSITORY}/index.html", "in": "app"}),
    (
        "EditComputerFiles",
        {
            "action": "copy",
            "paths": [f"{MAC_REPOSITORY}/screenshots/mobile.png"],
            "to": "~/Desktop",
        },
    ),
    (
        "CopyToCloudComputer",
        {"computer_path": f"{MAC_REPOSITORY}/screenshots/desktop.png", "machineId": "mac-1"},
    ),
    (
        "CopyFromCloudComputer",
        {"from": {"path": f"~/coding-jobs/{JOB}/dist/site.zip"}, "computer_path": "~/Downloads"},
    ),
    ("WriteFile", {"path": f"~/coding-jobs/{JOB}/NOTES.md", "content": "Check the footer."}),
]


@pytest.mark.parametrize(("name", "arguments"), IN_A_JOBS_FOLDER)
def test_a_call_into_a_coding_jobs_folder_is_refused_and_points_to_the_job(
    database: sqlite3.Connection, name: str, arguments: JsonObject
) -> None:
    reviewer = ScriptedReviewer()
    base = _context(database, reviewer)
    context = _with_coding(base)

    decision = _decide(name, arguments, context)

    assert isinstance(decision, Refused), decision
    assert "a coding job's" in decision.reason
    for action in ("CodingAgent", '"get"', '"reply"', '"list_artifacts"', "SendToUser"):
        assert action in decision.reason
    assert reviewer.asked == []
    assert approvals.cards_of_call(database, context.session_id, "call-1") == []


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        each
        for each in IN_A_JOBS_FOLDER
        if each[0] in ("ListComputerFolder", "SearchComputerFiles", "Read")
    ],
)
def test_a_subagents_call_into_a_coding_jobs_folder_is_refused_without_pointing_to_coding_agent(
    database: sqlite3.Connection, name: str, arguments: JsonObject
) -> None:
    base = _context(database, ScriptedReviewer(), parent="chat")
    context = _with_cloud(base)

    decision = _decide(name, arguments, context)

    assert isinstance(decision, Refused), decision
    assert "a coding job's" in decision.reason
    assert "CodingAgent" not in decision.reason
    assert "report" in decision.reason


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("Shell", {"command": "python3 -c 'print(19 * 23)'"}),
        ("Shell", {"command": "ls ~/chats", "working_directory": "~/uploads"}),
        ("Read", {"path": "~/chats/Acme/coding-jobs-notes.md"}),
        (
            "SendToUser",
            {"content": "Here it is.", "attachments": [f"~/coding-jobs/{JOB}/shot.png"]},
        ),
        (
            "SendToUser",
            {"content": "Here they are.", "attachments": [f"{MAC_REPOSITORY}/screenshots/a.png"]},
        ),
        (
            "CodingAgent",
            {
                "action": "reply",
                "job_id": JOB,
                "prompt": "Make the footer match this",
                "images": [f"~/coding-jobs/{JOB}/atlas-artifacts/after.png"],
            },
        ),
        ("PublishFile", {"path": f"~/coding-jobs/{JOB}/atlas-artifacts/after.png"}),
        ("Read", {"path": f"~/coding-jobs/{JOB}.transcript.jsonl", "offset": -1}),
        ("SearchFiles", {"pattern": "error", "path": f"~/coding-jobs/{JOB}.transcript.jsonl"}),
        ("Read", {"path": f"~/Atlas/coding-jobs/{JOB}/transcript.jsonl", "machineId": "mac-1"}),
    ],
)
def test_a_call_elsewhere_a_jobs_file_attached_to_a_message_and_its_transcript_are_not_refused(
    database: sqlite3.Connection, name: str, arguments: JsonObject
) -> None:
    base = _context(database, ScriptedReviewer())
    context = _with_coding(base)

    decision = _decide(name, arguments, context)

    assert not (isinstance(decision, Refused) and "a coding job's" in decision.reason), decision


SHOT = f"~/coding-jobs/{JOB}/atlas-artifacts/after.png"
ELSEWHERE = "~/chats/Acme/after.png"


def _attaching(path: str) -> list[tuple[str, JsonObject]]:
    shot = {"path": path}
    return [
        (
            "SaveEmailDraft",
            {
                "to": ["dana@acme.com"],
                "subject": "Pricing",
                "body": "See it.",
                "attachments": [shot],
            },
        ),
        (
            "SendEmail",
            {
                "to": ["dana@acme.com"],
                "subject": "Pricing",
                "body": "See it.",
                "attachments": [shot],
            },
        ),
        ("SendSlackMessage", {"channel": "#pricing", "body": "See it.", "attachments": [shot]}),
        ("SendIMessage", {"person": "Dana", "body": "See it.", "attachments": [shot]}),
        (
            "DraftExternalMessage",
            {
                "platform": "email",
                "to": ["dana@acme.com"],
                "body": "See it.",
                "attachments": [shot],
            },
        ),
        ("UploadFile", {"from": shot}),
        ("AttachFileToElement", {"ref": 12, "path": path}),
        ("AttachFileToElement", {"ref": 12, "paths": [path]}),
        (
            "Task",
            {
                "description": "Upload the screenshot",
                "prompt": "Upload the attached screenshot on the vendor's form.",
                "subagent_type": "executor",
                "file_attachments": [shot],
            },
        ),
    ]


@pytest.mark.parametrize(
    ("job", "elsewhere"),
    list(zip(_attaching(SHOT), _attaching(ELSEWHERE), strict=True)),
    ids=[name for name, _ in _attaching(SHOT)],
)
def test_a_jobs_file_attached_or_uploaded_goes_through_the_decision_as_any_other_file(
    database: sqlite3.Connection,
    job: tuple[str, JsonObject],
    elsewhere: tuple[str, JsonObject],
) -> None:
    def decided(name: str, arguments: JsonObject, call: str) -> Decision:
        base = _context(database, ScriptedReviewer(), call=call)
        context = _with_coding(base)
        return _decide(name, arguments, context)

    decision = decided(*job, "call-job")
    other = decided(*elsewhere, "call-elsewhere")

    assert not (isinstance(decision, Refused) and "a coding job's" in decision.reason), decision
    assert type(decision) is type(other), (decision, other)


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("Read", {"path": SHOT}),
        ("CopyToCloudComputer", {"from": {"path": SHOT}, "computer_path": "~/Desktop"}),
        (
            "SaveEmailDraft",
            {"to": ["dana@acme.com"], "subject": "Pricing", "body": f"It's at {SHOT}."},
        ),
    ],
)
def test_reading_or_copying_a_jobs_file_or_naming_it_outside_an_attachment_stays_refused(
    database: sqlite3.Connection, name: str, arguments: JsonObject
) -> None:
    base = _context(database, ScriptedReviewer())
    context = _with_coding(base)

    decision = _decide(name, arguments, context)

    assert isinstance(decision, Refused), decision
    assert "a coding job's" in decision.reason


def test_with_no_level_gate_installed_every_call_is_refused(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(levels, "_gate", None)

    decision = _decide("TodoWrite", {"todos": []}, _context(database))

    assert decision == Refused.because(NO_LEVEL_CHECK)


def test_an_action_the_user_switched_off_is_refused_saying_where_to_switch_it_on(
    database: sqlite3.Connection, account: str
) -> None:
    permission_levels.set_permission(
        database, account, "CloneGitHubRepository", enabled=False, now=NOW
    )

    decision = _decide("CloneGitHubRepository", CLONE, _context(database))

    assert isinstance(decision, Refused)
    assert decision.category == "switched_off"
    assert "switched 'Check out code' off" in decision.reason


def test_a_level_check_whose_account_the_target_cant_select_keeps_its_own_result(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    said = tool_error("Which Slack channel? Name it with channel.")

    async def gate(_name: str, _parsed: JsonObject, _context: ToolContext) -> ToolOutcome:
        return ToolOutcome(said, ok=False, summary="Which Slack channel?")

    monkeypatch.setattr(levels, "_gate", gate)

    decision = _decide("SendSlackMessage", {"text": "Hi"}, _context(database))

    assert isinstance(decision, Refused)
    assert (decision.output, decision.category) == (said, None)


def test_needs_approval_on_a_tool_that_makes_no_card_holds_the_call_on_its_card(
    database: sqlite3.Connection, account: str
) -> None:
    permission_levels.set_permission(
        database, account, "CloneGitHubRepository", level="needs_approval", now=NOW
    )

    decision = _decide("CloneGitHubRepository", CLONE, _context(database))

    assert isinstance(decision, Held)
    assert decision.context.action.permission_level == "needs_approval"
    assert decision.context.action.review_required is True
    assert decision.context.action.action_connection_id == account


def test_a_call_let_go_carries_the_level_and_account_it_was_found_in(
    database: sqlite3.Connection, account: str
) -> None:
    decision = _decide("CloneGitHubRepository", CLONE, _context(database))

    assert isinstance(decision, RunsNow)
    assert (decision.level, decision.account, decision.let_go) == ("auto_review", account, None)


def test_a_call_the_user_denied_on_its_card_is_refused_until_their_next_message(
    database: sqlite3.Connection,
) -> None:
    context = _context(database, ScriptedReviewer(otherwise=fail("no_reviewer")))
    first = _decide("UpdateRoutine", ROUTINE, context)
    assert isinstance(first, WaitsOnCard) and first.card_id is not None
    auto_review_blocks.decided(database, first.card_id, "denied", now=NOW)

    again = _decide("UpdateRoutine", ROUTINE, _call(context, "UpdateRoutine", ROUTINE, "call-2"))

    assert again == Refused.because(auto_review_gate.DENIED, "denied")


def test_a_change_while_another_card_of_the_chat_turn_waits_is_locked(
    database: sqlite3.Connection,
) -> None:
    context = _context(database, ScriptedReviewer(otherwise=fail("no_reviewer")))
    assert isinstance(_decide("UpdateRoutine", ROUTINE, context), WaitsOnCard)

    other = {**ROUTINE, "name": "Globex pricing watch"}
    decision = _decide("UpdateRoutine", other, _call(context, "UpdateRoutine", other, "call-2"))

    assert decision == Refused.because(auto_review_gate.LOCKED, "waiting")


def test_a_start_goes_ahead_while_another_card_of_the_chat_turn_waits(
    database: sqlite3.Connection,
) -> None:
    context = _context(database, ScriptedReviewer(otherwise=fail("no_reviewer")))
    assert isinstance(_decide("UpdateRoutine", ROUTINE, context), WaitsOnCard)

    decision = _decide("Task", START, _call(context, "Task", START, "call-2"))

    assert isinstance(decision, RunsNow) and decision.let_go is None


def test_a_start_denied_on_a_card_kept_from_before_starts_went_unreviewed_goes_ahead(
    database: sqlite3.Connection,
) -> None:
    context = _context(database)
    assert context.run_state.task is not None
    block = auto_review_blocks.record(
        database,
        session_id=context.session_id,
        task_id=context.run_state.task.id,
        tool="Task",
        arguments=START,
        account="Atlas",
        effect="launches a Subagent",
        site=None,
        reason="This hands Acme's pricing to a Subagent to publish.",
        proposed_allow_rule=None,
        verdict={},
        review_failed=False,
        review_id="review-1",
        run_id=None,
        now=NOW,
    )
    card = approvals.create_card(
        database,
        session_id=context.session_id,
        tool_call_id="call-1",
        connection_id=None,
        account="Atlas",
        kind=AUTO_REVIEW_CARD,
        payload={"tool": "Task", "arguments": START, "holds": None},
        summary="Hand part of this to another Atlas",
        now=NOW,
    )
    auto_review_blocks.carded(database, block.id, card.id)
    auto_review_blocks.decided(database, card.id, "denied", now=NOW)

    decision = _decide("Task", START, _call(context, "Task", START, "call-2"))

    assert isinstance(decision, RunsNow) and decision.let_go is None


def _numbers_listed(context: ToolContext) -> ToolContext:
    listed = {
        "apps": [
            {
                "pid": 42,
                "name": "Numbers",
                "bundle_id": "com.apple.iWork.Numbers",
                "checks_bundle_id": True,
            }
        ]
    }
    assert context.run_state.task is not None
    listing = _call(context, "ListComputerApps", {}, "call-0")
    tasks.complete_step(context.database, context.run_state.task, "call-0", json.dumps(listed))
    return replace(
        listing, run_state=replace(listing.run_state, tool_call_id=context.run_state.tool_call_id)
    )


def test_an_app_atlas_hasnt_found_yet_is_refused_until_it_finds_it(
    database: sqlite3.Connection,
) -> None:
    decision = _decide("ReadComputerAppState", {"pid": 42}, _context(database))
    assert decision == Refused.because(mac_app_permission.FIND_IT_FIRST)


def test_the_first_use_of_an_app_waits_on_the_card_asking_for_it_and_ends_the_run(
    database: sqlite3.Connection,
) -> None:
    context = _numbers_listed(_context(database))

    asked = _decide("ReadComputerAppState", {"pid": 42}, context)
    again = _decide(
        "ReadComputerAppState", {"pid": 42}, _call(context, "ReadComputerAppState", {}, "c-2")
    )

    assert isinstance(asked, WaitsOnCard) and asked.card_id is not None
    card = find_card(database, asked.card_id)
    assert card is not None and card.kind == MAC_APP_CARD
    assert (asked.ends_run, asked.takes_heading) == (True, False)
    assert isinstance(again, WaitsOnCard)
    assert (again.card_id, again.ends_run) == (None, True)
    assert json.loads(again.output)[mac_app_permission.ASKED] == "waiting"


def test_an_app_the_user_didnt_allow_is_refused(database: sqlite3.Connection) -> None:
    context = _numbers_listed(_context(database))
    asked = _decide("ReadComputerAppState", {"pid": 42}, context)
    assert isinstance(asked, WaitsOnCard) and asked.card_id is not None
    approvals.dismiss(database, asked.card_id, now=NOW, by="pressed")

    decision = _decide(
        "ReadComputerAppState", {"pid": 42}, _call(context, "ReadComputerAppState", {}, "c-2")
    )

    assert decision == Refused.because(
        mac_app_permission.NOT_ALLOWED.format(app="Numbers"), "denied"
    )


def test_a_call_the_task_already_has_a_card_for_repeats_that_card(
    database: sqlite3.Connection,
) -> None:
    context = _call(
        _context(database, ScriptedReviewer(otherwise=fail("no_reviewer")), trigger="job"),
        "UpdateRoutine",
        ROUTINE,
        "call-1",
    )
    assert isinstance(_decide("UpdateRoutine", ROUTINE, context), WaitsOnCard)

    decision = _decide("UpdateRoutine", ROUTINE, _call(context, "UpdateRoutine", ROUTINE, "call-2"))

    assert decision == Repeats("pending")


def test_a_call_repeated_by_its_tools_new_name_repeats_the_card_held_by_its_old_one(
    database: sqlite3.Connection,
) -> None:
    # The step ran before the tool was renamed (`routine`, UpdateRoutine now): the same call by
    # the name the tool has now is the same reviewed effect, not a second card.
    context = _call(
        _context(database, ScriptedReviewer(otherwise=fail("no_reviewer")), trigger="job"),
        "routine",
        ROUTINE,
        "call-1",
    )
    assert isinstance(_decide("UpdateRoutine", ROUTINE, context), WaitsOnCard)

    decision = _decide("UpdateRoutine", ROUTINE, _call(context, "UpdateRoutine", ROUTINE, "call-2"))

    assert decision == Repeats("pending")


# The scope check and the live evidence it reads.


def test_a_call_the_scope_gate_refuses_is_refused_with_its_reason(
    database: sqlite3.Connection,
) -> None:
    context = _context(
        database, ScriptedReviewer(), scope="This task no longer owns its execution."
    )

    decision = _decide("UpdateRoutine", ROUTINE, context)

    assert decision == Refused.because("This task no longer owns its execution.")


def test_a_website_input_with_no_cloud_computer_to_inspect_is_refused(
    database: sqlite3.Connection,
) -> None:
    decision = _decide("ClickElement", {"element": 3}, _context(database, ScriptedReviewer()))

    assert decision == Refused.because(NO_CLOUD_COMPUTER)


def test_a_tool_held_for_review_waits_on_the_card_its_review_prepares(
    database: sqlite3.Connection, account: str
) -> None:
    decision = _decide("CreateLinearIssue", ISSUE, _context(database))

    assert isinstance(decision, Held)
    assert decision.context.action.action_connection_id == account


def test_a_call_held_for_review_with_no_preparer_is_refused(
    database: sqlite3.Connection, account: str
) -> None:
    base = _context(database)
    context = replace(base, decision=replace(base.decision, prepare_review=None))

    decision = _decide("CreateLinearIssue", ISSUE, context)

    assert decision == Refused.because(NO_PREPARER)


def test_a_call_on_a_card_the_user_decided_runs_with_no_auto_review(
    database: sqlite3.Connection, account: str
) -> None:
    reviewer = ScriptedReviewer(otherwise=fail())
    base = _context(database, reviewer)
    context = replace(base, action=replace(base.action, reviewed_card_id="card-the-user-allowed"))

    decision = _decide("CreateLinearIssue", ISSUE, context)

    assert isinstance(decision, RunsNow)
    assert decision.let_go is None
    assert reviewer.asked == []


def test_a_command_the_floor_refuses_is_refused_with_no_review(
    database: sqlite3.Connection,
) -> None:
    name_cloud_computer()
    reviewer = ScriptedReviewer()
    base = _context(database, reviewer)
    context = _with_cloud(base)

    decision = _decide("Shell", {"command": "gh repo delete northwind/site --yes"}, context)

    assert isinstance(decision, Refused)
    assert decision.reason == COMMAND_REFUSED
    assert reviewer.asked == []


def test_with_only_atlas_s_chrome_a_command_for_the_cloud_computer_is_refused_with_no_card(
    database: sqlite3.Connection,
) -> None:
    name_atlas_chrome()
    reviewer = ScriptedReviewer(otherwise=fail())
    base = _context(database, reviewer)
    context = _with_cloud(base)

    decision = _decide("Shell", {"command": "curl -sO https://example.com/plan.pdf"}, context)

    assert isinstance(decision, Refused), decision
    assert "This Atlas has no cloud computer to run commands on" in decision.reason
    assert reviewer.asked == []


def test_an_auto_review_allow_lets_the_call_run_now_naming_the_users_rule(
    database: sqlite3.Connection,
) -> None:
    rule = add_rule(
        database, "Let Atlas set up its own work", "allow_automatically", "settings", now=NOW
    )
    context = _context(database, ScriptedReviewer((on(allow(rule.text), tool="UpdateRoutine"),)))

    decision = _decide("UpdateRoutine", ROUTINE, context)

    assert isinstance(decision, RunsNow)
    assert decision.let_go == LetGo("rule", rule.text)


def test_an_auto_review_block_is_refused_with_its_reason_and_no_card(
    database: sqlite3.Connection,
) -> None:
    reviewer = ScriptedReviewer((on(block("Nobody asked for a routine."), tool="UpdateRoutine"),))
    context = _context(database, reviewer)

    decision = _decide("UpdateRoutine", ROUTINE, context)

    assert isinstance(decision, Refused)
    assert decision.category == "auto_review_blocked"
    assert decision.reason.startswith("Nobody asked for a routine.")
    assert approvals.cards_of_call(database, context.session_id, "call-1") == []


def test_no_reviewer_waits_on_the_auto_review_card(database: sqlite3.Connection) -> None:
    decision = _decide(
        "UpdateRoutine",
        ROUTINE,
        _context(database, ScriptedReviewer(otherwise=fail("no_reviewer"))),
    )

    assert isinstance(decision, WaitsOnCard)
    assert decision.card_id is not None
    card = find_card(database, decision.card_id)
    assert card is not None and card.kind == AUTO_REVIEW_CARD
    assert (decision.ends_run, decision.takes_heading) == (False, True)


def test_a_rounds_call_that_needs_approval_is_left_to_its_items_check_with_no_card(
    database: sqlite3.Connection,
) -> None:
    context = _context(database, ScriptedReviewer(otherwise=fail("no_reviewer")), trigger="round")
    decision = _decide("UpdateRoutine", ROUTINE, context)
    assert isinstance(decision, LeftToCheck)
    assert json.loads(decision.output)["error"] == ROUND
    assert approvals.cards_of_call(database, context.session_id, "call-1") == []


def test_a_rounds_subagents_call_that_needs_approval_brings_no_card_either(
    database: sqlite3.Connection,
) -> None:
    context = _context(database, ScriptedReviewer(otherwise=fail("no_reviewer")), parent="round")
    decision = _decide("UpdateRoutine", ROUTINE, context)
    assert isinstance(decision, LeftToCheck)
    assert json.loads(decision.output)["error"] == ROUND_SUBAGENT
    assert database.execute("SELECT count(*) FROM approvals").fetchone() == (0,)


def test_a_round_never_reaches_an_app_on_the_users_mac() -> None:
    assert USES_AN_APP.isdisjoint(TOOLSETS["round"])
    assert "userComputerUse" in offered_in("chat")
    assert "userComputerUse" not in offered_in("round")


def test_a_call_that_only_reads_runs_now_with_nothing_checking_it(
    database: sqlite3.Connection,
) -> None:
    reviewer = ScriptedReviewer()
    decision = _decide("TodoWrite", {"todos": []}, _context(database, reviewer))
    assert isinstance(decision, RunsNow) and decision.let_go is None
    assert reviewer.asked == []
