"""A file the user gave with the answer to a card's question opens with its words from the card's
task, as `message_file.read` reads it there; another chat can't read it."""

import pytest
from fastapi.testclient import TestClient

from tests.api.rpc import Rpc, RpcError
from tests.api.test_ws_email_task_inputs import PRICING, answered_with_a_file
from tests.api.test_ws_email_task_inputs import client as client
from tests.api.test_ws_linear import linear as linear
from tests.fakes.fake_openai import FakeOpenAI


def test_a_file_given_with_an_answer_reads_as_its_words_from_its_task(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient
) -> None:
    task_id, pricing = answered_with_a_file(rpc, browser, fake_openai)
    task = rpc.call("execution.get", {"task_id": task_id})["card"]["task"]

    read = rpc.call("message_file.text", {"session_id": task["session_id"], "file_id": pricing})

    assert read == {"content": PRICING.decode(), "truncated": False}
    elsewhere = rpc.call("session.create")["session_id"]
    with pytest.raises(RpcError, match="wasn't sent in this chat"):
        rpc.call("message_file.text", {"session_id": elsewhere, "file_id": pricing})
