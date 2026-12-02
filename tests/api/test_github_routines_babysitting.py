""" "Babysit this pull request" is a routine on the pull request's events, merged and closed among
them, and it deletes itself once the run that merged or closed woke ends; a run that failed
first waits on Needs you for the user's Try again or Stop."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from atlas.api import github_routines
from tests.api.github_routine_cases import (
    BABYSIT,
    INSTRUCTION,
    PR,
    Json,
    asked,
    listed,
    pull_request,
    quiet,
    ran,
    runs_of,
    submitted,
)
from tests.api.github_routine_cases import app_options as app_options
from tests.api.github_routine_cases import fake_providers as fake_providers
from tests.api.github_routine_cases import github as github
from tests.api.github_routine_cases import named as named
from tests.api.github_routine_cases import picked as picked
from tests.api.github_routine_cases import route as route
from tests.api.github_routine_cases import route_broker as route_broker
from tests.api.routine_tool_calls import creates
from tests.api.rpc import Rpc
from tests.api.test_github_events import (
    deliver,
)
from tests.api.test_instant_sources import eventually
from tests.api.test_routine_tool import results
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.waits import quiet_for


@pytest.mark.parametrize(
    "closed",
    [pull_request("closed", merged=True), pull_request("closed")],
    ids=["merged", "closed"],
)
def test_babysitting_a_pull_request_watches_it_and_ends_once_it_is_merged_or_closed(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    route: str,
    clock: MovableClock,
    closed: Json,
) -> None:
    pack = {"repo": "Acme/Private", "pr": PR, "events": BABYSIT}
    answered = asked(fake_openai, rpc, pack, "Babysit acme/private#12 for me")
    [routine] = listed(rpc)
    fake_openai.reply("Dana approved the login fix.")

    deliver(browser, route, "pull_request_review", submitted("approved"), delivery="r-1")
    ran(rpc, routine)
    eventually(lambda: runs_of(rpc, routine)[0]["task"]["status"], lambda s: s == "completed")
    # Still watching after the review: only merged or closed ends it.
    quiet(rpc, routine)
    assert [r["id"] for r in listed(rpc)] == [routine["id"]]
    fake_openai.reply("The login fix landed; nothing more to watch.")
    deliver(browser, route, "pull_request", closed, delivery="c-1")
    # The close starts a run of its own, which begins once 5 minutes have passed since the last.
    clock.now += timedelta(minutes=6)

    assert "error" not in answered, answered
    assert answered["routine"]["trigger"]["repository_id"] == 1
    eventually(lambda: listed(rpc), lambda found: found == [])
    # The routine goes as the close's run ends, before the Coordinator shows that run's card.
    runs = ran(rpc, routine, 2)
    assert [run["task"]["result"] for run in runs] == [
        "The login fix landed; nothing more to watch.",
        "Dana approved the login fix.",
    ]
    assert all(run["task"]["status"] == "completed" for run in runs)
    # Deleted as the Routines page deletes one: brought back from there, it stays.
    assert rpc.call("routine.restore", {"routine_id": routine["id"]})["accepted"] is True
    quiet(rpc, routine)
    assert [r["id"] for r in listed(rpc)] == [routine["id"]]


def test_a_pull_request_kept_as_an_open_item_is_still_watched_through_its_github_routine(
    fake_openai: FakeOpenAI, rpc: Rpc, route: str, clock: MovableClock
) -> None:
    # No news reaches an Open item from GitHub's events: only a routine hears them, so the item
    # the chat keeps for the pull request leaves its babysit routine to be saved.
    from tests.api.open_item_writes import file_call

    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "add",
                    "text": "Babysit acme/private#12, the login fix, until it merges",
                    "done_when": "It merges or closes.",
                    "waiting_on": "none",
                    "evidence": "The user asked Atlas to babysit it.",
                }
            ),
        )
    )
    ends = (clock() + timedelta(days=14)).replace(tzinfo=None).isoformat(timespec="minutes")
    creates(
        fake_openai,
        {
            "name": "Babysit the login fix",
            "prompt": INSTRUCTION,
            "description": "Keeps an eye on the login fix's pull request until it lands.",
            "trigger": {"type": "github", "repo": "acme/private", "pr": PR, "events": BABYSIT},
            "ends_at": ends,
        },
    )
    fake_openai.reply("I'm watching the pull request until it's merged or closed.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Babysit acme/private#12 for me")

    [answered] = results(fake_openai, "UpdateRoutine")
    assert "error" not in answered, answered
    assert [r["name"] for r in listed(rpc)] == ["Babysit the login fix"]


def failed_close(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, route: str, clock: MovableClock
) -> tuple[Json, Json]:
    """A babysitting routine whose pull request merged after a review, and the merge's run
    failed: the routine and that run's card."""
    pack = {"repo": "Acme/Private", "pr": PR, "events": BABYSIT}
    asked(fake_openai, rpc, pack, "Babysit acme/private#12 for me")
    [routine] = listed(rpc)
    fake_openai.reply("Dana approved the login fix.")
    deliver(browser, route, "pull_request_review", submitted("approved"), delivery="r-1")
    ran(rpc, routine)
    eventually(lambda: runs_of(rpc, routine)[0]["task"]["status"], lambda s: s == "completed")
    fake_openai.fail(400, "failed")
    deliver(browser, route, "pull_request", pull_request("closed", merged=True), delivery="c-1")
    clock.now += timedelta(minutes=6)
    found = eventually(
        lambda: runs_of(rpc, routine), lambda cards: any(c["stuck_fix"] for c in cards)
    )
    [closing] = [card for card in found if card["stuck_fix"]]
    return routine, closing


def test_a_failed_close_run_waits_on_needs_you_with_try_again_and_ends_the_routine_once_it_runs(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    route: str,
    clock: MovableClock,
) -> None:
    routine, closing = failed_close(fake_openai, rpc, browser, route, clock)

    # Nothing runs a closed pull request's routine again: its last run's failure is the user's.
    assert closing["task"]["status"] == "failed"
    assert (closing["needs_you"], closing["stuck_fix"]) == (True, "try_again")
    quiet(rpc, routine)
    assert [r["id"] for r in listed(rpc)] == [routine["id"]]
    fake_openai.reply("The login fix landed; nothing more to watch.")
    assert rpc.call("task.continue", {"task_id": closing["id"]})["accepted"] is True
    eventually(lambda: listed(rpc), lambda found: found == [])
    [again] = [card for card in runs_of(rpc, routine) if card["id"] == closing["id"]]
    assert (again["task"]["status"], again["stuck_fix"]) == ("completed", None)


@pytest.mark.parametrize("stopped_from", ["its card", "Routines"])
def test_stopping_a_failed_close_ends_the_routine(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    route: str,
    clock: MovableClock,
    stopped_from: str,
) -> None:
    routine, closing = failed_close(fake_openai, rpc, browser, route, clock)

    # The stuck card's Stop is the engine's Dismiss.
    stopped = (
        rpc.call("execution.attention", {"task_id": closing["id"], "action": "dismiss"})
        if stopped_from == "its card"
        else rpc.call("routine.stop", {"routine_id": routine["id"]})
    )

    assert stopped["accepted"] is True
    eventually(lambda: listed(rpc), lambda found: found == [])


@pytest.mark.parametrize("close", ["failed", "running"])
def test_a_babysitting_routine_deleted_after_its_close_and_restored_stays(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    route: str,
    clock: MovableClock,
    close: str,
) -> None:
    held = None
    if close == "failed":
        routine, _ = failed_close(fake_openai, rpc, browser, route, clock)
    else:
        pack = {"repo": "Acme/Private", "pr": PR, "events": BABYSIT}
        asked(fake_openai, rpc, pack, "Babysit acme/private#12 for me")
        [routine] = listed(rpc)
        held = Hold()
        fake_openai.reply(held, "The login fix landed; nothing more to watch.")
        merged = pull_request("closed", merged=True)
        deliver(browser, route, "pull_request", merged, delivery="c-1")
        held.wait_reached()

    # Deleted on Routines while its close's run waits on the user or runs, then the toast's Undo.
    assert rpc.call("routine.delete", {"routine_id": routine["id"]})["accepted"] is True
    assert rpc.call("routine.restore", {"routine_id": routine["id"]})["accepted"] is True
    if held is not None:
        held.release()

    # Atlas's GitHub look, which ends a closed pull request's routine, comes every LOOK_EVERY.
    assert quiet_for(
        github_routines.LOOK_EVERY * 3,
        lambda: [r["id"] for r in listed(rpc)] != [routine["id"]],
    )
