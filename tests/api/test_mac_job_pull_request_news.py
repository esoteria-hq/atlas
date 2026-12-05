"""GitHub's news of a coding job's pull request on the user's Mac whose Repository the user never
picked, so no webhook brings it: the engine asks the Mac every few minutes, and the Mac reads the
pull request with the user's own `gh` (`coding.pull_request`). What the first read finds from
before the job ended, or with no time, is taken as already seen; a comment, review, comment on a
line or failed check after that wakes the job's chat, which follows the same job up on the Mac,
once. A pull request in a picked Repository is left to the webhook, and a merged or closed one is
read no more."""

import json
from collections.abc import Sequence
from datetime import timedelta
from typing import Any

from fastapi.testclient import TestClient

from atlas.api import engine_work
from tests.api.fake_mac import FakeMac, mac_on_the_line
from tests.api.picked_repository import fake_providers as fake_providers
from tests.api.picked_repository import github as github
from tests.api.picked_repository import picked as picked
from tests.api.rpc import Rpc
from tests.api.test_instant_sources import eventually
from tests.api.test_ws_coding_job_in_a_project_folder import IN_BILLING
from tests.api.test_ws_coding_job_on_the_mac import PR as PICKED_PR
from tests.api.test_ws_coding_job_on_the_mac import done, ended, launched_always, working
from tests.api.test_ws_coding_jobs import FIX, coding_agent
from tests.api.test_ws_coding_jobs import named as named
from tests.fakes.clock import MovableClock
from tests.fakes.fake_github import FakeGitHub
from tests.fakes.fake_openai import FakeOpenAI, task_note

type Json = dict[str, Any]

# The pull request the user's `gh` opened for a job in their billing project, whose Repository
# they never picked for Atlas.
BILLING_PR = "https://github.com/esoteria/billing/pull/4"
# Past the few minutes the engine waits between two reads of one pull request.
LATER = timedelta(minutes=5)
# What was on the pull request when it was first read.
BEFORE: list[Json] = [
    {
        "kind": "comment",
        "id": "IC_preview",
        "login": "vercel",
        "body": "Preview deployed at https://billing-preview.example",
    },
    {
        "kind": "review",
        "id": "PRR_early",
        "login": "sam",
        "state": "commented",
        "body": "Early look.",
    },
    {
        "kind": "failed_check",
        "id": "lint@" + "a" * 40,
        "name": "lint",
        "conclusion": "failure",
        "head_sha": "a" * 40,
    },
]
ASKED: Json = {
    "kind": "comment",
    "id": "IC_asked",
    "login": "dana",
    "body": "Please add a test for the empty cart.",
    "url": BILLING_PR + "#issuecomment-2",
}
FAILED: Json = {
    "kind": "failed_check",
    "id": "test@" + "c" * 40,
    "name": "test",
    "conclusion": "failure",
    "head_sha": "c" * 40,
    "url": "https://github.com/esoteria/billing/actions/runs/7",
}


def read(job_id: str, items: Sequence[Json], state: str = "open") -> Json:
    return {"job_id": job_id, "state": state, "items": list(items)}


def _ended_in_billing(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, mac: FakeMac
) -> tuple[str, str]:
    """A job in the user's billing project launched in a chat and done, its pull request opened
    by the user's `gh`; the engine's first read of it is still to answer (`_first_read`)."""
    session, job_id, _start = launched_always(client, rpc, fake_openai, mac, IN_BILLING)
    fake_openai.reply("The billing fix is done on your Mac; here's the pull request.")
    ended(mac, done(job_id, pr_url=BILLING_PR))
    rpc.events_until_complete(session_id=session)
    return session, job_id


def _first_read(mac: FakeMac, job_id: str, items: Sequence[Json]) -> None:
    first = mac.next_ask()
    assert (first["method"], first["params"]) == ("coding.pull_request", {"job_id": job_id})
    mac.answer(first, read(job_id, items))


def _done_in_billing(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, mac: FakeMac
) -> tuple[str, str]:
    """A job in the user's billing project done (`_ended_in_billing`), the engine's first read of
    its pull request answered with `BEFORE`, whose items carry no time."""
    session, job_id = _ended_in_billing(client, rpc, fake_openai, mac)
    _first_read(mac, job_id, BEFORE)
    return session, job_id


def _read_again(mac: FakeMac, clock: MovableClock, job_id: str, said: Json) -> None:
    """A few minutes on, the engine reads the pull request again; the Mac answers `said`."""
    clock.now += LATER
    again = mac.next_ask()
    assert (again["method"], again["params"]) == ("coding.pull_request", {"job_id": job_id})
    mac.answer(again, said)


def _followed_up(mac: FakeMac, rpc: Rpc, session: str, job_id: str) -> None:
    """The chat's turn the news woke sends the job the fix on the Mac (`_script_follow_up`)."""
    more = mac.next_ask()
    assert more["method"] == "coding.reply"
    assert (more["params"]["job_id"], more["params"]["prompt"]) == (job_id, FIX)
    mac.answer(more, working(job_id, restarted=True))
    rpc.events_until_complete(session_id=session)


def _script_follow_up(fake_openai: FakeOpenAI, job_id: str, reply: str) -> None:
    """The model's turn on the news: it sends the job the fix, then says `reply`. Scripted before
    the read that brings the news."""
    fake_openai.reply(coding_agent({"action": "reply", "job_id": job_id, "prompt": FIX}, "fix"))
    fake_openai.reply(reply)


def _sent(fake_openai: FakeOpenAI, words: str) -> int:
    """How many requests the model was sent with `words` anywhere in them."""
    return sum(words in json.dumps(body) for body in fake_openai.requests)


def _note_with(fake_openai: FakeOpenAI, words: str) -> str:
    return next(note for body in fake_openai.requests if words in (note := task_note(body)))


def test_a_comment_after_the_job_ended_wakes_its_chat_which_replies_to_the_job_on_the_mac(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    reply = "Dana asked for a test of the empty cart; I sent it to the job on your Mac."
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id = _done_in_billing(client, rpc, fake_openai, mac)
        _script_follow_up(fake_openai, job_id, reply)
        _read_again(mac, clock, job_id, read(job_id, [*BEFORE, ASKED]))
        _followed_up(mac, rpc, session, job_id)

    note = _note_with(fake_openai, "Please add a test for the empty cart.")
    assert job_id in note and "esoteria/billing#4" in note
    assert "dana commented: Please add a test for the empty cart." in note
    assert BILLING_PR + "#issuecomment-2" in note
    [card] = rpc.call("coding_job.list", {"session_id": session})["cards"]
    assert (card["where"], card["state"]) == ("mac", "working")


def test_what_is_on_the_pull_request_at_its_first_read_wakes_nothing(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id = _done_in_billing(client, rpc, fake_openai, mac)
        before = rpc.call("task.list", {"session_id": session})["tasks"]
        asked = len(fake_openai.requests)
        _read_again(mac, clock, job_id, read(job_id, BEFORE))

        assert mac.asks_nothing_for(engine_work.PASS_EVERY * 6), mac.strays
    assert rpc.call("task.list", {"session_id": session})["tasks"] == before
    assert len(fake_openai.requests) == asked
    assert _sent(fake_openai, "Preview deployed") == 0


def test_the_same_comment_read_again_is_told_once(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    reply = "I sent Dana's test to the job on your Mac."
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id = _done_in_billing(client, rpc, fake_openai, mac)
        _script_follow_up(fake_openai, job_id, reply)
        _read_again(mac, clock, job_id, read(job_id, [*BEFORE, ASKED]))
        _followed_up(mac, rpc, session, job_id)
        fake_openai.reply("The billing fix is done again on your Mac.")
        ended(mac, done(job_id, pr_url=BILLING_PR))
        rpc.events_until_complete(session_id=session)
        asked = len(fake_openai.requests)

        _read_again(mac, clock, job_id, read(job_id, [*BEFORE, ASKED]))

        assert mac.asks_nothing_for(engine_work.PASS_EVERY * 6), mac.strays
    assert len(fake_openai.requests) == asked


def test_a_failed_check_after_the_job_ended_wakes_its_chat(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    reply = "The test check failed on the billing fix; I sent the fix to the job on your Mac."
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id = _done_in_billing(client, rpc, fake_openai, mac)
        _script_follow_up(fake_openai, job_id, reply)
        _read_again(mac, clock, job_id, read(job_id, [*BEFORE, FAILED]))
        _followed_up(mac, rpc, session, job_id)

    note = _note_with(fake_openai, "check “test” ended failure")
    assert "CI failed on ccccccc" in note and "esoteria/billing#4" in note
    assert "https://github.com/esoteria/billing/actions/runs/7" in note
    assert "check “lint”" not in note


def test_a_pull_request_in_a_picked_repository_is_left_to_githubs_webhook(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, github: FakeGitHub
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id, _start = launched_always(client, rpc, fake_openai, mac)
        github.pulls[12] = {
            "number": 12,
            "html_url": PICKED_PR,
            "draft": False,
            "head": {"ref": f"atlas/{job_id}", "repo": {"full_name": "acme/private"}},
            "base": {"ref": "main", "repo": {"full_name": "acme/private"}},
        }
        fake_openai.reply("The login fix is done on your Mac; here's the pull request.")
        ended(mac, done(job_id))
        rpc.events_until_complete(session_id=session)
        eventually(lambda: [r for r in github.requests if r.url.path.endswith("/pulls/12")], bool)

        assert mac.asks_nothing_for(engine_work.PASS_EVERY * 6), mac.strays


def test_a_merged_pull_request_shows_on_the_jobs_card_and_is_read_no_more(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id = _done_in_billing(client, rpc, fake_openai, mac)
        [card] = rpc.call("coding_job.list", {"session_id": session})["cards"]
        assert card["pull_request"] == {"url": BILLING_PR, "state": "open"}
        _read_again(mac, clock, job_id, read(job_id, BEFORE, state="merged"))
        eventually(
            lambda: rpc.call("coding_job.list", {"session_id": session})["cards"],
            lambda cards: cards[0]["pull_request"]["state"] == "merged",
        )

        clock.now += LATER * 12
        assert mac.asks_nothing_for(engine_work.PASS_EVERY * 6), mac.strays


def test_a_check_that_failed_after_the_job_ended_wakes_its_chat_from_the_first_read(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    # CI often fails in the minutes before the engine first reads the pull request.
    reply = "The test check failed right away; I sent the fix to the job on your Mac."
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id = _ended_in_billing(client, rpc, fake_openai, mac)
        ended_at = clock.now
        _script_follow_up(fake_openai, job_id, reply)
        _first_read(mac, job_id, [{**FAILED, "at": (ended_at + timedelta(minutes=1)).isoformat()}])
        _followed_up(mac, rpc, session, job_id)

    note = _note_with(fake_openai, "check “test” ended failure")
    assert "CI failed on ccccccc" in note and "esoteria/billing#4" in note


def test_a_comment_from_before_the_job_ended_wakes_nothing_at_the_first_read(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id = _ended_in_billing(client, rpc, fake_openai, mac)
        before = rpc.call("task.list", {"session_id": session})["tasks"]
        asked = len(fake_openai.requests)
        earlier = (clock.now - timedelta(hours=1)).isoformat()
        _first_read(mac, job_id, [{**ASKED, "at": earlier}])

        assert mac.asks_nothing_for(engine_work.PASS_EVERY * 6), mac.strays
    assert rpc.call("task.list", {"session_id": session})["tasks"] == before
    assert len(fake_openai.requests) == asked
    assert _sent(fake_openai, "Please add a test for the empty cart.") == 0
