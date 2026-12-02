"""The first model call that works lets held work go on, whichever call of a run it is: a run's
private checkpoint working, while another task was held, lets that task go on with no minute's
wait for its retry (`model_holds.works`)."""

import json
from pathlib import Path

import pytest

from atlas.harness.budget import GRACE_REQUEST
from tests.api.rpc import Json, Rpc
from tests.api.test_model_holds import held, until
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.holds import Hold


@pytest.fixture(autouse=True)
def short(isolated_home: Path) -> None:
    """Quanta of two calls: a run's third call is its private checkpoint."""
    (isolated_home / "config.yaml").write_text("execution:\n  iterations: 2\n")


def _about(name: str, *, checkpoint: bool = False):
    """A call of the run in the chat about `name`, by its history alone: a side call (the chat's
    title) sends no tools, and another chat's context may name this one."""

    def matches(body: Json) -> bool:
        return (
            bool(body.get("tools"))
            and name in json.dumps(conversation(body))
            and (GRACE_REQUEST.split(":")[0] in json.dumps(body)) == checkpoint
        )

    return matches


def test_a_checkpoint_that_works_lets_held_work_go_on(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    hold, after = Hold(), Hold()
    for query in ("acme", "acme ohio"):
        fake_openai.reply(ToolCall("SearchPastChats", {"query": query}), when=_about("Acme"))
    fake_openai.reply(
        hold, "Checkpoint: two searches on Acme.", when=_about("Acme", checkpoint=True)
    )
    # The run's next call waits until the held task has gone on, so only the checkpoint can have
    # let it go.
    fake_openai.reply(after, "Acme is a manufacturer in Ohio.", when=_about("Acme"))
    fake_openai.fail(402, message="Insufficient Balance", when=_about("Globex"))
    acme, globex = (rpc.call("session.create")["session_id"] for _ in range(2))

    rpc.call("prompt.submit", {"session_id": acme, "text": "Research Acme"})
    hold.wait_reached()
    done = rpc.submit(globex, "Research Globex")[-1]["payload"]
    assert (done["status"], done["held"]) == ("error", True)
    held(rpc, globex)
    fake_openai.reply("Globex is a utility in Oregon.", when=_about("Globex"))
    hold.release()

    until(
        lambda: all(
            task["status"] == "completed"
            for task in rpc.call("task.list", {"session_id": globex})["tasks"]
        ),
        json.dumps(rpc.call("task.list")),
    )
    after.release()
