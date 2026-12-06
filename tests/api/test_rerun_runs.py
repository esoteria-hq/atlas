"""Rerun a whole run: today's harness from the run's recorded start, on a throwaway copy of the
profile, each tool answered from the Trace; where it asks for something the Trace never recorded,
it stops and says what it wanted. Nothing of the rep's is touched."""

import asyncio
import json
from contextlib import closing
from pathlib import Path

import pytest

from atlas import paths, rerun_run
from atlas.store import runs
from atlas.store.db import connect
from tests.api.atlas_goals import make_open_item_check
from tests.api.memory_calls import entries_on_disk
from tests.api.rpc import Rpc
from tests.api.test_rerun_calls import held_counts
from tests.api.test_routine_delivery import completed
from tests.api.widgets import widget_arguments
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent
from tests.fakes.side_calls import is_side_call
from tests.trace_command_cases import chat

REMEMBER = {"action": "write", "section": "Notes", "fact": "Covers the Nordics."}


def _remembered(fake_openai: FakeOpenAI) -> runs.Run:
    fake_openai.reply(ToolCall("UpdateMemory", REMEMBER, call_id="call-1"))
    fake_openai.reply("Saved.")
    chat(fake_openai, "Remember that I cover the Nordics")
    with closing(connect()) as database:
        [run] = runs.recent(database)
        return run


def _rerun(fake_openai: FakeOpenAI, run: runs.Run, tmp_path: Path) -> rerun_run.WholeRerun:
    with closing(connect()) as database:
        return asyncio.run(
            rerun_run.whole(database, run.id, fake_openai.client(), home=tmp_path / "rerun")
        )


def test_a_run_rerun_the_same_way_follows_its_path_from_the_trace(
    fake_openai: FakeOpenAI, isolated_home: Path, tmp_path: Path
) -> None:
    run = _remembered(fake_openai)
    held, memory = held_counts(), entries_on_disk(isolated_home, "USER.md")
    before = len(fake_openai.requests)
    fake_openai.reply(ToolCall("UpdateMemory", REMEMBER, call_id="call-9"))
    fake_openai.reply("Saved again.")

    again = _rerun(fake_openai, run, tmp_path)

    assert [(step.name, step.recorded) for step in again.steps] == [("UpdateMemory", True)]
    assert (again.diverged, again.recorded_answer, again.answer) == (None, "Saved.", "Saved again.")
    # What the Rerun's own calls cost, apart from the rep's.
    assert again.cost_usd > 0
    # The Rerun's first call sent the message the run answered, at the time it was sent.
    first = fake_openai.requests[before]
    said = [
        item["content"]
        for item in first["input"]
        if item.get("role") == "user" and "atlas_context_evidence" not in str(item["content"])
    ][-1]
    assert "Remember that I cover the Nordics" in said and "[Now:" in said
    assert held_counts() == held and entries_on_disk(isolated_home, "USER.md") == memory
    assert not (tmp_path / "rerun").exists()


def test_a_rerun_runs_in_its_copy_and_puts_the_profile_back_even_when_it_fails(
    fake_openai: FakeOpenAI, isolated_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = _remembered(fake_openai)
    homes: list[Path] = []

    async def fails(*_arguments: object) -> None:
        homes.append(paths.atlas_home())
        raise RuntimeError("the rerun failed")

    monkeypatch.setattr(rerun_run, "_again", fails)

    with pytest.raises(RuntimeError, match="the rerun failed"):
        _rerun(fake_openai, run, tmp_path)

    assert homes == [tmp_path / "rerun"]
    assert paths.atlas_home() == isolated_home
    assert not (tmp_path / "rerun").exists()


def test_a_rerun_that_asks_for_a_call_the_trace_never_recorded_stops_and_names_it(
    fake_openai: FakeOpenAI, isolated_home: Path, tmp_path: Path
) -> None:
    run = _remembered(fake_openai)
    held = held_counts()
    fake_openai.reply(ToolCall("UpdateMemory", {**REMEMBER, "content": "Covers Iberia."}))
    fake_openai.reply("This answer is never asked for.")

    again = _rerun(fake_openai, run, tmp_path)

    assert again.diverged is not None
    assert (again.diverged.name, again.diverged.arguments) == (
        "UpdateMemory",
        {**REMEMBER, "content": "Covers Iberia."},
    )
    assert [(step.name, step.recorded) for step in again.steps] == [("UpdateMemory", False)]
    assert again.answer != "This answer is never asked for."
    assert held_counts() == held


def test_a_run_recorded_before_runs_kept_their_start_is_refused(
    fake_openai: FakeOpenAI, tmp_path: Path
) -> None:
    run = _remembered(fake_openai)
    with closing(connect()) as database:
        database.execute("UPDATE runs SET start = NULL")
        database.commit()

    try:
        _rerun(fake_openai, run, tmp_path)
    except rerun_run.NotRerunnable as refused:
        assert "start" in str(refused)
    else:
        raise AssertionError("a run with no recorded start was rerun")


def test_a_rerun_matches_calls_through_call_dynamic_tool(
    fake_openai: FakeOpenAI, tmp_path: Path
) -> None:
    arguments = {"namespace": "atlas", "toolName": "UpdateMemory", "arguments": REMEMBER}
    fake_openai.reply(ToolCall("CallDynamicTool", arguments, call_id="bridge-old"))
    fake_openai.reply("Saved.")
    chat(fake_openai, "Remember that I cover the Nordics")
    with closing(connect()) as database:
        [run] = runs.recent(database)
    fake_openai.reply(ToolCall("CallDynamicTool", arguments, call_id="bridge-new"))
    fake_openai.reply("Saved again.")

    again = _rerun(fake_openai, run, tmp_path)

    assert again.diverged is None
    assert again.answer == "Saved again."


def test_a_rerun_preserves_the_recorded_tool_payload_without_another_envelope(
    fake_openai: FakeOpenAI, tmp_path: Path
) -> None:
    run = _remembered(fake_openai)
    before = len(fake_openai.requests)
    fake_openai.reply(ToolCall("UpdateMemory", REMEMBER, call_id="repeated-call"))
    fake_openai.reply("Saved again.")

    _rerun(fake_openai, run, tmp_path)

    original = next(
        part["output"]
        for request in fake_openai.requests[:before]
        for part in request["input"]
        if part.get("type") == "function_call_output"
    )
    repeated = next(
        part["output"]
        for request in fake_openai.requests[before:]
        for part in request["input"]
        if part.get("type") == "function_call_output"
    )
    assert repeated == original


def test_a_rerun_stops_after_a_recorded_question_without_an_extra_model_call(
    fake_openai: FakeOpenAI, tmp_path: Path
) -> None:
    question = widget_arguments("Which year?", ["2026", "2027"])
    fake_openai.reply(ToolCall("SendToUser", question, call_id="question-old"))
    chat(fake_openai, "Analyze the renewal")
    with closing(connect()) as database:
        [run] = runs.recent(database)
    before = len(fake_openai.requests)
    fake_openai.reply(ToolCall("SendToUser", question, call_id="question-new"))
    fake_openai.reply("This answer should never be requested.")

    again = _rerun(fake_openai, run, tmp_path)

    assert again.diverged is None
    assert len(fake_openai.requests) == before + 1


def test_a_rerun_matches_a_tool_with_empty_arguments(
    fake_openai: FakeOpenAI, tmp_path: Path
) -> None:
    fake_openai.reply(ToolCall("connections", {}, call_id="connections-old"))
    fake_openai.reply("No accounts are connected.")
    chat(fake_openai, "Which accounts are connected?")
    with closing(connect()) as database:
        [run] = runs.recent(database)
    fake_openai.reply(ToolCall("connections", {}, call_id="connections-new"))
    fake_openai.reply("Still no accounts.")

    again = _rerun(fake_openai, run, tmp_path)

    assert again.diverged is None
    assert again.answer == "Still no accounts."


def test_a_rerun_matches_a_call_whose_recorded_arguments_were_scrubbed(
    fake_openai: FakeOpenAI, tmp_path: Path
) -> None:
    # The Trace keeps "secret: teams" as "secret: [REDACTED]"; the same call still matches it.
    search = {"query": "the secret: teams"}
    fake_openai.reply(ToolCall("session_search", search, call_id="search-old"))
    fake_openai.reply("Nothing about it.")
    chat(fake_openai, "What did we say about the secret teams?")
    with closing(connect()) as database:
        [run] = runs.recent(database)
    fake_openai.reply(ToolCall("session_search", search, call_id="search-new"))
    fake_openai.reply("Still nothing.")

    again = _rerun(fake_openai, run, tmp_path)

    assert again.diverged is None
    assert again.answer == "Still nothing."


def test_a_rerun_restores_the_original_accounts_memory_directions_and_timezone(
    fake_openai: FakeOpenAI, tmp_path: Path
) -> None:
    import json

    from atlas import paths
    from atlas.store.connections import save_connection

    paths.config_file().write_text("timezone: America/New_York\n")
    paths.user_file().parent.mkdir(parents=True, exist_ok=True)
    paths.user_file().write_text("Covers the original territory.")
    with closing(connect()) as database:
        save_connection(
            database,
            provider="google",
            address="original@acme.test",
            name="Original",
            scopes=(),
            now=1,
        )
    fake_openai.reply("March.")
    session_id = chat(fake_openai, "When does Acme renew?")
    with closing(connect()) as database:
        [run] = runs.recent(database)
        database.execute("UPDATE connections SET address = 'later@acme.test'")
        database.execute(
            "UPDATE sessions SET instructions = 'LATER DIRECTIONS' WHERE id = ?", (session_id,)
        )
        database.execute("UPDATE task_authority SET instruction = 'LATER AUTHORITY'")
        database.commit()
    paths.config_file().write_text("timezone: Asia/Tokyo\n")
    paths.user_file().write_text("Covers the later territory.")
    before = len(fake_openai.requests)
    fake_openai.reply("March again.")

    _rerun(fake_openai, run, tmp_path)

    request = fake_openai.requests[before]
    evidence = next(
        json.loads(item["content"])["atlas_context_evidence"]["task_state"]
        for item in request["input"]
        if item.get("role") == "user" and "atlas_context_evidence" in str(item.get("content"))
    )
    assert evidence["connected_now"] == ["original@acme.test (Google)"]
    assert "America/New_York" in evidence["now"]
    trusted_text = request["input"][-1]["content"]
    trusted, _ = json.JSONDecoder().raw_decode(trusted_text[trusted_text.index("{") :])
    assert trusted["user_directions"][0]["text"] == "When does Acme renew?"
    assert "LATER DIRECTIONS" not in prompt_sent(request)
    assert "Covers the original territory." in prompt_sent(request)
    assert "Covers the later territory." not in prompt_sent(request)


def test_a_rerun_keeps_its_starting_history_after_the_session_is_compacted(
    fake_openai: FakeOpenAI, tmp_path: Path
) -> None:
    run = _remembered(fake_openai)
    with closing(connect()) as database:
        database.execute(
            "UPDATE messages SET active = 0, compacted = 1 WHERE session_id = ?", (run.session_id,)
        )
        database.commit()
    fake_openai.reply("The original request is available again.")

    again = _rerun(fake_openai, run, tmp_path)

    assert again.answer == "The original request is available again."


def test_the_starting_snapshot_scrubs_known_keys_from_config_and_accounts(
    fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json

    from atlas import paths
    from atlas.store.connections import save_connection

    secret = "snapshot-private-key-value"
    monkeypatch.setenv("PROFILE_SNAPSHOT_SECRET_KEY", secret)
    paths.config_file().write_text(f"sales_instructions: {secret}\n")
    with closing(connect()) as database:
        save_connection(
            database,
            provider="google",
            address=f"{secret}@acme.test",
            name="Original",
            scopes=(),
            now=1,
        )
    fake_openai.reply("March.")
    chat(fake_openai, "When does Acme renew?")
    with closing(connect()) as database:
        [run] = runs.recent(database)
        (raw,) = database.execute("SELECT start FROM runs WHERE id = ?", (run.id,)).fetchone()
        start = runs.start_of(database, run.id)

    assert secret not in raw
    assert start is not None
    assert secret not in json.dumps(start.state)


def test_a_rerun_reads_the_original_request_from_its_trace_snapshot(
    fake_openai: FakeOpenAI, tmp_path: Path
) -> None:
    run = _remembered(fake_openai)
    with closing(connect()) as database:
        database.execute(
            "UPDATE messages SET content = 'Rewritten later', api_content = 'Rewritten later'"
            " WHERE session_id = ? AND role = 'user'",
            (run.session_id,),
        )
        database.commit()
    before = len(fake_openai.requests)
    fake_openai.reply("The original request was kept.")

    _rerun(fake_openai, run, tmp_path)

    user_inputs = [
        item["content"]
        for item in fake_openai.requests[before]["input"]
        if item.get("role") == "user" and "atlas_context_evidence" not in str(item.get("content"))
    ]
    assert "Remember that I cover the Nordics" in user_inputs[-1]
    assert "Rewritten later" not in user_inputs[-1]


def test_runs_that_start_with_the_same_tools_keep_them_once(fake_openai: FakeOpenAI) -> None:
    fake_openai.reply("March.")
    fake_openai.reply("April.")
    chat(fake_openai, "When does Acme renew?", "And Globex?")
    with closing(connect()) as database:
        first, second = runs.recent(database)
        starts = [runs.start_of(database, run.id) for run in (first, second)]
        lengths = [length for (length,) in database.execute("SELECT LENGTH(text) FROM trace_texts")]

    first_start, second_start = starts
    assert first_start is not None and second_start is not None
    assert first_start.state["catalog"] == second_start.state["catalog"]
    # The tool catalog, most of a start, is one text that both runs name, not part of two.
    catalog = len(json.dumps(first_start.state["catalog"], ensure_ascii=False))
    assert len([length for length in lengths if length >= catalog]) == 1


def _instructions(fake_openai: FakeOpenAI) -> list[str]:
    return [
        str(request["instructions"])
        for request in fake_openai.requests
        if not is_side_call(request)
    ]


def test_a_rerun_of_an_open_items_check_reads_the_prompt_the_check_read(
    fake_openai: FakeOpenAI, rpc: Rpc, tmp_path: Path
) -> None:
    routine = rpc.call(
        "routine.save",
        {
            "name": "Shipping",
            "instruction": "Compare delivered prices",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *"},
        },
    )["routine"]
    make_open_item_check(routine["id"])
    fake_openai.reply("Nothing changed on delivered prices.")
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    assert completed(rpc, task_id)["status"] == "completed"
    [checked] = _instructions(fake_openai)
    with closing(connect()) as database:
        [run] = [run for run in runs.recent(database) if run.task_id == task_id]
    fake_openai.reply("Nothing changed on delivered prices.")

    _rerun(fake_openai, run, tmp_path)

    # Its task's type kept, it is the check it was, never Atlas's own work on the main
    # instructions.
    assert _instructions(fake_openai)[-1] == checked
