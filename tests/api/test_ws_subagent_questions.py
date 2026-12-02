"""A Subagent never asks the rep: its questions come back to Atlas, which answers and continues
it, while a sign-in still reaches the rep."""

from collections.abc import Callable

from tests.api.rpc import Json, Rpc
from tests.api.woken_runs import tell
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation, prompt_sent
from tests.fakes.side_calls import is_side_call


def _child(body: Json) -> bool:
    return "Your assignment:" in prompt_sent(body)


def _parent(body: Json) -> bool:
    return not _child(body) and not is_side_call(body)


def _children(rpc: Rpc) -> list[Json]:
    return [task for task in rpc.call("task.list")["tasks"] if task["parent_id"]]


def test_a_subagent_is_never_offered_the_question_tool(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.reply(
        ToolCall(
            "Task",
            {"subagent_type": "executor", "description": "Subagent", "prompt": "Compare renewals"},
        ),
        when=_parent,
    )
    fake_openai.reply("A subagent is comparing renewals.", when=_parent)
    answered = Hold()
    fake_openai.reply(answered, "Annual.", when=_child)
    fake_openai.reply("Annual renewal.", when=_parent)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Compare the renewal dates")
    answered.release()
    rpc.events_until_complete(session_id=session)

    child_request = next(r for r in fake_openai.requests if _child(r))
    offered = {tool["name"] for tool in child_request["tools"]}
    assert "AskUserQuestion" not in offered


def test_atlas_answers_a_subagents_question_and_it_continues_its_work(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        ToolCall(
            "Task",
            {"subagent_type": "executor", "description": "Subagent", "prompt": "Compare renewals"},
        ),
        when=_parent,
    )
    fake_openai.reply("A subagent is comparing renewals.", when=_parent)
    # The subagent's answer waits until Atlas's own replies to it are scripted: once it ends,
    # Atlas is woken at once and takes them.
    asked = Hold()
    fake_openai.reply(
        asked, "Draft table started. Open question: current or previous contract?", when=_child
    )
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Compare the renewal dates; we use the current contract")
    asked.wait_reached()
    child = _children(rpc)[0]

    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "executor",
                "description": "Renewals",
                "prompt": "Use the current contract.",
                "resume": child["id"],
            },
        ),
        when=_parent,
    )
    fake_openai.reply(tell("I told the subagent to use the current contract."), when=_parent)
    answered = Hold()
    fake_openai.reply(answered, "Current contract renews annually.", when=_child)
    fake_openai.reply(tell("The current contract renews annually."), when=_parent)
    asked.release()
    first = rpc.events_until_complete(session_id=session)
    answered.release()
    second = rpc.events_until_complete(session_id=session)

    assert first[-1]["payload"]["text"] == "I told the subagent to use the current contract."
    assert second[-1]["payload"]["text"] == "The current contract renews annually."
    continued = [r for r in fake_openai.requests if _child(r)][-1]
    assert "Draft table started." in str(conversation(continued))
    assert "Use the current contract." in str(conversation(continued))
    notices = rpc.call("notification.claim", {"device_id": "test"})["notifications"]
    assert not any(n["kind"] == "question" for n in notices)


def test_a_continued_subagent_keeps_its_job_and_reports_without_waiting_for_others(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    def about(name: str) -> Callable[[Json], bool]:
        return lambda body: _child(body) and name in prompt_sent(body)

    # Each Subagent's answer waits until Atlas's turn that started it has ended: one that ends
    # before Atlas's next call is told in that call (`conversation_notes`), and wakes no report.
    acme_asks, globex = Hold(), Hold()
    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "executor",
                "description": "Subagent",
                "prompt": "Compare Acme renewals",
            },
        ),
        when=_parent,
    )
    fake_openai.reply("A subagent is comparing Acme renewals.", when=_parent)
    fake_openai.reply(acme_asks, "Open question: current or previous contract?", when=about("Acme"))
    fake_openai.reply(
        ToolCall(
            "Task",
            {"subagent_type": "executor", "description": "Subagent", "prompt": "Research Globex"},
        ),
        when=_parent,
    )
    fake_openai.reply(tell("Which Acme contract? Globex research has started."), when=_parent)
    fake_openai.reply(globex, "Globex sells gadgets.", when=about("Globex"))
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Compare Acme's renewal dates, then research Globex")
    acme_asks.release()
    rpc.events_until_complete(session_id=session)
    globex.wait_reached()
    acme = next(t for t in _children(rpc) if t["instruction"] == "Compare Acme renewals")

    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "executor",
                "description": "Acme renewals",
                "prompt": "Use the current contract.",
                "resume": acme["id"],
            },
        ),
        when=_parent,
    )
    fake_openai.reply("Acme's subagent continues with the current contract.", when=_parent)
    acme_answers = Hold()
    fake_openai.reply(acme_answers, "Acme's current contract renews annually.", when=about("Acme"))
    fake_openai.reply(tell("Acme's current contract renews annually."), when=_parent)
    rpc.submit(session, "Use the current contract")
    acme_answers.release()

    delivered = rpc.events_until_complete(session_id=session)

    assert delivered[-1]["payload"]["text"] == "Acme's current contract renews annually."
    [continued] = [
        t for t in _children(rpc) if t["session_id"] == acme["session_id"] and t["id"] != acme["id"]
    ]
    assert continued["instruction"] == "Use the current contract."
    fake_openai.reply(tell("Globex sells gadgets."), when=_parent)
    globex.release()
    rpc.events_until_complete(session_id=session)
