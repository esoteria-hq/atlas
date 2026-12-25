"""Chat questions are SendToUser widgets that keep a truthful wait; words beside them stay
private."""

from tests.api.rpc import Rpc
from tests.api.widgets import ask
from tests.fakes.fake_openai import FakeOpenAI, ToolCall


def test_words_written_beside_a_widget_stay_private_and_only_sent_words_show(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        "Private: no segment in the brief.",
        ToolCall("SendToUser", {"content": "I found the product story, but no target segment."}),
        ask("Who first?", ["Founders", "Sales leaders"]),
    )
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Run outreach for me")

    ended = events[-1]["payload"]
    assert ended["text"] == "I found the product story, but no target segment."
    assert ended["before_steps"] is False
    assert "Private" not in str(events)
