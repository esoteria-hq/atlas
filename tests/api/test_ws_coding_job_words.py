"""Every message the user sees that talks about a coding job carries the job's card, whichever
path delivers it: words a turn ends on without a SendToUser are sent for it only when they could
go as a send, so words about a job make the run send them with the job listed (ticket 33, cloud
run 2026-11-12-19-59-41-9036: "what did it change?" was answered as plain words with no card)."""

import json

import pytest

from atlas import paths
from atlas.harness.undelivered_reply import UNSENT_ABOUT_A_JOB
from tests.api.cloud_computers import name_cloud_computer
from tests.api.picked_repository import fake_providers as fake_providers
from tests.api.picked_repository import github as github
from tests.api.picked_repository import picked as picked
from tests.api.rpc import Json, Rpc
from tests.api.test_ws_coding_jobs import LAUNCH, RELAY, coding_agent, output
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.side_calls import is_side_call


@pytest.fixture(autouse=True)
def named(picked: str) -> None:
    name_cloud_computer()
    with paths.config_file().open("a") as written:
        written.write(f"model_relay: {RELAY}\n")


def _chat(body: Json) -> bool:
    return not is_side_call(body)


def _sent(events: list[Json]) -> list[tuple[str, list[str]]]:
    return [
        (event["payload"]["content"], event["payload"]["coding_jobs"])
        for event in events
        if event["type"] == "message.sent"
    ]


def _launched(fake_openai: FakeOpenAI, rpc: Rpc) -> tuple[str, str]:
    """A chat that launched a coding job and told the user so with its card."""
    fake_openai.reply(coding_agent(LAUNCH), when=_chat)
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            lambda body: {
                "content": "Started it.",
                "coding_jobs": [output_of(body, "launch")["job_id"]],
                "end_turn": True,
            },
        ),
        when=_chat,
    )
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Fix the login loop in our site's repo")
    return session, output(fake_openai, "launch")["job_id"]


def output_of(body: Json, call_id: str) -> Json:
    """What the call `call_id` returned, as the model request `body` carries it."""
    [item] = [
        item
        for item in conversation(body)
        if item.get("type") == "function_call_output" and item.get("call_id") == call_id
    ]
    return json.loads(item["output"])


def test_an_answer_about_the_job_written_as_words_goes_with_its_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session, job_id = _launched(fake_openai, rpc)
    answer = "It's all additions so far: the coding job added login.py and a test."
    fake_openai.reply(answer, when=_chat)
    fake_openai.reply(
        ToolCall("SendToUser", {"content": answer, "coding_jobs": [job_id], "end_turn": True}),
        when=_chat,
    )

    events = rpc.submit(session, "what did it change?")

    assert _sent(events) == [(answer, [job_id])]


def test_how_its_going_answered_as_words_about_the_job_goes_with_its_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session, job_id = _launched(fake_openai, rpc)
    still = "Still working: the job is on the login test now."
    fake_openai.reply(coding_agent({"action": "get", "job_id": job_id}, "get"), when=_chat)
    fake_openai.reply(still, when=_chat)
    fake_openai.reply(
        ToolCall("SendToUser", {"content": still, "coding_jobs": [job_id], "end_turn": True}),
        when=_chat,
    )

    events = rpc.submit(session, "how's it going?")

    assert _sent(events) == [(still, [job_id])]


def _shown(rpc: Rpc, session: str) -> list[tuple[str, list[str]]]:
    """The chat's messages as a reopened chat shows them, each with the jobs whose cards it
    carries."""
    history = rpc.call("session.history", {"session_id": session})["messages"]
    return [
        (part["content"], part["coding_jobs"])
        for message in history
        for part in message["parts"]
        if part["kind"] == "message"
    ]


def test_closing_words_after_a_reply_to_the_job_go_with_its_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    # Live run 2026-11-12-21-41-51-87752, case 4, rows 215-223: the words never said "job", so
    # they went with no card.
    session, job_id = _launched(fake_openai, rpc)
    running = "Running the suite now, I'll send you the pass/fail line."
    still = (
        "The suite is still running on your Mac; nothing's come back yet. I'll send the counts "
        "the moment it does."
    )
    tests = {"action": "reply", "job_id": job_id, "prompt": "Run the test suite as it stands."}
    fake_openai.reply(ToolCall("SendToUser", {"content": running}), when=_chat)
    fake_openai.reply(coding_agent(tests, "tests"), when=_chat)
    fake_openai.reply(
        "The job is re-running the suite; I'll pass on the counts as soon as it reports.",
        when=_chat,
    )
    fake_openai.reply(still, when=_chat)

    events = rpc.submit(session, "run its tests")

    assert _sent(events) == [(running, []), (still, [job_id])]
    assert _shown(rpc, session)[-2:] == [(running, []), (still, [job_id])]


@pytest.mark.parametrize("send_first", [True, False])
def test_a_send_beside_a_call_on_the_job_and_after_it_goes_with_its_card(
    send_first: bool,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    # Live run 2026-11-12-23-39-36-5395, rows 199 and 216: "run its tests" sent "Running the test
    # suite now." in the same model step as CodingAgent reply on the job, listing no job.
    session, job_id = _launched(fake_openai, rpc)
    running = "Running the test suite now."
    later = "I'll send you the pass/fail line once it reports."
    tests = {"action": "reply", "job_id": job_id, "prompt": "Run the test suite as it stands."}
    beside = [ToolCall("SendToUser", {"content": running}), coding_agent(tests, "tests")]
    fake_openai.reply(*(beside if send_first else beside[::-1]), when=_chat)
    fake_openai.reply(ToolCall("SendToUser", {"content": later, "end_turn": True}), when=_chat)

    events = rpc.submit(session, "run its tests")

    assert _sent(events) == [(running, [job_id]), (later, [job_id])]
    assert _shown(rpc, session)[-2:] == [(running, [job_id]), (later, [job_id])]


def test_closing_words_go_with_the_card_of_each_job_the_turn_worked_on(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    signup = {**LAUNCH, "title": "Fix the signup", "prompt": "Fix the signup form's error."}
    fake_openai.reply(coding_agent(LAUNCH), coding_agent(signup, "signup"), when=_chat)
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            lambda body: {
                "content": "Started both.",
                "coding_jobs": [
                    output_of(body, "launch")["job_id"],
                    output_of(body, "signup")["job_id"],
                ],
                "end_turn": True,
            },
        ),
        when=_chat,
    )
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Fix the login loop and the signup form in our site's repo")
    second = output(fake_openai, "signup")["job_id"]
    halfway = "Signup is halfway: two files changed so far."
    fake_openai.reply(coding_agent({"action": "get", "job_id": second}, "get"), when=_chat)
    fake_openai.reply(halfway, when=_chat)

    events = rpc.submit(session, "how's the signup one going?")

    assert _sent(events) == [(halfway, [second])]
    assert _shown(rpc, session)[-1] == (halfway, [second])


@pytest.mark.parametrize(
    ("question", "answer"),
    [
        # Live run 2026-11-12-21-41-51-87752, case 4, rows 213-214 (the Mac).
        (
            "what files did it make?",
            "Two files: the script itself, marked executable, and a README on how to run it.",
        ),
        # Live run 2026-11-12-21-48-16-18994, c2a-what-changed (the cloud computer).
        ("What did it change?", "Just two commits, +633 lines across 10 files."),
    ],
)
def test_an_answer_from_memory_after_the_jobs_end_is_reminded_to_go_by_send(
    question: str,
    answer: str,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    session, job_id = _launched(fake_openai, rpc)
    done = "The login fix is done and tested."
    fake_openai.reply(
        ToolCall("SendToUser", {"content": done, "coding_jobs": [job_id], "end_turn": True}),
        when=_chat,
    )
    fake_cloud_computer.finish_coding_job(job_id, summary="Fixed the redirect; test added.")
    rpc.events_until_complete(session_id=session)
    fake_openai.reply(answer, when=_chat)
    fake_openai.reply(
        ToolCall("SendToUser", {"content": answer, "coding_jobs": [job_id], "end_turn": True}),
        when=_chat,
    )

    events = rpc.submit(session, question)

    reminded = [body for body in fake_openai.requests if _chat(body)][-1]
    assert UNSENT_ABOUT_A_JOB in json.dumps(reminded["input"], ensure_ascii=False)
    assert _sent(events) == [(answer, [job_id])]
