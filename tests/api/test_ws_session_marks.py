"""The rail's marks: a session Atlas is working in, and one waiting on the user."""

from tests.api.rpc import Rpc
from tests.api.widgets import ask
from tests.fakes.fake_openai import FakeOpenAI, Hold


def test_marks_say_which_sessions_atlas_works_in_and_which_wait_on_the_rep(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Hello.")
    done = rpc.call("session.create")["session_id"]
    rpc.submit(done, "Hi")
    fake_openai.reply(ask("Which contract version?", ["Current", "Previous"]))
    asking = rpc.call("session.create")["session_id"]
    rpc.submit(asking, "Draft the renewal")
    held = Hold()
    fake_openai.reply(held)
    working = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": working, "text": "Research Acme"})
    held.wait_reached()

    assert rpc.call("session.marks")["marks"] == {asking: "needs_you", working: "working"}
    held.release()
    rpc.events_until_complete()
