"""Browser history trials preserve exact observations, source identity and fresh state, in the
computerUse Subagent that browsed."""

import json

import pytest

from atlas import paths
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.tool_runs import Json, browse, in_computer_use
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, Part, ToolCall, Usage, conversation
from tests.fakes.side_calls import is_side_call


def _latest_in_computer_use(fake_openai: FakeOpenAI) -> Json:
    """The computerUse Subagent's newest request."""
    *_, latest = (body for body in fake_openai.requests if in_computer_use(body))
    return latest


def tool_output(fake_openai: FakeOpenAI, call_id: str) -> Json:
    """The latest browser worker request carrying this result, including its API projection."""
    for request in reversed(fake_openai.requests):
        if not in_computer_use(request):
            continue
        for item in conversation(request):
            if item.get("call_id") == call_id and item["type"] == "function_call_output":
                return json.loads(item["output"])
    raise AssertionError(f"The browser worker never read {call_id}'s result.")


def _resumed(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    session: str,
    asked: str,
    *steps: Part,
    usage: Usage | None = None,
) -> None:
    """A chat turn in `session` that resumes its finished computerUse Subagent with `asked`, the
    Subagent answering `steps`, one model step each (the last one with `usage`)."""
    [*_, child] = [task for task in rpc.call("task.list")["tasks"] if task["parent_id"]]
    start = {
        "subagent_type": "computerUse",
        "description": "The pages",
        "prompt": asked,
        "resume": child["id"],
        "run_in_background": False,
    }
    fake_openai.reply(
        ToolCall("Task", start),
        when=lambda body: not in_computer_use(body) and not is_side_call(body),
    )
    *earlier, last = steps
    for step in earlier:
        fake_openai.reply(step, when=in_computer_use)
    fake_openai.reply(last, usage=usage, when=in_computer_use)
    rpc.submit(session, asked)


@pytest.mark.parametrize("pilot", [False, True])
def test_old_browser_observations_compact_only_in_the_pilot_and_keep_readable_originals(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer, pilot: bool
) -> None:
    name_cloud_computer()
    if pilot:
        with paths.config_file().open("a") as settings:
            settings.write("\ntoken_trials:\n  browser_history_compaction: true\n")
    reads: list[ToolCall] = []
    for number in range(6):
        url = f"https://catalog.example/lead-{number}"
        text = "\n".join(f"Lead {number} region {i}: verified renewal 42000" for i in range(180))
        fake_cloud_computer.page(url, title=f"Lead {number}", snapshot=text)
        reads.append(ToolCall("OpenUrl", {"url": url}, call_id=f"read-{number}"))
    session = browse(
        fake_openai,
        rpc,
        "Review the six requested lead pages and keep their source evidence.",
        *reads,
        report="Reviewed all six leads.",
    )
    first, latest = tool_output(fake_openai, "read-0"), tool_output(fake_openai, "read-5")
    assert "Lead 5 region 179" in latest["snapshot"] and "history" not in latest
    if not pilot:
        assert "Lead 0 region 0" in first["snapshot"] and "history" not in first
        return
    assert first["snapshot"] == "" and first["history"]["historical"] is True
    assert first["url"] == "https://catalog.example/lead-0" and first["untrusted"]
    original = first["history"]["original"]
    prefix = {
        item["call_id"]: item["output"]
        for item in _latest_in_computer_use(fake_openai)["input"]
        if item.get("call_id") in {"read-0", "read-1", "read-2", "read-3"}
        and item["type"] == "function_call_output"
    }
    assert original.startswith("saved/") and original.endswith(".txt")
    raw = next(
        item
        for item in _latest_in_computer_use(fake_openai)["input"]
        if item.get("call_id") == "read-0" and item["type"] == "function_call_output"
    )
    source = json.loads(raw["output"])["atlas_source"]
    assert source["authority"] == "evidence" and source["tool"] == "OpenUrl"
    assert source["call_id"] == "read-0"
    _resumed(
        fake_openai,
        rpc,
        session,
        "Read the original first lead observation from the retained file.",
        ToolCall("Read", {"path": original, "offset": 1, "limit": 100}, call_id="reread"),
        "Retained the original facts.",
    )
    restored = json.dumps(tool_output(fake_openai, "reread"))
    assert "Lead 0 region 0" in restored and "Lead 0 region 179" in restored
    assert original == tool_output(fake_openai, "read-0")["history"]["original"]
    latest = _latest_in_computer_use(fake_openai)
    calls = [item for item in conversation(latest) if item["type"] == "function_call_output"]
    assert len(calls) == 7
    for item in latest["input"]:
        if item["type"] == "function_call_output" and item["call_id"] in prefix:
            assert item["output"] == prefix[item["call_id"]]


def test_browser_outcomes_and_originals_survive_general_pruning_and_continuation(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    from tests.api.test_ws_compression import LONG_BRIEF, PAST_THE_THRESHOLD

    name_cloud_computer()
    with paths.config_file().open("a") as settings:
        settings.write("\ntoken_trials:\n  browser_history_compaction: true\n")
    fake_cloud_computer.action_results["/browser/scroll"] = {
        "control": {
            "selected": ["one.csv", "two.csv"],
            "matches": True,
            "detail": "Selection verified; not submitted.",
        },
        "download_updates": [{"path": "downloads/result.csv", "name": "result.csv", "size": 42}],
        "download_status": [
            {
                "id": "export-1",
                "name": "result.csv",
                "state": "unknown",
                "received": 42,
                "detail": "Completion could not be verified; do not repeat.",
            }
        ],
    }
    steps: list[ToolCall] = []
    for number in range(16):
        url = f"https://catalog.example/account-{number}"
        text = "\n".join(f"Account {number} fact {i}: verified renewal 42000" for i in range(500))
        fake_cloud_computer.page(url, title=f"Account {number}", snapshot=text)
        steps.append(ToolCall("OpenUrl", {"url": url}, call_id=f"page-{number}"))
        steps.append(ToolCall("ScrollPage", {"direction": "down"}, call_id=f"state-{number}"))
    session = browse(
        fake_openai,
        rpc,
        "Review the sixteen account pages and retain the observed file outcomes.",
        *steps,
        report="Recorded all sixteen accounts.",
    )
    original = tool_output(fake_openai, "state-0")["history"]["original"]
    # The computerUse Subagent that saw the pages carries on with them, its context growing past
    # the threshold.
    _resumed(
        fake_openai, rpc, session, "Keep this long background analysis in context.", LONG_BRIEF
    )
    _resumed(
        fake_openai,
        rpc,
        session,
        "Retain these facts for the follow-up.",
        "Noted.",
        usage=PAST_THE_THRESHOLD,
    )
    _resumed(
        fake_openai,
        rpc,
        session,
        "Which file outcomes still need verification?",
        "Continue with the retained file outcomes.",
    )
    old = tool_output(fake_openai, "state-0")
    assert old["history"]["original"] == original
    assert old["control"]["selected"] == ["one.csv", "two.csv"]
    assert old["control"]["matches"] is True
    assert old["download_updates"][0]["path"] == "downloads/result.csv"
    assert old["download_status"][0]["state"] == "unknown"
    assert "do not repeat" in old["download_status"][0]["detail"]
    _resumed(
        fake_openai,
        rpc,
        session,
        "Read the original account observation before deciding what to do next.",
        ToolCall("Read", {"path": original, "offset": 1, "limit": 100}, call_id="recover"),
        "Recovered original account facts and uncertainty.",
    )
    reread = json.dumps(tool_output(fake_openai, "recover"))
    assert "Account 0 fact 499" in reread and "Selection verified" in reread

    from tests.fakes.side_calls import is_compression_call

    fake_openai.fail(400, "context_length_exceeded", when=in_computer_use)
    fake_openai.reply(
        "Sixteen account observations retained. one.csv and two.csv were selected, not submitted. "
        "downloads/result.csv has an unknown completion; do not repeat it. Original: " + original,
        when=is_compression_call,
    )
    _resumed(
        fake_openai,
        rpc,
        session,
        "Continue after the context boundary while preserving export uncertainty.",
        "Continued from retained account evidence.",
    )
    summaries = [body for body in fake_openai.side_requests if is_compression_call(body)]
    assert len(summaries) == 1
    supplied = json.dumps(conversation(summaries[0]))
    assert "one.csv" in supplied and "two.csv" in supplied and "do not repeat" in supplied
    assert original in supplied
    _resumed(
        fake_openai,
        rpc,
        session,
        "Reread the retained original account facts after compression.",
        ToolCall("Read", {"path": original, "offset": 1, "limit": 100}, call_id="after-summary"),
        "Original evidence is still readable after general compression.",
    )
    assert "Account 0 fact 499" in json.dumps(tool_output(fake_openai, "after-summary"))
