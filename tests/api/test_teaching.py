"""Teach a task: the user records a task on the cloud computer, Stop recording
has Atlas learn it from the video in the chat, and Discard recording deletes it."""

import pytest

from atlas.api.teaching_processor import EMPTY, LEARN, STARTLESS
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, conversation

SESSION = "~/teach-sessions/teach-20261102T120000Z-demo"
LEARNING_OR_LEARNED = ("learning", "cancelled")


def _begin(rpc: Rpc, model: FakeOpenAI, identity: str = "demo") -> str:
    from tests.api.cloud_computers import name_cloud_computer

    name_cloud_computer()
    model.reply("Ready.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Prepare the cloud computer")
    begun = rpc.call("teaching.start", {"id": identity, "session_id": session})
    assert begun["state"] == "recording"
    assert begun["goal"] == ""
    assert begun["deadline"] - begun["started_at"] == 600
    return session


def _users_words(request: dict[str, object]) -> list[str]:
    return [str(i["content"]) for i in conversation(request) if i.get("role") == "user"]


def _learned_messages(rpc: Rpc, session: str) -> int:
    history = rpc.call("session.history", {"session_id": session})["messages"]
    return [m["text"] for m in history if m["role"] == "rep"].count(LEARN)


def _the_engines_recording_check(rpc: Rpc) -> None:
    rpc.call("teaching.get", {"id": "demo"})


def test_teaching_needs_a_chat_with_a_task(rpc: Rpc) -> None:
    with pytest.raises(RpcError) as refused:
        rpc.call("teaching.start", {"id": "demo-1", "session_id": "missing"})
    assert refused.value.code == 4004


@pytest.mark.parametrize("checked", [False, True], ids=["before-the-check", "after-the-check"])
def test_stop_puts_its_message_in_the_chat_once_and_atlas_learns_from_the_folder(
    checked: bool, rpc: Rpc, fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer
) -> None:
    session = _begin(rpc, fake_openai)
    fake_openai.reply("Watching your recording now.")

    stopped = rpc.call("teaching.finish", {"id": "demo"})
    rpc.events_until_complete(session_id=session)

    assert stopped["state"] == "learning"
    learning = fake_openai.requests[-1]
    assert _users_words(learning)[-1].startswith(LEARN)
    assert SESSION in _users_words(learning)[-1]
    assert "learn-from-demonstration" in _users_words(learning)[-1]
    assert _learned_messages(rpc, session) == 1
    if checked:
        _the_engines_recording_check(rpc)
    rpc.call("teaching.finish", {"id": "demo"})
    assert _learned_messages(rpc, session) == 1
    assert len(fake_openai.requests) == 2
    assert rpc.call("teaching.get", {"id": "demo"})["state"] == "cancelled"
    assert fake_cloud_computer.demonstrations == {}


def test_the_recording_stays_for_the_turn_learning_from_it_and_goes_once_it_ends(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer
) -> None:
    from tests.fakes.fake_openai import Hold

    session = _begin(rpc, fake_openai)
    hold = Hold()
    fake_openai.reply("Watching your recording now.", closing=hold)
    rpc.call("teaching.finish", {"id": "demo"})
    hold.wait_reached()

    assert rpc.call("teaching.finish", {"id": "demo"})["state"] == "learning"
    with pytest.raises(RpcError, match="already learning"):
        rpc.call("teaching.cancel", {"id": "demo"})
    assert rpc.call("teaching.get", {"id": "demo"})["state"] == "learning"
    assert fake_cloud_computer.demonstrations != {}

    hold.release()
    rpc.events_until_complete(session_id=session)
    assert rpc.call("teaching.cancel", {"id": "demo"})["state"] == "cancelled"
    assert fake_cloud_computer.demonstrations == {}


def _ends_at_its_limit(computer: FakeCloudComputer, identity: str = "demo") -> None:
    computer.demonstrations[identity].update(
        status="captured", detail="Recording finished at its time limit."
    )


def test_the_model_hears_when_a_recording_ended_before_stop(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer
) -> None:
    session = _begin(rpc, fake_openai)
    fake_openai.reply("Watching your recording now.")
    fake_cloud_computer.demonstrations["demo"].update(
        status="captured",
        partial=True,
        detail="Recording was interrupted; review the missing steps.",
    )

    rpc.call("teaching.get", {"id": "demo"})
    rpc.events_until_complete(session_id=session)

    note = _users_words(fake_openai.requests[-1])[-1]
    assert "cut short before the user pressed Stop" in note
    assert "Recording was interrupted; review the missing steps." in note


@pytest.mark.parametrize("checked", [False, True], ids=["before-the-check", "after-the-check"])
def test_a_recording_that_reaches_its_limit_has_atlas_learn_from_it_by_itself(
    checked: bool, rpc: Rpc, fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer
) -> None:
    session = _begin(rpc, fake_openai)
    fake_openai.reply("Watching your recording now.")
    _ends_at_its_limit(fake_cloud_computer)

    followed = rpc.call("teaching.get", {"id": "demo"})
    rpc.events_until_complete(session_id=session)

    assert followed["state"] in LEARNING_OR_LEARNED
    assert _users_words(fake_openai.requests[-1])[-1].startswith(LEARN)
    assert SESSION in _users_words(fake_openai.requests[-1])[-1]
    assert "Recording finished at its time limit." in _users_words(fake_openai.requests[-1])[-1]
    assert _learned_messages(rpc, session) == 1
    if checked:
        _the_engines_recording_check(rpc)
    rpc.call("teaching.finish", {"id": "demo"})
    assert _learned_messages(rpc, session) == 1
    assert len(fake_openai.requests) == 2


def test_a_learning_turn_that_cannot_start_fails_the_recording_once(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_cloud_computer: FakeCloudComputer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from atlas.harness.agent import Agent

    _begin(rpc, fake_openai)
    _ends_at_its_limit(fake_cloud_computer)

    def refused(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("the spending cap is reached")

    monkeypatch.setattr(Agent, "run", refused)

    followed = rpc.call("teaching.get", {"id": "demo"})

    assert followed["state"] == "failed"
    assert followed["detail"] == STARTLESS
    assert fake_cloud_computer.demonstrations == {}
    assert rpc.call("teaching.get", {"id": "demo"})["state"] == "failed"
    assert len(fake_openai.requests) == 1
    assert rpc.call("teaching.cancel", {"id": "demo"})["state"] == "cancelled"


def test_the_goal_the_user_gave_reaches_the_model_with_the_folder(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer
) -> None:
    from tests.api.cloud_computers import name_cloud_computer

    name_cloud_computer()
    fake_openai.reply("Ready.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Prepare the cloud computer")
    rpc.call("teaching.start", {"id": "demo", "session_id": session, "goal": "Export the report"})
    fake_openai.reply("Watching.")
    rpc.call("teaching.finish", {"id": "demo"})
    rpc.events_until_complete(session_id=session)

    assert '"Export the report"' in _users_words(fake_openai.requests[-1])[-1]


def test_an_empty_recording_fails_without_a_message(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer
) -> None:
    _begin(rpc, fake_openai)
    fake_cloud_computer.demonstration_session = None

    stopped = rpc.call("teaching.finish", {"id": "demo"})

    assert (stopped["state"], stopped["detail"]) == ("failed", EMPTY)
    assert len(fake_openai.requests) == 1
    assert fake_cloud_computer.demonstrations == {}


def test_an_empty_recording_at_its_limit_fails_without_a_message(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer
) -> None:
    _begin(rpc, fake_openai)
    fake_cloud_computer.demonstration_session = None
    _ends_at_its_limit(fake_cloud_computer)

    followed = rpc.call("teaching.get", {"id": "demo"})

    assert (followed["state"], followed["detail"]) == ("failed", EMPTY)
    assert len(fake_openai.requests) == 1
    assert fake_cloud_computer.demonstrations == {}


def _set_current_task(session: str, status: str, wait_reason: str | None) -> None:
    from contextlib import closing

    from atlas.store.db import connect

    with closing(connect()) as database:
        database.execute(
            "UPDATE tasks SET status=?, wait_reason=? WHERE session_id=?",
            (status, wait_reason, session),
        )
        database.commit()


def test_a_chat_paused_on_a_recovery_waits_before_atlas_learns(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer
) -> None:
    session = _begin(rpc, fake_openai)
    _set_current_task(session, "waiting", "recovery")
    _ends_at_its_limit(fake_cloud_computer)

    assert rpc.call("teaching.get", {"id": "demo"})["state"] == "captured"
    assert len(fake_openai.requests) == 1

    fake_openai.reply("Watching.")
    _set_current_task(session, "completed", None)
    assert rpc.call("teaching.get", {"id": "demo"})["state"] in LEARNING_OR_LEARNED
    rpc.events_until_complete(session_id=session)
    assert _users_words(fake_openai.requests[-1])[-1].startswith(LEARN)


def test_a_chat_waiting_on_the_user_takes_the_recording_as_their_next_message(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer
) -> None:
    session = _begin(rpc, fake_openai)
    _set_current_task(session, "waiting", "answer")
    before = [t["id"] for t in rpc.call("task.list")["tasks"]]
    fake_openai.reply("Watching.")
    _ends_at_its_limit(fake_cloud_computer)

    assert rpc.call("teaching.get", {"id": "demo"})["state"] in LEARNING_OR_LEARNED
    rpc.events_until_complete(session_id=session)

    tasks = rpc.call("task.list")["tasks"]
    assert [t["id"] for t in tasks] == before
    assert all(t["status"] != "waiting" for t in tasks)
    assert LEARN in _users_words(fake_openai.requests[-1])[-1]


def test_a_recording_ending_while_atlas_waits_on_its_question_says_so_as_a_message_would(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer
) -> None:
    from tests.api.widgets import widget_arguments
    from tests.fakes.fake_openai import ToolCall

    session = _begin(rpc, fake_openai)
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            widget_arguments("Which account?", ["Staging", "Production"]),
        )
    )
    rpc.submit(session, "Wait before we record")
    fake_openai.reply("Watching.")
    _ends_at_its_limit(fake_cloud_computer)

    rpc.call("teaching.get", {"id": "demo"})
    rpc.events_until_complete(session_id=session)

    told = _users_words(fake_openai.requests[-1])[-1]
    assert "they replied in chat instead of answering on the card" in told
    assert "Which account?" in told
    assert LEARN in told


def test_an_error_while_following_the_recording_never_reaches_the_model(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer
) -> None:
    session = _begin(rpc, fake_openai)
    fake_cloud_computer.refuse_next("/screen/teaching/status", 503, "The display is restarting.")
    assert rpc.call("teaching.get", {"id": "demo"})["state"] == "recording"
    fake_openai.reply("Watching.")

    rpc.call("teaching.finish", {"id": "demo"})
    rpc.events_until_complete(session_id=session)

    assert "restarting" not in _users_words(fake_openai.requests[-1])[-1]


@pytest.mark.parametrize("checked", [False, True], ids=["before-the-check", "after-the-check"])
@pytest.mark.parametrize("ending", ["stop", "limit"])
def test_with_the_chat_still_working_atlas_learns_once_it_is_free(
    ending: str,
    checked: bool,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    from tests.fakes.fake_openai import Hold

    session = _begin(rpc, fake_openai)
    hold = Hold()
    fake_openai.reply("Still thinking.", closing=hold)
    rpc.call("prompt.submit", {"session_id": session, "text": "One more thing"})
    hold.wait_reached()

    if ending == "stop":
        waiting = rpc.call("teaching.finish", {"id": "demo"})
    else:
        _ends_at_its_limit(fake_cloud_computer)
        waiting = rpc.call("teaching.get", {"id": "demo"})
    assert waiting["state"] == "captured"

    fake_openai.reply("Watching.")
    hold.release()
    rpc.events_until_complete(session_id=session)
    rpc.events_until_complete(session_id=session)
    if checked:
        _the_engines_recording_check(rpc)
    [listed] = rpc.call("teaching.list", {"session_id": session})["demonstrations"]
    assert listed["state"] in LEARNING_OR_LEARNED
    assert _users_words(fake_openai.requests[-1])[-1].startswith(LEARN)
    assert _learned_messages(rpc, session) == 1


def test_discard_deletes_the_recording(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer
) -> None:
    _begin(rpc, fake_openai)

    discarded = rpc.call("teaching.cancel", {"id": "demo"})

    assert discarded["state"] == "cancelled"
    assert fake_cloud_computer.demonstrations == {}
    assert rpc.call("teaching.finish", {"id": "demo"})["state"] == "cancelled"
    assert len(fake_openai.requests) == 1


def test_discarding_a_recording_leaves_the_user_in_control_and_tells_atlas_nothing(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer
) -> None:
    session = _begin(rpc, fake_openai)
    assert rpc.call("screen.endings", {"session_id": session})["computer"]["held_by"] == "user"
    said = rpc.call("session.history", {"session_id": session})["messages"]

    rpc.call("teaching.cancel", {"id": "demo"})

    assert fake_cloud_computer.demonstrations == {}
    [deleted] = [r for r in fake_cloud_computer.requests if r.path == "/screen/teaching/delete"]
    assert "give_back" not in deleted.body
    assert _demonstrated_task(fake_cloud_computer) == "rep"  # allow-word: rep - the service's word
    assert rpc.call("screen.endings", {"session_id": session})["computer"]["held_by"] == "user"
    assert len(fake_openai.requests) == 1
    assert rpc.call("session.history", {"session_id": session})["messages"] == said


def test_a_recording_the_cloud_computer_dropped_is_discarded_without_learning(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer
) -> None:
    _begin(rpc, fake_openai)
    fake_cloud_computer.demonstrations["demo"].update(status="cancelled", partial=True)

    assert rpc.call("teaching.get", {"id": "demo"})["state"] == "cancelled"
    assert all(r.path != "/screen/teaching/finish" for r in fake_cloud_computer.requests)
    assert len(fake_openai.requests) == 1


def _demonstrated_task(computer: FakeCloudComputer) -> str:
    [started] = [r for r in computer.requests if r.path == "/screen/teaching/start"]
    return computer.controls.holder_of(started.body["task_id"])


def test_deleting_the_chat_discards_its_recording(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer
) -> None:
    session = _begin(rpc, fake_openai)

    rpc.call("session.delete", {"session_id": session})

    assert rpc.call("teaching.get", {"id": "demo"})["state"] == "cancelled"
    assert fake_cloud_computer.demonstrations == {}


def test_a_restart_discards_the_recording_it_cut_off(
    fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer
) -> None:
    from atlas.api.app import create_app
    from atlas.integrations.providers import Providers
    from tests.api.rep_client import rep_client

    def engine():
        return create_app(
            openai=fake_openai.client(),
            cloud_computer=fake_cloud_computer.client(),
            providers=Providers(),
            learn_your_voice=False,
        )

    with rep_client(engine()) as client, client.websocket_connect("/ws") as socket:
        session = _begin(Rpc(socket), fake_openai)
    with rep_client(engine()) as client, client.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        assert rpc.call("teaching.get", {"id": "demo"})["state"] == "cancelled"
        assert fake_cloud_computer.demonstrations == {}
        assert sum(r.path == "/screen/teaching/start" for r in fake_cloud_computer.requests) == 1
        assert [
            r["state"] for r in rpc.call("teaching.list", {"session_id": session})["demonstrations"]
        ] == ["cancelled"]
        assert len(fake_openai.requests) == 1
        assert _demonstrated_task(fake_cloud_computer) == "atlas"


def test_the_chats_demonstrations_are_listed(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer
) -> None:
    session = _begin(rpc, fake_openai)

    [listed] = rpc.call("teaching.list", {"session_id": session})["demonstrations"]

    assert (listed["id"], listed["state"]) == ("demo", "recording")
