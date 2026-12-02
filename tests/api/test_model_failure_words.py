"""A model call that fails tells the user in plain words what happened, never naming the company
behind Atlas's model; the call's Trace keeps that company's own words."""

from contextlib import closing

import pytest

from atlas.store import runs, traces
from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.side_calls import is_title_call

VENDOR = ("OpenAI", "openai", "OPENAI")


def _error(rpc: Rpc) -> str:
    events = rpc.submit(rpc.call("session.create")["session_id"], "When does Acme renew?")
    payload = events[-1]["payload"]
    assert payload["status"] == "error"
    error = payload["error"]
    assert error and not any(name in error for name in VENDOR), error
    return error


def test_a_reply_cut_off_at_its_output_limit_twice_says_so_without_naming_the_model_company(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Acme renews in", incomplete="max_output_tokens")
    fake_openai.reply("Acme renews in", incomplete="max_output_tokens")

    assert _error(rpc) == "Atlas's reply was cut off before it finished."
    assert len(fake_openai.requests) == 2


def test_a_reply_cut_off_at_its_output_limit_is_asked_again_at_once_in_parts(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        ToolCall("WriteDocument", {"title": "Accounts", "rows": "..."}),
        incomplete="max_output_tokens",
    )
    fake_openai.reply("Acme renews in March.")
    fake_openai.reply("Then Globex.")
    session = rpc.call("session.create")["session_id"]

    done = rpc.submit(session, "Put every account in a workbook")[-1]["payload"]
    rpc.submit(session, "And next?")

    assert (done["status"], done["text"]) == ("complete", "Acme renews in March.")
    cut, again, later = fake_openai.requests
    assert conversation(again) == conversation(cut)
    told = again["input"][-1]
    assert told["role"] == "developer"
    assert "output limit" in told["content"] and "in parts" in told["content"]
    assert not any("output limit" in str(item.get("content")) for item in later["input"])


@pytest.mark.parametrize(
    ("status", "said"),
    [
        (400, "Atlas's model couldn't take this request."),
        (401, "Atlas's server couldn't sign in to its model."),
        (403, "Atlas's server couldn't sign in to its model."),
    ],
)
def test_a_refused_model_call_says_what_happened_and_the_trace_keeps_the_details(
    fake_openai: FakeOpenAI, rpc: Rpc, status: int, said: str
) -> None:
    fake_openai.reply('{"title": "Acme renewal"}', when=is_title_call)
    fake_openai.fail(status, "invalid_request_error", "The request was malformed.")

    error = _error(rpc)

    assert error.startswith(said)
    assert "The request was malformed." not in error
    with closing(connect()) as database:
        [run] = runs.recent(database)
        [failed] = [call for call in traces.calls(database, run.id) if call.status == "failed"]
    assert failed.error_message is not None
    assert "The request was malformed." in failed.error_message
