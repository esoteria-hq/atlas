"""An Atlas Code chat carries on when the user switches the program that works in it: the next one
is told what it missed, one switched back to resumes its own conversation, and each is started only
as the real program can be (Claude Code 2.1.333, Codex 0.172.0, Antigravity 1.6.2)."""

import json
import sys
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from atlas import config, config_coding_agents
from atlas.api import task_admission
from atlas.harness import code_handover, plan_usage
from atlas.harness.agent import Agent
from atlas.harness.code_program_limits import refusal_of, takes_model
from atlas.harness.events import AiChanged, MessageComplete, MessageDelta, RunEvent
from atlas.store import ai_changes, code_program_sessions, code_sessions, plan_limit_waits, tasks
from atlas.store.ai_changes import AiChange
from atlas.store.code_sessions import CodeSession
from atlas.store.db import connect
from atlas.store.display_metadata import DisplayMetadata
from atlas.store.sessions import (
    Message,
    StoredMessage,
    ToolCall,
    active_history,
    add_message,
    create_session,
)

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 12, 22, 14, 0, tzinfo=UTC)

# What `codex exec` and `codex exec resume` take, from 0.172.0's own --help. Any other option ends
# the program before it starts, as the real one does.
CODEX = """
import json, sys
argv, log, say = sys.argv[1:], LOG, SAY
VALUE = {"-c", "-m", "-i", "-o"}
resume = argv[1] == "resume"
flags = {"--json", "--skip-git-repo-check", "--ephemeral"}
VALUE |= set() if resume else {"-C", "-s", "--sandbox", "--add-dir"}
rest, words, at = argv[2:] if resume else argv[1:], [], 0
while at < len(rest):
    each = rest[at]
    if each == "--":
        words += rest[at + 1:]
        break
    if each.startswith("-") and each not in VALUE | flags | {"-"}:
        print(f"error: unexpected argument '{each}' found", file=sys.stderr)
        sys.exit(2)
    if each in VALUE:
        at += 1
    elif each not in flags:
        words.append(each)
    at += 1
with open(log, "a", encoding="utf-8") as fh:
    told = sys.stdin.read() if words[-1] == "-" else words[-1]
    fh.write(json.dumps({"by": "codex", "resumed": words[0] if resume else None,
                         "argv": argv, "told": told}) + "\\n")
if say == "limit":
    said = "You've hit your usage limit. Try again at 3:00 PM."
    print(json.dumps({"type": "thread.started", "thread_id": "thread-1"}))
    print(json.dumps({"type": "turn.failed", "error": {"message": said}}))
    sys.exit(1)
done = {"id": "f1", "type": "file_change", "status": "completed",
        "changes": [{"path": "total.py", "kind": "update"}], "diff": "@@\\n-a\\n+b"}
for each in (
    {"type": "thread.started", "thread_id": "thread-1"},
    {"type": "item.completed", "item": done},
    {"type": "item.completed",
     "item": {"id": "m1", "type": "agent_message", "text": "Codex: rounded it."}},
    {"type": "turn.completed"},
):
    print(json.dumps(each), flush=True)
"""

CLAUDE = """
import json, sys
argv, log, say = sys.argv[1:], LOG, SAY
resumed = argv[argv.index("--resume") + 1] if "--resume" in argv else None
told = sys.stdin.read()
kept = argv[argv.index("--add-dir") + 1] if "--add-dir" in argv else None
whole = open(kept + "/record.md", encoding="utf-8").read() if kept else None
with open(log, "a", encoding="utf-8") as fh:
    fh.write(json.dumps({"by": "claude", "resumed": resumed, "argv": argv, "told": told,
                         "kept": kept, "whole": whole}) + "\\n")
def out(each): print(json.dumps(each), flush=True)
if say == "lost" and resumed:
    print(f"No conversation found with session ID: {resumed}", file=sys.stderr, flush=True)
    out({"type": "result", "is_error": True, "session_id": resumed})
    sys.exit(1)
out({"type": "system", "subtype": "init", "session_id": "claude-1"})
if say == "limit":
    hit = [{"type": "text", "text": "You've hit your session limit"}]
    out({"type": "assistant", "error": "rate_limit", "message": {"content": hit}})
    out({"type": "result", "is_error": True, "session_id": "claude-1",
         "result": "You've hit your session limit \\u00b7 resets 3pm"})
    sys.exit(1)
use = {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "pytest -q"}}
out({"type": "assistant", "message": {"content": [use]}})
done = {"type": "tool_result", "tool_use_id": "t1", "content": "2 failed"}
out({"type": "user", "message": {"content": [done]}})
said = {"type": "text", "text": "Claude: two tests fail."}
out({"type": "assistant", "message": {"content": [said]}})
if say == "limit half way":
    out({"type": "result", "is_error": True, "session_id": "claude-1",
         "result": "You've hit your session limit \\u00b7 resets 3pm"})
    sys.exit(1)
out({"type": "result", "subtype": "success", "session_id": "claude-1", "is_error": False,
     "result": "Claude: two tests fail."})
"""

# `session/load` plays the old conversation back before it answers, as the protocol says.
ACP = """
import json, sys
log, say = LOG, SAY
def out(each): print(json.dumps({"jsonrpc": "2.0", **each}), flush=True)
def says(words):
    out({"method": "session/update", "params": {"update": {
        "sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": words}}}})
for raw in sys.stdin:
    asked = json.loads(raw)
    method, at = asked["method"], asked.get("id")
    if method == "initialize":
        out({"id": at, "result": {"agentCapabilities": {"loadSession": say != "keeps nothing"}}})
    elif say == "signed out":
        out({"id": at, "error": {"code": -32000, "message": "Authentication required"}})
    elif method == "session/load" and say == "lost":
        out({"id": at, "error": {"code": -32602, "message": "Unknown session"}})
    elif method in ("session/new", "session/load"):
        if method == "session/load":
            says("Old words, played back. ")
        out({"id": at, "result": {"sessionId": "acp-1"}})
    elif method == "session/prompt":
        with open(log, "a", encoding="utf-8") as fh:
            told = asked["params"]["prompt"][0]["text"]
            fh.write(json.dumps({"by": "agy", "told": told}) + "\\n")
        if say == "limit":
            out({"id": at, "error": {"code": 429, "message": "RESOURCE_EXHAUSTED: weekly"}})
            continue
        says("Antigravity: done.")
        out({"id": at, "result": {"stopReason": "end_turn"}})
"""


class Programs:
    """The coding programs on this computer, scripted, and every turn each was started on."""

    def __init__(self, folder: Path) -> None:
        self._folder, self._log = folder, folder / "turns.jsonl"
        for name in ("claude", "codex", "agy"):
            self.says(name, "")

    def says(self, name: str, say: str) -> None:
        body = {"claude": CLAUDE, "codex": CODEX, "agy": ACP}[name]
        path = self._folder / name
        path.write_text(
            f"#!{sys.executable}\n"
            + body.replace("LOG", repr(str(self._log))).replace("SAY", repr(say))
        )
        path.chmod(0o755)

    def find(self, command: str) -> Path | None:
        path = self._folder / command
        return path if path.exists() else None

    @property
    def turns(self) -> list[dict[str, Any]]:
        return [json.loads(line) for line in self._log.read_text().splitlines()]


@pytest.fixture
def programs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Programs:
    folder = tmp_path / "bin"
    folder.mkdir()
    made = Programs(folder)

    async def never_says(*_: object, **__: object) -> None:
        return None

    monkeypatch.setattr(plan_usage, "used_up_until", never_says)
    monkeypatch.setattr(config_coding_agents, "find_code_harness_binary", made.find)
    return made


class Chat:
    """One Atlas Code chat the test talks in, on whichever program it switches to."""

    def __init__(self, database: Any, workspace: Path, harness: str, model: str | None) -> None:
        self.database = database
        create_session(database, "c", source="chat", model="m", now=NOW.timestamp(), surface="code")
        bound = CodeSession("c", str(workspace), harness=harness, model_override=model)
        code_sessions.upsert(database, bound)
        language_model = config.language_model()
        self._agent = Agent(
            database, None, language_model=language_model, profile="test", clock=lambda: NOW
        )

    def switch(self, harness: str) -> None:
        bound = code_sessions.get(self.database, "c")
        assert bound is not None
        code_sessions.upsert(self.database, replace(bound, harness=harness))

    @property
    def waiting(self) -> plan_limit_waits.LimitWait | None:
        task = tasks.latest_top_level(self.database, "c")
        return plan_limit_waits.of(self.database, task) if task is not None else None

    def stop(self) -> None:
        task = tasks.latest_top_level(self.database, "c")
        assert task is not None
        tasks.stop(self.database, task.id, now=NOW.timestamp())
        self._agent.stop_descendants(task.id)

    async def ask(self, words: str) -> MessageComplete:
        """Send a message as the app does: one the chat's turn waits through carries it on."""
        waited = task_admission.resume_with_message(
            self.database, "c", owner=self._agent.owner, now=lambda: NOW
        )
        return await self._run(words, waited, words if waited else None)

    async def go_on(self) -> MessageComplete:
        """The waiting turn picked up again, as at its plan's reset."""
        task = tasks.latest_top_level(self.database, "c")
        assert task is not None
        at = NOW.timestamp()
        assert plan_limit_waits.go_on_now(self.database, "c", now=at)
        claimed = tasks.claim(self.database, task.id, self._agent.owner, now=at)
        assert claimed is not None
        return await self._run(claimed.instruction, claimed, None)

    async def _run(
        self, words: str, waited: tasks.Task | None, answer: str | None
    ) -> MessageComplete:
        run = self._agent.run(
            "c",
            words,
            trigger="chat",
            toolset="code",
            surface="code",
            resume_task=waited,
            answer_text=answer,
        )
        self.events: list[RunEvent] = [event async for event in run.events]
        return next(each for each in self.events if isinstance(each, MessageComplete))


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    folder = tmp_path / "repo"
    folder.mkdir()
    return folder


@pytest.fixture
def chat(workspace: Path) -> Iterator[Chat]:
    with closing(connect()) as database:
        yield Chat(database, workspace, "claude_code", None)


async def test_the_next_program_is_told_the_work_so_far(chat: Chat, programs: Programs) -> None:
    await chat.ask("Fix the totals in total.py. Prices are in cents.")
    chat.switch("codex")
    done = await chat.ask("Go on")

    assert done.text == "Codex: rounded it."
    told = programs.turns[1]["told"]
    assert "taking over work in progress" in told
    assert "Fix the totals in total.py. Prices are in cents." in told
    assert "- `pytest -q`: Ran command" in told
    assert "Claude: two tests fail." in told
    assert told.endswith("The user now asks:\n\nGo on")


async def test_a_program_that_worked_all_along_hears_only_the_new_message(
    chat: Chat, programs: Programs
) -> None:
    await chat.ask("Fix the totals")
    await chat.ask("And the tests")

    assert [each["told"] for each in programs.turns] == ["Fix the totals", "And the tests"]
    assert programs.turns[1]["resumed"] == "claude-1"


async def test_switching_back_resumes_and_tells_only_what_was_missed(
    chat: Chat, programs: Programs
) -> None:
    await chat.ask("Fix the totals")
    chat.switch("codex")
    await chat.ask("Round to the cent")
    chat.switch("claude_code")
    await chat.ask("Now document it")
    await chat.ask("Thanks")

    back, after = programs.turns[2], programs.turns[3]
    assert back["resumed"] == "claude-1"
    assert "While you were away" in back["told"]
    assert "Round to the cent" in back["told"] and "Codex: rounded it." in back["told"]
    assert "<files_changed>\ntotal.py\n</files_changed>" in back["told"]
    assert "Fix the totals" not in back["told"]
    assert after["told"] == "Thanks"


@pytest.mark.parametrize("mode", ["plan", "ask", "auto"])
async def test_codex_starts_and_goes_on_in_every_mode(
    chat: Chat, programs: Programs, mode: Any
) -> None:
    chat.switch("codex")
    code_sessions.set_approval_mode(chat.database, "c", mode, now=1.0)

    assert (await chat.ask("- a list, not an option")).status == "complete"
    assert (await chat.ask("And again")).status == "complete"

    assert programs.turns[0]["told"] == "- a list, not an option"
    assert programs.turns[1]["resumed"] == "thread-1"
    sandbox = "read-only" if mode == "plan" else "workspace-write"
    assert all(f'sandbox_mode="{sandbox}"' in each["argv"] for each in programs.turns)


async def test_a_conversation_the_program_lost_starts_again_on_atlass_record(
    chat: Chat, programs: Programs
) -> None:
    await chat.ask("Fix the totals")
    programs.says("claude", "lost")
    done = await chat.ask("Go on")

    assert done.status == "complete" and done.text == "Claude: two tests fail."
    assert [each["resumed"] for each in programs.turns] == [None, "claude-1", None]
    assert "Fix the totals" in programs.turns[2]["told"]


@pytest.mark.parametrize(
    ("harness", "program", "name"),
    [("claude_code", "claude", "Claude Code"), ("codex", "codex", "Codex")],
)
async def test_a_used_up_plan_says_so_and_the_next_program_has_the_question(
    chat: Chat, programs: Programs, harness: str, program: str, name: str
) -> None:
    chat.switch(harness)
    programs.says(program, "limit")
    stopped = await chat.ask("Fix the totals")

    assert stopped.status == "yielded"
    waiting = chat.waiting
    assert waiting is not None and waiting.met.plan == name
    assert waiting.met.said.startswith(f"{name} has reached its plan's usage limit")
    assert f"{name} said: You've hit your" in waiting.met.said
    assert not [each for each in chat.events if isinstance(each, MessageDelta)]
    # It never said when it resets, so the chat waits for the user to say.
    assert waiting.met.resets_at is None and waiting.goes_on_at is None


async def test_what_was_done_before_the_limit_goes_to_the_next_program(
    chat: Chat, programs: Programs
) -> None:
    programs.says("claude", "limit half way")
    assert (await chat.ask("Fix the totals")).status == "yielded"
    chat.switch("codex")
    await chat.ask("Carry on from where this stopped.")

    told = programs.turns[1]["told"]
    assert "Fix the totals" in told
    assert "- `pytest -q`: Ran command" in told and "Claude: two tests fail." in told


async def test_a_turn_the_program_refused_is_told_again(chat: Chat, programs: Programs) -> None:
    chat.switch("antigravity")
    programs.says("agy", "limit")
    assert (await chat.ask("Fix the totals")).status == "yielded"
    programs.says("agy", "")
    await chat.ask("Go on now")

    assert "Fix the totals" in programs.turns[1]["told"]
    assert programs.turns[1]["told"].endswith("Go on now")


async def test_a_turn_that_waited_goes_on_by_itself_without_being_asked_twice(
    chat: Chat, programs: Programs
) -> None:
    """Refused before it began, it is asked as at first; stopped half way, to carry on; and given
    to another program, that one hears all of it."""
    programs.says("claude", "limit")
    assert (await chat.ask("Fix the totals")).status == "yielded"
    programs.says("claude", "limit half way")
    assert (await chat.go_on()).status == "yielded"
    programs.says("claude", "")
    assert (await chat.go_on()).status == "complete"

    assert [each["told"] for each in programs.turns] == [
        "Fix the totals",
        "Fix the totals",
        code_handover.CARRY_ON,
    ]
    asked = [each for each in active_history(chat.database, "c") if each.message.role == "user"]
    assert [each.message.content for each in asked] == ["Fix the totals"]


async def test_a_waiting_turn_given_to_another_program_tells_it_what_was_done(
    chat: Chat, programs: Programs
) -> None:
    programs.says("claude", "limit half way")
    await chat.ask("Fix the totals")
    chat.switch("codex")

    assert (await chat.go_on()).status == "complete"

    told = programs.turns[1]["told"]
    assert "Fix the totals" in told and "Claude: two tests fail." in told
    assert told.endswith(code_handover.CARRY_ON)


async def test_a_program_that_keeps_no_conversations_hears_all_of_it_each_time(
    chat: Chat, programs: Programs
) -> None:
    programs.says("agy", "keeps nothing")
    chat.switch("antigravity")
    await chat.ask("Fix the totals")
    await chat.ask("And the tests")
    await chat.ask("Go on")

    assert all("Fix the totals" in each["told"] for each in programs.turns)
    assert "And the tests" in programs.turns[2]["told"]


async def test_the_chat_never_shows_in_the_programs_command_line(
    chat: Chat, programs: Programs
) -> None:
    await chat.ask("The offer is 4.2 million")
    chat.switch("codex")
    await chat.ask("Go on")

    assert not [each for each in programs.turns if "4.2 million" in json.dumps(each["argv"])]
    assert "4.2 million" in programs.turns[1]["told"]


async def test_a_resumed_acp_conversation_is_not_written_again(
    chat: Chat, programs: Programs
) -> None:
    chat.switch("antigravity")
    await chat.ask("Fix the totals")
    again = await chat.ask("And the tests")

    assert again.text == "Antigravity: done."
    said = "".join(each.text for each in chat.events if isinstance(each, MessageDelta))
    assert said == "Antigravity: done."


async def test_an_acp_program_that_lost_its_conversation_starts_again(
    chat: Chat, programs: Programs
) -> None:
    chat.switch("antigravity")
    await chat.ask("Fix the totals")
    programs.says("agy", "lost")

    # The scripted one opens a new conversation, which has nothing to load.
    assert (await chat.ask("Go on")).status == "complete"
    assert "Fix the totals" in programs.turns[1]["told"]


async def test_a_signed_out_program_says_how_to_sign_in(chat: Chat, programs: Programs) -> None:
    chat.switch("antigravity")
    programs.says("agy", "signed out")
    stopped = await chat.ask("Hi")

    assert stopped.error is not None
    assert "Nobody is signed in to Antigravity" in stopped.error and "`agy`" in stopped.error


async def test_a_model_of_another_vendors_is_left_behind(
    workspace: Path, programs: Programs
) -> None:
    with closing(connect()) as database:
        chat = Chat(database, workspace, "claude_code", "claude-opus-5-6")
        await chat.ask("Fix the totals")
        chat.switch("codex")
        await chat.ask("Go on")

    assert "claude-opus-5-6" in programs.turns[0]["argv"]
    assert "-m" not in programs.turns[1]["argv"]


def test_which_program_takes_which_model() -> None:
    assert takes_model("codex", "gpt-6-luna") and not takes_model("codex", "claude-opus-5-6")
    assert takes_model("claude_code", "sonnet") and not takes_model(
        "claude_code", "gemini-3.8-flash"
    )
    assert takes_model("claude_code", "a-name-atlas-does-not-know")
    assert takes_model("acp:opencode", "anthropic/claude-opus-5-6")


@pytest.mark.parametrize(
    ("said", "why"),
    [
        ("You've hit your weekly limit · resets Dec 25", "limit"),
        ("You've reached your Fable limit", "limit"),
        ("You've hit your usage limit. Upgrade to Pro", "limit"),
        ("You're out of usage credits", "limit"),
        ("Authentication required", "signed_out"),
        ("no rollout found for thread id 0000 (code -32600)", "lost"),
        ("Edited the rate table", None),
        ("The file has a limit of 200 lines", None),
        ("OSError: [Errno 122] Disk quota exceeded", None),
        ("src/RateLimiter.ts:12 is not a function", None),
        ("You are not logged in to GitHub. Run gh auth login", None),
        ("Not logged in · Please run /login", "signed_out"),
        ("unexpected status 401 Unauthorized: Missing bearer", "signed_out"),
        ("RESOURCE_EXHAUSTED: weekly", "limit"),
    ],
)
def test_why_a_program_refused(said: str, why: str | None) -> None:
    assert refusal_of(said) == why


def _stored(*messages: Message) -> list[StoredMessage]:
    return [StoredMessage(at, message) for at, message in enumerate(messages, start=1)]


def test_a_long_record_keeps_the_first_ask_and_the_newest_work() -> None:
    long = [Message("assistant", f"Part {at}. " + "x" * 2_000) for at in range(40)]
    history = _stored(Message("user", "Build the importer"), *long, Message("user", "Go on"))

    told = code_handover.prompt(history, "Go on", seen_through=0)

    assert len(told) < code_handover.MOST + 2_000
    assert "Build the importer" in told and "Part 39." in told and "Part 3." not in told
    assert "earlier parts of the record are left out here" in told


def test_a_file_that_failed_to_change_is_not_named_as_changed() -> None:
    def edit(call: str, path: str, *, ok: bool) -> tuple[Message, Message]:
        asked = ToolCall(call, "CodeEdit", json.dumps({"path": path}))
        summary = f"{'Edited' if ok else 'Failed to edit'} {path}"
        return (
            Message("assistant", "", tool_calls=(asked,)),
            Message(
                "tool",
                "",
                tool_call_id=call,
                display_metadata=DisplayMetadata(ok=ok, summary=summary),
            ),
        )

    history = _stored(
        Message("user", "Go"),
        *edit("1", "a.py", ok=True),
        *edit("2", "b.py", ok=False),
        Message("user", "On"),
    )
    told = code_handover.prompt(history, "On", seen_through=0)

    assert "<files_changed>\na.py\n</files_changed>" in told
    assert "- Failed to edit b.py" in told


def test_moving_the_chat_forgets_every_programs_conversation(chat: Chat) -> None:
    kept = code_program_sessions.ProgramSession("codex", "thread-1", 3)
    code_program_sessions.save(chat.database, "c", kept, now=1.0)
    assert code_program_sessions.get(chat.database, "c", "codex") == kept

    code_program_sessions.forget(chat.database, "c")

    assert code_program_sessions.get(chat.database, "c", "codex") is None


def test_a_turn_that_waited_goes_on_from_what_it_had_done() -> None:
    history = _stored(
        Message("user", "Fix the totals"),
        Message("assistant", "Half of them are right now."),
    )

    same = code_handover.prompt(history, "Fix the totals", seen_through=2)
    another = code_handover.prompt(history, "Fix the totals", seen_through=0)

    assert same == code_handover.CARRY_ON
    assert "Fix the totals" in another and "Half of them are right now." in another
    assert another.endswith(code_handover.CARRY_ON)


def _gone(folder: str) -> bool:
    return not Path(folder).exists()


async def test_what_the_record_leaves_out_is_in_a_file_for_that_turn_only(
    chat: Chat, programs: Programs
) -> None:
    """The next program is told where the rest is: all that was said, and what commands printed."""
    chat.switch("codex")
    await chat.ask("The supplier's code for Acme is QX-7741")
    for at in range(12):
        await chat.ask(f"Look at module {at}. " + "It should read well. " * 150)
    chat.switch("claude_code")
    await chat.ask("What is Acme's code?")

    turn = programs.turns[-1]
    assert str(Path(turn["kept"]) / "record.md") in turn["told"]
    assert "Look at module 3." not in turn["told"] and "Look at module 3." in turn["whole"]
    assert "QX-7741" in turn["whole"]
    assert _gone(turn["kept"])


async def test_a_program_that_missed_nothing_is_given_no_file(
    chat: Chat, programs: Programs
) -> None:
    await chat.ask("Fix the totals")
    await chat.ask("And the tests")

    assert [each["kept"] for each in programs.turns] == [None, None]


async def test_the_chat_keeps_where_another_program_took_over(
    chat: Chat, programs: Programs
) -> None:
    await chat.ask("Fix the totals")
    assert not [each for each in chat.events if isinstance(each, AiChanged)]
    programs.says("claude", "limit")
    await chat.ask("And the tests")
    chat.switch("codex")
    await chat.go_on()

    [changed] = [each for each in chat.events if isinstance(each, AiChanged)]
    assert changed.change == AiChange("Codex", "Claude Code", at_its_limit=True, until=None)
    assert isinstance(chat.events[0], AiChanged)
    assert list(ai_changes.in_chat(chat.database, "c").values()) == [changed.change]
    chat.switch("claude_code")
    programs.says("claude", "")
    await chat.ask("Thanks")
    assert [each.change for each in chat.events if isinstance(each, AiChanged)] == [
        AiChange("Claude Code", "Codex")
    ]


async def test_stop_works_while_the_plan_is_asked_when_it_resets(
    chat: Chat, programs: Programs, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def stopped_meanwhile(*_: object, **__: object) -> None:
        chat.stop()

    monkeypatch.setattr(plan_usage, "used_up_until", stopped_meanwhile)
    programs.says("claude", "limit half way")

    assert (await chat.ask("Fix the totals")).status == "interrupted"
    assert chat.waiting is None


async def test_a_program_picked_while_the_plan_is_asked_is_not_left_waiting(
    chat: Chat, programs: Programs, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def switched_meanwhile(*_: object, **__: object) -> float:
        chat.switch("codex")
        return NOW.timestamp() + 3 * 86_400

    monkeypatch.setattr(plan_usage, "used_up_until", switched_meanwhile)
    programs.says("claude", "limit half way")

    assert (await chat.ask("Fix the totals")).status == "yielded"

    waiting = chat.waiting
    assert waiting is not None and waiting.goes_on_at is not None
    assert waiting.goes_on_at <= NOW.timestamp() + 60


async def test_a_record_that_cannot_be_deleted_loses_none_of_the_turn(
    chat: Chat, programs: Programs, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On Windows a file still open can't be."""

    def in_use(*_: object, **__: object) -> None:
        raise PermissionError(13, "in use")

    await chat.ask("Fix the totals")
    chat.switch("codex")
    with monkeypatch.context() as held:
        held.setattr("os.unlink", in_use)
        held.setattr("os.rmdir", in_use)
        done = await chat.ask("Go on")

    assert done.status == "complete"
    assert active_history(chat.database, "c")[-1].message.content == "Codex: rounded it."


async def test_a_turn_whose_ask_was_compressed_goes_on_from_its_own_words(
    chat: Chat, programs: Programs
) -> None:
    programs.says("claude", "limit")
    await chat.ask("Fix the totals")
    message = active_history(chat.database, "c")[0]
    summary = Message("user", "Earlier they talked of taxes.", summary=True)
    chat.database.execute("UPDATE messages SET active = 0 WHERE id = ?", (message.id,))
    add_message(chat.database, "c", summary, now=NOW.timestamp())
    chat.switch("codex")

    await chat.go_on()

    assert "The user now asks:\n\nEarlier they" not in programs.turns[1]["told"]
