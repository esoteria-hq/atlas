"""Executors share their task family's chat or routine folder, so the assigning chat reads
their files without a share."""

import time

from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Json, Rpc
from tests.api.woken_runs import tell
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, Matcher, ToolCall, prompt_sent
from tests.fakes.side_calls import is_side_call
from tests.waits import HANG_GUARD


def _assigned(job: str) -> Matcher:
    """Matches the requests of the Subagent assigned `job`."""
    return lambda body: "Your assignment:" in prompt_sent(body) and job in prompt_sent(body)


def _chat(body: Json) -> bool:
    """Whether the request is the chat's own turn, not a Subagent's or a side call."""
    return not is_side_call(body) and "Your assignment:" not in prompt_sent(body)


def _routine_run(body: Json) -> bool:
    return "\n## Routine run\n" in prompt_sent(body)


def _start(prompt: str) -> ToolCall:
    return ToolCall(
        "Task",
        {"subagent_type": "executor", "description": prompt, "prompt": prompt, "readonly": False},
    )


def _until_all_complete(rpc: Rpc, tasks: int) -> None:
    deadline = time.monotonic() + HANG_GUARD
    listed: list[Json] = []
    while time.monotonic() < deadline:
        listed = rpc.call("task.list")["tasks"]
        if len(listed) == tasks and all(t["status"] == "completed" for t in listed):
            return
        time.sleep(0.05)
    raise AssertionError(listed)


def _requests(fake_cloud_computer: FakeCloudComputer, path: str) -> list[Json]:
    return [r.body for r in fake_cloud_computer.requests if r.path == path]


def test_sibling_executors_write_in_the_root_chats_folder(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_openai.reply(
        _start("Gather Acme evidence"),
        _start("Pull Acme pricing"),
        when=_chat,
    )
    fake_openai.reply("Handed off.", when=_chat)
    fake_openai.reply(
        ToolCall("WriteFile", {"path": "summary.md", "content": "Acme summary"}),
        when=_assigned("Gather Acme evidence"),
    )
    fake_openai.reply("Gathered.", when=_assigned("Gather Acme evidence"))
    fake_openai.reply(
        ToolCall("WriteFile", {"path": "pricing.md", "content": "Acme pricing"}),
        when=_assigned("Pull Acme pricing"),
    )
    fake_openai.reply("Priced.", when=_assigned("Pull Acme pricing"))
    fake_openai.reply(tell("Done."), when=_chat)
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Research Acme"})
    _until_all_complete(rpc, 3)

    writes = {w["path"]: w.get("folder") for w in _requests(fake_cloud_computer, "/files/write")}
    assert writes == {"summary.md": "chats/Research Acme", "pricing.md": "chats/Research Acme"}


def test_the_chat_reads_a_file_its_subagent_wrote_without_a_share(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_openai.reply(
        _start("Write the brief"),
        when=_chat,
    )
    fake_openai.reply("Handed off.", when=_chat)
    fake_openai.reply(
        ToolCall("WriteFile", {"path": "brief.md", "content": "Acme brief"}),
        when=_assigned("Write the brief"),
    )
    fake_openai.reply("Wrote brief.md.", when=_assigned("Write the brief"))
    fake_openai.reply(ToolCall("Read", {"path": "brief.md"}), when=_chat)
    fake_openai.reply(tell("The brief says Acme."), when=_chat)
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Get a brief written"})
    _until_all_complete(rpc, 2)

    [write] = _requests(fake_cloud_computer, "/files/write")
    [read] = _requests(fake_cloud_computer, "/files/lines")
    assert write["folder"] == read["folder"] == "chats/Get a brief written"
    assert not any(r.path == "/files/share" for r in fake_cloud_computer.requests)


def test_a_routines_subagent_writes_in_the_routines_folder(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    routine = rpc.call(
        "routine.save",
        {
            "name": "Nightly leads",
            "instruction": "Refresh the leads document",
            "trigger": {"kind": "schedule", "cron": "0 2 * * *", "timezone": "UTC"},
        },
    )["routine"]
    fake_openai.reply(
        _start("Find new leads"),
        when=_routine_run,
    )
    fake_openai.reply("Handed off.", when=_routine_run)
    fake_openai.reply(
        ToolCall("WriteFile", {"path": "new-leads.md", "content": "Globex"}),
        when=_assigned("Find new leads"),
    )
    fake_openai.reply("Found.", when=_assigned("Find new leads"))
    fake_openai.reply("Done.", when=_routine_run)
    rpc.call("routine.run", {"routine_id": routine["id"]})
    _until_all_complete(rpc, 2)

    [write] = _requests(fake_cloud_computer, "/files/write")
    assert write["folder"] == "routines/Nightly leads"
