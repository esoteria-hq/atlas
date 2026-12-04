"""Chat compression redacts credentials and preserves source references."""

import pytest

from tests.api.rpc import Rpc
from tests.api.test_ws_compression import (
    LONG_BRIEF,
    PAST_THE_THRESHOLD,
    session_history,
    summary_calls,
)
from tests.fakes.fake_openai import (
    FakeOpenAI,
    ToolCall,
    conversation,
)
from tests.fakes.side_calls import is_compression_call

pytestmark = pytest.mark.usefixtures("streaming_chat")


def test_summary_sources_and_output_redact_credentials_but_keep_source_identifiers(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        "Contract contract-731 dated 2026-09-30. password=private-value\n" + LONG_BRIEF,
        usage=PAST_THE_THRESHOLD,
    )
    fake_openai.reply("Receipt contract-731; password=private-value", when=is_compression_call)
    fake_openai.reply("The contract is dated September 30.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Research the contract")
    rpc.submit(session, "What date was it signed?")

    summarizer = str(conversation(summary_calls(fake_openai)[0]))
    next_request = str(conversation(fake_openai.requests[-1]))
    assert "private-value" not in summarizer
    assert "private-value" not in next_request
    assert "contract-731" in next_request
    assert "2026-09-30" in next_request
    assert "message_id" in next_request


def test_checkpoint_redacts_bearer_headers_and_recovers_omitted_middle_identifiers(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    secret = "Authorization: Bearer abcdefghijklmnopqrstuvwxyz"
    fake_openai.reply(
        "Opening\n"
        + "ordinary history. " * 6000
        + "\nartifact-middle-731 saved/contracts/final.txt 2026-09-30\n"
        + "ordinary history. " * 6000
        + "\n"
        + secret,
        usage=PAST_THE_THRESHOLD,
    )
    fake_openai.reply("Earlier research. " + secret, when=is_compression_call)
    fake_openai.reply(ToolCall("SearchPastChats", {"query": "artifact-middle-731"}))
    fake_openai.reply("Recovered the original artifact reference.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Research the contract, without sending anything.")
    rpc.submit(session, "Recover its exact artifact reference")
    compressed = str(conversation(fake_openai.requests[-2]))
    assert "abcdefghijklmnopqrstuvwxyz" not in compressed
    assert "artifact-middle-731" in compressed
    assert "artifact-middle-731" in str(conversation(fake_openai.requests[-1]))
    assert any(message["compacted"] for message in session_history(rpc, session))
