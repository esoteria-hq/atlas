"""A page added to the Rolodex while a chat runs is told to that chat in its next turn's Task
note, with the chat's real prompt on the scripted model."""

import json

from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI
from tests.harness.test_rolodex_index_prompt import NEWEST, keep, line, person


def test_a_chat_hears_of_a_page_added_between_its_turns(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    keep(
        [person("priya-shah", "Priya Shah", NEWEST)],
        "# Rolodex\n\n## People\n\n" + line("people/priya-shah", "Priya Shah, VP Sales"),
    )
    session_id = rpc.call("session.create")["session_id"]
    fake_openai.reply("Hello.")
    rpc.submit(session_id, "Hi")
    keep(
        [person("raj-mehta", "Raj Mehta", NEWEST)],
        "# Rolodex\n\n## People\n\n"
        + line("people/priya-shah", "Priya Shah, VP Sales")
        + "\n"
        + line("people/raj-mehta", "Raj Mehta, signs at Acme"),
    )
    fake_openai.reply("He signs at Acme.")
    rpc.submit(session_id, "Who is Raj?")

    first, second = (json.dumps(request) for request in fake_openai.requests[-2:])
    assert "raj-mehta" not in first
    assert "[[people/raj-mehta]] Raj Mehta, signs at Acme" in second
