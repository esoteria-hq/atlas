"""File-write Auto Review classifier, sensitive path floor, and gate integration."""

import asyncio
import hashlib
import json
import sqlite3
import uuid
from datetime import UTC, datetime

import pytest

from atlas.card_kinds import AUTO_REVIEW_CARD
from atlas.memory.store import MemoryStore
from atlas.store import auto_review_blocks, sessions, tasks
from atlas.store.approvals import Card, find_card
from atlas.store.auto_review_blocks import FLOOR_HELD
from atlas.store.reviewed_calls import LetGo, on_the_cloud_computer
from atlas.tools import auto_review_gate, file_write_review
from atlas.tools.action_decision.decision import Refused, WaitsOnCard
from atlas.tools.file_write_review import (
    MAX_WHOLE_CONTENT_CHARS,
    PREVIEW_EDGE_CHARS,
    PREVIEW_GAP,
    FileWriteTarget,
    classifier_arguments,
    floor_reason,
    inspect_write,
    runs_on_its_own,
)
from atlas.tools.registry import JsonObject, ToolContext
from atlas.tools.tool_context import (
    ActionContext,
    AutoReviewer,
    DecisionContext,
    DispatchedCall,
    RunContext,
)
from tests.fakes.scripted_reviewer import ScriptedReviewer, allow, block, on

NOW = 1791532800.0


@pytest.fixture
def database(database_in_memory: sqlite3.Connection) -> sqlite3.Connection:
    return database_in_memory


def _context(
    database: sqlite3.Connection,
    reviewer: AutoReviewer | None,
    *,
    dispatched: DispatchedCall | None = None,
    subagent: bool = False,
) -> ToolContext:
    session = uuid.uuid4().hex
    sessions.create_session(database, session, source="chat", model="gpt-6-luna", now=NOW)
    message = sessions.add_message(database, session, sessions.Message("user", "Write it"), now=NOW)
    task = tasks.begin(
        database,
        session_id=session,
        message_id=message,
        instruction="Write it",
        trigger="chat",
        toolset="chat",
        owner="runner",
        now=NOW,
    )
    if subagent:
        child_session = uuid.uuid4().hex
        sessions.create_session(database, child_session, source="job", model="gpt-6-luna", now=NOW)
        child_message = sessions.add_message(
            database, child_session, sessions.Message("user", "Write it"), now=NOW
        )
        task = tasks.begin(
            database,
            session_id=child_session,
            message_id=child_message,
            instruction="Write it",
            trigger="job",
            toolset="child",
            owner="runner",
            parent_id=task.id,
            subagent_type="knowledgeWork",
            now=NOW,
        )
        session = child_session

    async def authorize(_name: str, _arguments: JsonObject, _context: ToolContext) -> None:
        return None

    return ToolContext(
        session_id=session,
        memory=MemoryStore(),
        database=database,
        clock=lambda: datetime.fromtimestamp(NOW, UTC),
        run_state=RunContext(
            trigger="job" if subagent else "chat",
            tool_call_id="call-1",
            task=task,
        ),
        decision=DecisionContext(
            authorize=authorize,
            authority_guard=lambda: None,
            auto_review=reviewer,
            dispatched=dispatched,
        ),
        action=ActionContext(permission_level="auto_review"),
    )


def _auto_review_card(output: str, database: sqlite3.Connection) -> Card:
    card = find_card(database, json.loads(output)["approval_id"])
    assert card is not None
    assert card.kind == AUTO_REVIEW_CARD
    return card


def test_small_utf8_text_is_seen_whole_with_exact_size_and_sha256() -> None:
    content = "hello café\nworld\t✓\n"
    target = inspect_write({"path": "~/notes.txt", "content": content})

    assert target is not None
    assert target == FileWriteTarget(
        path="~/notes.txt",
        size_bytes=len(content.encode("utf-8")),
        sha256=hashlib.sha256(content.encode("utf-8")).hexdigest(),
        binary=False,
        seen_whole=True,
        preview=content,
        preview_truncated=False,
    )
    assert classifier_arguments(target) == {
        "path": "~/notes.txt",
        "size_bytes": len(content.encode("utf-8")),
        "sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
        "contents_binary": False,
        "contents_preview": content,
        "contents_preview_truncated": False,
    }
    assert floor_reason(target) is None


def test_whole_content_boundary_and_head_tail_preview() -> None:
    exact = "a" * MAX_WHOLE_CONTENT_CHARS
    fits = inspect_write({"path": "~/exact.txt", "content": exact})
    assert fits is not None
    assert fits.seen_whole is True
    assert fits.preview_truncated is False
    assert fits.preview == exact

    over = (
        "A" * PREVIEW_EDGE_CHARS
        + ("m" * (MAX_WHOLE_CONTENT_CHARS - 999))
        + "Z" * PREVIEW_EDGE_CHARS
    )
    too_big = inspect_write({"path": "~/big.csv", "content": over})
    assert too_big is not None
    assert too_big.binary is False
    assert too_big.seen_whole is False
    assert too_big.preview_truncated is True
    assert too_big.preview == ("A" * PREVIEW_EDGE_CHARS) + PREVIEW_GAP + ("Z" * PREVIEW_EDGE_CHARS)
    assert floor_reason(too_big) is None


def test_escape_heavy_text_past_serialized_limit_is_truncated() -> None:
    content = "\n" * 40_000
    target = inspect_write({"path": "~/newlines.txt", "content": content})

    assert target is not None
    assert target.binary is False
    assert target.seen_whole is False
    assert target.preview_truncated is True
    assert len(target.preview) == PREVIEW_EDGE_CHARS * 2 + len(PREVIEW_GAP)


@pytest.mark.parametrize(
    "content",
    [
        "hello\x00world",
        "\x01\x02\x03\x04\x05",
        "\x89PNG\r\n\x1a\nIHDR",
        "bad\ud800surrogate",
    ],
)
def test_binary_content_is_detected_sanitized_and_held_by_floor(content: str) -> None:
    target = inspect_write({"path": "~/data.bin", "content": content})

    assert target is not None
    assert target.binary is True
    assert target.seen_whole is False
    assert "\x00" not in target.preview
    assert "\ufffd" in target.preview
    assert floor_reason(target) == (
        "It is binary data, which Auto-review can't read, so it needs your approval."
    )


def test_large_binary_preview_is_bounded_and_sanitized() -> None:
    content = "\x00" * 2000
    target = inspect_write({"path": "~/blob.bin", "content": content})

    assert target is not None
    assert target.binary is True
    assert target.preview_truncated is True
    assert target.preview == ("\ufffd" * PREVIEW_EDGE_CHARS) + PREVIEW_GAP + (
        "\ufffd" * PREVIEW_EDGE_CHARS
    )


@pytest.mark.parametrize(
    "path",
    [
        "/etc/crontab",
        "//etc/hosts",
        "/usr/local/bin/tool",
        "/bin/sh",
        "/sbin/init",
        "/var/spool/cron/crontabs/root",
        "~/.ssh/authorized_keys",
        "/data/home/.ssh/config",
        "~/bin/helper",
        "work/bin/run",
        "repo/.git/hooks/pre-commit",
        "bare.git/config",
        "repo/.gitmodules",
        "~/.gitconfig",
        "~/.config/git/ignore",
        "~/.config/autostart/app.desktop",
        "/data/home/.config/systemd/user/agent.service",
        "~/.bashrc",
        "~/sub/../.bashrc",
        ".bash_profile",
        ".bash_login",
        ".bash_logout",
        ".profile",
        ".zshrc",
        ".zshenv",
        ".zprofile",
        ".zlogin",
        ".zlogout",
        ".kshrc",
        ".cshrc",
        ".tcshrc",
        ".login",
        ".logout",
        "scripts/deploy.sh",
        "~/run.bash",
        "~/setup.zsh",
        "~/a.ksh",
        "~/a.csh",
        "~/a.tcsh",
        "~/a.fish",
        "~/open.command",
        "~/UPPER.SH",
    ],
)
def test_sensitive_paths_run_on_their_own(path: str) -> None:
    assert runs_on_its_own(path) is True


@pytest.mark.parametrize(
    "path",
    [
        "~/report.csv",
        "work/notes.md",
        "~/cabin/data.txt",
        "~/my.git.txt",
        "~/.config/atlas/settings.json",
        "~/analysis.py",
        "~/index.ts",
    ],
)
def test_ordinary_paths_do_not_run_on_their_own(path: str) -> None:
    assert runs_on_its_own(path) is False


def test_large_sensitive_write_is_held_by_floor_while_small_sensitive_write_goes_to_reviewer() -> (
    None
):
    small = inspect_write({"path": "~/.bashrc", "content": "export FOO=1\n"})
    large = inspect_write({"path": "~/.bashrc", "content": "x" * (MAX_WHOLE_CONTENT_CHARS + 1)})

    assert small is not None and floor_reason(small) is None
    assert large is not None
    assert floor_reason(large) == (
        "Auto-review can't read all of it, and Atlas's cloud computer runs or trusts a file at"
        " this path on its own, so it needs your approval."
    )


def test_write_file_is_classified_as_on_the_cloud_computer() -> None:
    assert on_the_cloud_computer("WriteFile") is True


def test_notepad_and_mac_writes_skip_cloud_auto_review(database: sqlite3.Connection) -> None:
    reviewer = ScriptedReviewer(otherwise=block("Should not be called."))
    context = _context(database, reviewer)

    notepad = asyncio.run(
        auto_review_gate.as_it_runs(
            "WriteFile", {"path": "notepad/plan.md", "content": "notes"}, context
        )
    )
    mac = asyncio.run(
        auto_review_gate.as_it_runs(
            "WriteFile",
            {"path": "~/Documents/plan.md", "content": "notes", "machineId": "mac-1"},
            context,
        )
    )

    assert notepad is None
    assert mac is None
    assert reviewer.asked == []


def test_small_and_large_non_sensitive_writes_send_preview_metadata_to_reviewer(
    database: sqlite3.Connection,
) -> None:
    reviewer = ScriptedReviewer((on(allow(), tool="WriteFile"),))
    context = _context(database, reviewer)

    small_let_go = asyncio.run(
        auto_review_gate.as_it_runs("WriteFile", {"path": "~/a.txt", "content": "hi"}, context)
    )
    big_content = (
        "H" * PREVIEW_EDGE_CHARS + "x" * MAX_WHOLE_CONTENT_CHARS + "T" * PREVIEW_EDGE_CHARS
    )
    large_let_go = asyncio.run(
        auto_review_gate.as_it_runs(
            "WriteFile", {"path": "~/big.csv", "content": big_content}, context
        )
    )

    assert small_let_go == LetGo("auto_review")
    assert large_let_go == LetGo("auto_review")
    first, second = reviewer.asked
    assert first.account == "the cloud computer"
    assert first.arguments == {
        "path": "~/a.txt",
        "size_bytes": 2,
        "sha256": hashlib.sha256(b"hi").hexdigest(),
        "contents_binary": False,
        "contents_preview": "hi",
        "contents_preview_truncated": False,
    }
    assert second.arguments["path"] == "~/big.csv"
    assert second.arguments["contents_preview_truncated"] is True
    assert second.arguments["contents_binary"] is False
    assert second.arguments["contents_preview"] == (
        ("H" * PREVIEW_EDGE_CHARS) + PREVIEW_GAP + ("T" * PREVIEW_EDGE_CHARS)
    )
    assert "content" not in second.arguments


def test_binary_and_large_sensitive_writes_are_held_by_floor_without_calling_reviewer(
    database: sqlite3.Connection,
) -> None:
    reviewer = ScriptedReviewer(otherwise=allow())
    context = _context(database, reviewer)

    binary_wait = asyncio.run(
        auto_review_gate.as_it_runs(
            "WriteFile", {"path": "~/blob.bin", "content": "a\x00b"}, context
        )
    )
    sensitive_wait = asyncio.run(
        auto_review_gate.as_it_runs(
            "WriteFile",
            {"path": "~/scripts/deploy.sh", "content": "a" * (MAX_WHOLE_CONTENT_CHARS + 10)},
            context,
        )
    )

    assert reviewer.asked == []
    assert isinstance(binary_wait, WaitsOnCard)
    assert isinstance(sensitive_wait, WaitsOnCard)
    binary_card = _auto_review_card(binary_wait.output, database)
    sensitive_card = _auto_review_card(sensitive_wait.output, database)
    assert binary_card.payload["reason"] == file_write_review.BINARY_REASON
    assert sensitive_card.payload["reason"] == file_write_review.SENSITIVE_TRUNCATED_REASON
    binary_block = auto_review_blocks.of_card(database, binary_card.id)
    assert binary_block is not None and binary_block.verdict["decision"] == FLOOR_HELD


def test_exact_allowance_matches_exact_bytes_only(database: sqlite3.Connection) -> None:
    reviewer = ScriptedReviewer(otherwise=block("No."))
    context = _context(database, reviewer, subagent=True)
    exact_args = {"path": "~/blob.bin", "content": "payload\x00v1"}

    waits = asyncio.run(auto_review_gate.as_it_runs("WriteFile", exact_args, context))
    assert isinstance(waits, WaitsOnCard)
    card = _auto_review_card(waits.output, database)
    auto_review_blocks.decided(database, card.id, "allowed_once", now=NOW + 1)

    changed = asyncio.run(
        auto_review_gate.as_it_runs(
            "WriteFile", {"path": "~/blob.bin", "content": "payload\x00v2"}, context
        )
    )
    assert isinstance(changed, WaitsOnCard)

    exact = asyncio.run(auto_review_gate.as_it_runs("WriteFile", exact_args, context))
    assert exact == LetGo("yes")


def test_allow_once_on_normal_write_does_not_bypass_floor_on_binary_write(
    database: sqlite3.Connection,
) -> None:
    reviewer = ScriptedReviewer(otherwise=block("Blocked by reviewer."))
    context = _context(database, reviewer)
    normal_args = {"path": "~/a.txt", "content": "hello"}

    refused = asyncio.run(auto_review_gate.as_it_runs("WriteFile", normal_args, context))
    assert isinstance(refused, Refused)

    assert context.run_state.task is not None
    retry_ctx = ToolContext(
        session_id=context.session_id,
        memory=context.memory,
        database=database,
        clock=context.clock,
        run_state=context.run_state,
        decision=DecisionContext(
            authorize=context.decision.authorize,
            authority_guard=context.decision.authority_guard,
            auto_review=reviewer,
            dispatched=DispatchedCall("WriteFile", normal_args, asks_approval=True),
        ),
        action=context.action,
    )
    waits = asyncio.run(auto_review_gate.as_it_runs("WriteFile", normal_args, retry_ctx))
    assert isinstance(waits, WaitsOnCard)
    card = _auto_review_card(waits.output, database)
    auto_review_blocks.decided(database, card.id, "allowed_once", now=NOW + 1)

    # Another normal write is covered this turn, but a binary write is still held by the floor.
    second_normal = asyncio.run(
        auto_review_gate.as_it_runs("WriteFile", {"path": "~/b.txt", "content": "ok"}, context)
    )
    assert second_normal == LetGo("allowed_once")

    binary_wait = asyncio.run(
        auto_review_gate.as_it_runs(
            "WriteFile", {"path": "~/blob.bin", "content": "bin\x00data"}, context
        )
    )
    assert isinstance(binary_wait, WaitsOnCard)


def test_safe_media_binary_write_goes_to_reviewer_with_mime_metadata(
    database: sqlite3.Connection,
) -> None:
    reviewer = ScriptedReviewer((on(allow(), tool="WriteFile"),))
    context = _context(database, reviewer)
    png_content = "\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"

    let_go = asyncio.run(
        auto_review_gate.as_it_runs(
            "WriteFile", {"path": "/workspace/chart.png", "content": png_content}, context
        )
    )

    assert let_go == LetGo("auto_review")
    [asked] = reviewer.asked
    assert asked.arguments["media_type"] == "image/png"
    assert asked.arguments["contents_binary"] is True
    assert asked.arguments["contents_preview"] == ""


def test_paired_write_file_does_not_double_escalate_after_shell_approved_in_turn(
    database: sqlite3.Connection,
) -> None:
    reviewer = ScriptedReviewer(otherwise=block("Blocked by reviewer."))
    context = _context(database, reviewer)
    shell_args = {"command": "python3 /workspace/helper_script.py"}

    refused = asyncio.run(auto_review_gate.as_it_runs("Shell", shell_args, context))
    assert isinstance(refused, Refused)

    assert context.run_state.task is not None
    retry_ctx = ToolContext(
        session_id=context.session_id,
        memory=context.memory,
        database=database,
        clock=context.clock,
        run_state=context.run_state,
        decision=DecisionContext(
            authorize=context.decision.authorize,
            authority_guard=context.decision.authority_guard,
            auto_review=reviewer,
            dispatched=DispatchedCall("Shell", shell_args, asks_approval=True),
        ),
        action=context.action,
    )
    waits = asyncio.run(auto_review_gate.as_it_runs("Shell", shell_args, retry_ctx))
    assert isinstance(waits, WaitsOnCard)
    shell_card = _auto_review_card(waits.output, database)
    auto_review_blocks.decided(database, shell_card.id, "allowed_once", now=NOW + 1)

    # Ordinary workspace write to the paired script proceeds without a second card,
    # while a sensitive path (.bashrc) still escalates normally.
    paired_write = asyncio.run(
        auto_review_gate.as_it_runs(
            "WriteFile", {"path": "/workspace/helper_script.py", "content": "print(1)\n"}, context
        )
    )
    assert paired_write == LetGo("allowed_once")

    sensitive_write = asyncio.run(
        auto_review_gate.as_it_runs(
            "WriteFile", {"path": "~/.bashrc", "content": "export X=1\n"}, context
        )
    )
    assert isinstance(sensitive_write, Refused)
