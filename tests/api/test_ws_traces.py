"""A run's Trace over /ws: each model call recorded exactly as OpenAI received it, and answered."""

import base64
import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from atlas.harness import prompt
from atlas.store import runs, traces
from atlas.store.db import connect
from tests.api.memory_calls import write_entries
from tests.api.message_uploads import upload
from tests.api.rpc import Rpc
from tests.api.test_ws_message_files import first_user_content, send
from tests.fakes.fake_openai import FakeOpenAI, Hold, Reasoning, ToolCall, Usage, prompt_sent
from tests.fakes.side_calls import is_status_line_call, is_title_call, status_line_reply
from tests.test_pictures import saved

ASKED = (
    "model",
    "instructions",
    "input",
    "tools",
    "tool_choice",
    "reasoning",
    "max_output_tokens",
    "prompt_cache_key",
    "store",
    "include",
)


def _asked(body: dict[str, Any]) -> dict[str, Any]:
    return {key: body[key] for key in ASKED if key in body}


def _run_calls(database: sqlite3.Connection, run_id: str) -> list[traces.Call]:
    return [call for call in traces.calls(database, run_id) if call.kind == "run"]


def _only_run() -> tuple[runs.Run, list[traces.Call]]:
    with closing(connect()) as database:
        [run] = runs.recent(database)
        return run, traces.calls(database, run.id)


def test_each_run_call_is_recorded_exactly_as_openai_received_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    remember = {"action": "write", "section": "Notes", "fact": "Covers the Nordics."}
    fake_openai.reply(Reasoning("enc-1"), ToolCall("UpdateMemory", remember, call_id="call-1"))
    fake_openai.reply("Saved.", usage=Usage(input_tokens=2_000, output_tokens=10))
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Remember that I cover the Nordics")

    run, calls = _only_run()
    first, second = [call for call in calls if call.kind == "run"]
    with closing(connect()) as database:
        assert _asked(traces.sent(database, first.id)) == _asked(fake_openai.requests[0])
        assert _asked(traces.sent(database, second.id)) == _asked(fake_openai.requests[1])
    assert (first.status, second.status) == ("answered", "answered")
    assert first.output.tool_calls == [("call-1", "UpdateMemory", remember)]
    assert second.output.text == "Saved."
    assert second.usage.cost_usd == 0.000205
    assert first.ended_at is not None and second.ended_at is not None
    assert first.started_at <= first.ended_at <= second.started_at <= second.ended_at
    assert run.session_id == session_id


def test_a_title_side_call_is_traced_under_the_run_it_served(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply('{"title": "Acme renewal"}', when=is_title_call)
    fake_openai.reply("March.")
    session_id = rpc.call("session.create")["session_id"]

    events = rpc.submit(session_id, "When does Acme renew?")
    titles = [event for event in events if event["type"] == "session.title"] or [rpc.event()]

    assert titles[0]["payload"] == {"title": "Acme renewal"}
    _, calls = _only_run()
    [title] = [call for call in calls if call.kind == "title"]
    assert (title.status, title.output.text) == ("answered", '{"title": "Acme renewal"}')
    with closing(connect()) as database:
        assert traces.sent(database, title.id)["reasoning"] == {"effort": "none"}


def test_a_failed_call_keeps_openais_status_code_and_message(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply('{"title": "Acme renewal"}', when=is_title_call)
    fake_openai.fail(400, "invalid_request_error", "The request was malformed.")
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "When does Acme renew?")

    _, calls = _only_run()
    [failed] = [call for call in calls if call.status == "failed"]
    assert (failed.error_status, failed.error_code) == (400, "invalid_request_error")
    assert failed.error_message is not None
    assert "The request was malformed." in failed.error_message


def test_a_secret_the_user_types_is_scrubbed_from_the_trace(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Noted.")
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Use api_key=sk-live-0123456789abcdefXYZ for the report")

    _, calls = _only_run()
    with closing(connect()) as database:
        kept = json.dumps(traces.sent(database, calls[0].id))
    assert "sk-live-0123456789abcdefXYZ" not in kept
    assert "api_key=[REDACTED]" in kept


def test_a_secret_from_the_key_file_is_scrubbed_wherever_it_appears(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HUBSPOT_PRIVATE_APP_TOKEN", "pat-na1-7f3e9c2a")
    fake_openai.reply("Noted.")
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "The token pat-na1-7f3e9c2a is in the notes")

    _, calls = _only_run()
    with closing(connect()) as database:
        kept = json.dumps(traces.sent(database, calls[0].id))
    assert "pat-na1-7f3e9c2a" not in kept and "[REDACTED]" in kept


def test_a_picture_is_kept_as_its_fingerprint_never_its_data(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    photo = upload(rpc, session, "card.png", saved("PNG", (40, 30)), "image/png", 1024 * 1024)
    fake_openai.reply("A business card.")

    send(rpc, session, "Who is this?", [photo])

    [image_url] = [
        part["image_url"]
        for part in first_user_content(fake_openai.requests[0])
        if part["type"] == "input_image"
    ]
    data = base64.b64decode(image_url.split(",", 1)[1])
    _, calls = _only_run()
    with closing(connect()) as database:
        kept = traces.sent(database, calls[0].id)
        everything = json.dumps(database.execute("SELECT * FROM trace_texts").fetchall())
    [picture] = [part for part in first_user_content(kept) if part["type"] == "input_image"]
    assert picture["picture"] == {
        "media_type": "image/png",
        "bytes": len(data),
        "fingerprint": hashlib.sha256(data).hexdigest(),
    }
    assert image_url.split(",", 1)[1] not in everything


def test_a_prompt_rebuilt_later_leaves_the_earlier_calls_instructions_readable(
    fake_openai: FakeOpenAI, rpc: Rpc, isolated_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_openai.reply("March.")
    fake_openai.reply("April.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "When does Acme renew?")
    write_entries(isolated_home, "USER.md", "Covers the Nordics.")
    monkeypatch.setattr(prompt, "fingerprint", lambda: "a-later-version")

    rpc.submit(session_id, "And Globex?")

    with closing(connect()) as database:
        second, first = runs.recent(database)
        [before] = _run_calls(database, first.id)
        [after] = _run_calls(database, second.id)
        earlier = prompt_sent(traces.sent(database, before.id))
        later = prompt_sent(traces.sent(database, after.id))
    assert earlier == prompt_sent(fake_openai.requests[0])
    assert later == prompt_sent(fake_openai.requests[1]) != earlier
    assert "Covers the Nordics." in later and "Covers the Nordics." not in earlier


def test_a_call_a_stop_cuts_short_is_kept_cut_with_what_it_wrote(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    hold = Hold()
    fake_openai.reply("Acme renews ", hold, "in March.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "When does Acme renew?"})
    hold.wait_reached()

    rpc.call("session.interrupt", {"session_id": session_id})
    rpc.events_until_complete()

    with closing(connect()) as database:
        [run] = runs.recent(database)
        [cut] = [call for call in traces.calls(database, run.id) if call.status == "cut"]
    assert cut.output.text == "Acme renews "
    assert cut.first_token_at is not None and cut.ended_at is not None
    assert cut.first_token_at <= cut.ended_at


def test_each_tool_call_is_traced_with_what_went_in_and_what_the_model_got_back(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    remember = {"action": "write", "section": "Notes", "fact": "Covers the Nordics."}
    fake_openai.reply(
        ToolCall("UpdateMemory", remember, call_id="call-1"),
        ToolCall("crm_lookup", {"company": "Acme"}, call_id="call-2"),
    )
    fake_openai.reply("Saved.")
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Remember that I cover the Nordics")

    with closing(connect()) as database:
        [run] = runs.recent(database)
        saved, unknown = traces.tool_calls(database, run.id)
    results = {
        item["call_id"]: json.dumps(
            {k: v for k, v in json.loads(item["output"]).items() if k != "atlas_news"},
            ensure_ascii=False,
        )
        for item in fake_openai.requests[1]["input"]
        if item["type"] == "function_call_output"
    }
    assert (saved.call_id, saved.name, saved.arguments) == ("call-1", "UpdateMemory", remember)
    assert saved.output == results["call-1"]
    assert (saved.ok, saved.failed_in_its_result) == (True, False)
    assert saved.started_at <= saved.ended_at
    assert (unknown.name, unknown.ok, unknown.output) == ("crm_lookup", False, results["call-2"])


def _texts() -> set[str]:
    with closing(connect()) as database:
        return {text for (text,) in database.execute("SELECT text FROM trace_texts")}


def test_deleting_a_chat_deletes_its_trace_and_the_texts_only_it_sent(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("March.")
    fake_openai.reply("April.")
    kept = rpc.call("session.create")["session_id"]
    rpc.submit(kept, "When does Acme renew?")
    deleted = rpc.call("session.create")["session_id"]
    rpc.submit(deleted, "And Globex, the one with the pilot?")
    with closing(connect()) as database:
        gone, stays = runs.recent(database)
    assert any("the one with the pilot" in text for text in _texts())

    rpc.call("session.delete", {"session_id": deleted})

    with closing(connect()) as database:
        assert runs.find(database, gone.id) is None
        assert traces.calls(database, gone.id) == []
        [still] = _run_calls(database, stays.id)
        assert "When does Acme renew?" in json.dumps(traces.sent(database, still.id))
    assert not any("the one with the pilot" in text for text in _texts())


def test_forgetting_everything_leaves_no_trace(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.reply("March.")
    rpc.submit(rpc.call("session.create")["session_id"], "When does Acme renew?")

    rpc.call("rep.forget")

    with closing(connect()) as database:
        assert runs.recent(database) == []
        assert database.execute("SELECT count(*) FROM trace_calls").fetchone() == (0,)
    assert _texts() == set()


def test_deleting_an_earlier_chat_keeps_the_texts_a_later_chats_trace_shares_with_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("March.")
    fake_openai.reply("April.")
    earlier = rpc.call("session.create")["session_id"]
    rpc.submit(earlier, "When does Acme renew?")
    later = rpc.call("session.create")["session_id"]
    rpc.submit(later, "When does Globex renew?")

    rpc.call("session.delete", {"session_id": earlier})

    with closing(connect()) as database:
        [run] = runs.recent(database)
        [call] = _run_calls(database, run.id)
        assert _asked(traces.sent(database, call.id)) == _asked(fake_openai.requests[1])


def test_each_calls_usage_is_recorded_on_the_traced_call_that_made_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    remember = {"action": "write", "section": "Notes", "fact": "Covers the Nordics."}
    fake_openai.reply('{"title": "Nordics"}', when=is_title_call)
    fake_openai.reply(status_line_reply("is saving your Nordics note"), when=is_status_line_call)
    fake_openai.reply(ToolCall("UpdateMemory", remember, call_id="call-1"))
    fake_openai.reply("Saved.", usage=Usage(input_tokens=2_000, output_tokens=10))
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Remember that I cover the Nordics")

    with closing(connect()) as database:
        [run] = runs.recent(database)
        calls = {call.id: call for call in traces.calls(database, run.id)}
        recorded = database.execute(
            "SELECT call_id, task, message_id, cost_usd FROM usage WHERE session_id = ?",
            (session_id,),
        ).fetchall()
    assert sorted(task for _, task, _, _ in recorded) == ["run", "run", "status_line", "title"]
    for call_id, task, message_id, cost in recorded:
        call = calls[call_id]
        assert (call.kind, call.message_id, call.status) == (task, message_id, "answered")
        assert call.usage.cost_usd == cost
    assert len(calls) == len(recorded)


def test_every_call_a_chat_makes_carries_its_run(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    remember = {"action": "write", "section": "Notes", "fact": "Covers the Nordics."}
    fake_openai.reply('{"title": "Nordics"}', when=is_title_call)
    fake_openai.reply(status_line_reply("is saving your Nordics note"), when=is_status_line_call)
    fake_openai.reply(ToolCall("UpdateMemory", remember, call_id="call-1"))
    fake_openai.reply("Saved.")
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Remember that I cover the Nordics")

    with closing(connect()) as database:
        [run] = runs.recent(database)
        loose = database.execute(
            "SELECT count(*) FROM trace_calls WHERE run_id IS NULL AND job_run_id IS NULL"
        ).fetchone()
        tools = traces.tool_calls(database, run.id)
        calls = traces.calls(database, run.id)
    assert loose == (0,)
    assert len(calls) == 4 and [tool.call_id for tool in tools] == ["call-1"]
