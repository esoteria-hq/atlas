"""News about something the user asked Atlas to watch always wakes Atlas, which then decides what
to tell them: a change whose own source an Open item the user asked for cites wakes it without
asking the Decision model, and a change the Decision model matches to such an item wakes it
whatever the stop questions say. An item Atlas opened itself, or one whose tracking the user
stopped, keeps the Decision model's verdict
(docs/adr/2026-11-18-what-the-user-asked-atlas-to-watch-always-wakes-it.md)."""

import json
import time
from contextlib import closing
from typing import Any, Literal

import pytest
from fastapi.testclient import TestClient

from atlas.store import open_items, sessions, tasks
from atlas.store.db import connect
from atlas.store.sessions import Message
from tests.api.model_calls import wait_calls
from tests.api.rpc import Rpc
from tests.api.test_automated_mail import CHECK_PASSED, ME, arrive, connected, decided, outcome
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_typesafe import FakeTypeSafe
from tests.fakes.google_data import Mail

# A passed check, as sure of every stop as the Decision model can be.
STOPPED_FOR_SURE = {"open_item": 0.82, "automated": 1.0, "nothing_to_act_on": 1.0}


@pytest.fixture
def decision_model() -> FakeTypeSafe:
    return FakeTypeSafe(by_words={"notifications@github.com": STOPPED_FOR_SURE})


@pytest.fixture
def app_options(decision_model: FakeTypeSafe) -> dict[str, Any]:
    return {"observe_sources": True, "decider": decision_model}


def an_item(
    *,
    asked: bool,
    cites: tuple[str, str] | None = None,
    monitoring: Literal["active", "paused", "stopped"] = "active",
    goal: str = "watch-pr-248",
) -> str:
    """An Open item watching PR #248, by its id: from the user's own chat when `asked`, else from
    Atlas's own work; citing the email thread `cites` names (account, thread id)."""
    now = time.time()
    text = "Watch PR #248's CI for me until it merges."
    with closing(connect()) as database:
        chat = None
        if asked:
            sessions.create_session(database, "chat", source="chat", model="", now=now)
            said = sessions.add_message(database, "chat", Message("user", text), now=now)
            chat = tasks.begin(
                database,
                session_id="chat",
                message_id=said,
                instruction=text,
                trigger="chat",
                toolset="chat",
                owner="test",
                now=now,
            )
        values: dict[str, Any] = {
            "goal_key": goal,
            "text": text,
            "done_when": "PR #248 merges or closes.",
            "next": "Read its CI results.",
            "waiting_on": "them",
            "monitoring": monitoring,
        }
        if monitoring != "active":
            values["inactive_reason"] = f"The user {monitoring} it."
        if cites:
            account, thread = cites
            values["source_refs"] = [
                {"source": "mail.thread", "connection_id": account, "resource": thread}
            ]
        item = open_items.add(
            database,
            values,
            evidence="The user asked Atlas to watch PR #248." if asked else "Seen earlier.",
            task_id=chat.id if chat else "",
            now=now,
        ).id
        if chat is not None:
            tasks.finish(database, chat, "completed", now=now, result="Watching PR #248.")
        return item


def the_user_asks_to_watch(item_id: str) -> None:
    """The user's chat writes onto an item Atlas opened, as a chat asked to watch something an
    item already cites does: the chat's write lands on that item instead of a new one."""
    now = time.time()
    text = "Keep an eye on PR #248 and tell me when its CI fails."
    with closing(connect()) as database:
        sessions.create_session(database, "ask", source="chat", model="", now=now)
        said = sessions.add_message(database, "ask", Message("user", text), now=now)
        chat = tasks.begin(
            database,
            session_id="ask",
            message_id=said,
            instruction=text,
            trigger="chat",
            toolset="chat",
            owner="test",
            now=now,
        )
        item = open_items.get(database, item_id)
        assert item is not None
        open_items.change(
            database,
            item_id,
            item.revision,
            {"next": "Tell the user when PR #248's CI fails."},
            evidence="The user asked Atlas to watch PR #248.",
            task_id=chat.id,
            now=now,
        )
        tasks.finish(database, chat, "completed", now=now, result="Watching PR #248.")


def decision(subject: str) -> tuple[int, str | None, str, object]:
    """The kept decision on the email with this subject: whether it woke Atlas, the item it
    names, the model that decided and the scores."""
    with closing(connect()) as database:
        for context, woke, item, model, scores in database.execute(
            "SELECT o.context_json,d.woke,d.item_id,d.model,d.scores_json "
            "FROM proactive_observations o JOIN ambient_decisions d ON d.observation_id=o.id"
        ):
            if json.loads(context).get("message", {}).get("subject") == subject:
                return woke, item, model, json.loads(scores) if scores else None
    raise AssertionError(f"no decision kept on {subject!r}")


def test_mail_on_a_thread_an_item_the_user_asked_for_cites_wakes_atlas_unasked(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    account = connected(rpc, browser, fake_google, fake_openai)
    item = an_item(asked=True, cites=(account, CHECK_PASSED.thread_id))
    fake_openai.reply("PR #248's checks passed; nothing to tell the user yet.")
    asked, before = len(decision_model.states), len(fake_openai.requests)

    arrive(fake_google, clock, account, CHECK_PASSED)

    assert outcome(CHECK_PASSED.subject) == "woke"
    wait_calls(rpc, fake_openai, before + 1)
    assert len(decision_model.states) == asked, "the Decision model was asked"
    assert decision(CHECK_PASSED.subject) == (1, item, "watched item", None)


def test_mail_on_a_thread_an_item_atlas_opened_itself_cites_is_still_decided(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    account = connected(rpc, browser, fake_google, fake_openai)
    an_item(asked=False, cites=(account, CHECK_PASSED.thread_id))
    asked = len(decision_model.states)

    arrive(fake_google, clock, account, CHECK_PASSED)
    decided(decision_model, asked + 1)

    why = outcome(CHECK_PASSED.subject)
    assert "it holds nothing to act on" in why, why


def test_a_change_matched_to_an_item_the_user_asked_for_wakes_atlas_past_every_stop(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    account = connected(rpc, browser, fake_google, fake_openai)
    decision_model.item = an_item(asked=True)
    fake_openai.reply("PR #248's checks passed; nothing to tell the user yet.")
    asked, before = len(decision_model.states), len(fake_openai.requests)

    arrive(fake_google, clock, account, CHECK_PASSED)
    decided(decision_model, asked + 1)

    assert outcome(CHECK_PASSED.subject) == "woke"
    wait_calls(rpc, fake_openai, before + 1)
    woke, item, model, scores = decision(CHECK_PASSED.subject)
    assert (woke, item, model) == (1, decision_model.item, "jev-fake")
    assert isinstance(scores, dict) and scores["automated"] == 1.0, scores


def test_a_change_matched_to_an_item_atlas_opened_itself_still_obeys_the_stops(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    account = connected(rpc, browser, fake_google, fake_openai)
    decision_model.item = an_item(asked=False)
    asked = len(decision_model.states)

    arrive(fake_google, clock, account, CHECK_PASSED)
    decided(decision_model, asked + 1)

    why = outcome(CHECK_PASSED.subject)
    assert "no person wrote it to the user" in why, why


@pytest.mark.parametrize("monitoring", ["paused", "stopped"])
def test_an_item_whose_tracking_the_user_stopped_wakes_nothing_by_itself(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
    monitoring: Literal["paused", "stopped"],
) -> None:
    account = connected(rpc, browser, fake_google, fake_openai)
    item = an_item(asked=True, cites=(account, CHECK_PASSED.thread_id), monitoring=monitoring)
    decision_model.item = item
    asked = len(decision_model.states)

    arrive(fake_google, clock, account, CHECK_PASSED)
    decided(decision_model, asked + 1)

    why = outcome(CHECK_PASSED.subject)
    assert "no person wrote it to the user" in why, why


def test_an_item_atlas_opened_that_the_user_then_asked_to_watch_wakes_atlas_unasked(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    # Live 2026-11-18 (runs 2026-11-18-15-12-45-2138 and 2026-11-18-15-13-10-2410): a Wake-up
    # opened the item on PR #512's mail before the user asked on Home to watch the PR, and the
    # chat's write landed on that item, so it kept the Wake-up as its origin.
    account = connected(rpc, browser, fake_google, fake_openai)
    item = an_item(asked=False, cites=(account, CHECK_PASSED.thread_id))
    the_user_asks_to_watch(item)
    fake_openai.reply("PR #248's checks passed; nothing to tell the user yet.")
    asked, before = len(decision_model.states), len(fake_openai.requests)

    arrive(fake_google, clock, account, CHECK_PASSED)

    assert outcome(CHECK_PASSED.subject) == "woke"
    wait_calls(rpc, fake_openai, before + 1)
    assert len(decision_model.states) == asked, "the Decision model was asked"
    assert decision(CHECK_PASSED.subject) == (1, item, "watched item", None)


def test_the_wake_up_on_a_watched_items_news_hears_what_the_user_asked_to_hear(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    # Live 2026-11-25 (runs 2026-11-25-16-48-15-1967374 and 2026-11-25-16-58-00-1988782): told
    # only the item's id, the Wake-up on a passed check showed "CI is green now" to a user who
    # asked to hear when CI fails.
    account = connected(rpc, browser, fake_google, fake_openai)
    item = an_item(asked=False, cites=(account, CHECK_PASSED.thread_id))
    the_user_asks_to_watch(item)
    fake_openai.reply("PR #248's checks passed; nothing to tell the user.")
    before = len(fake_openai.requests)

    arrive(fake_google, clock, account, CHECK_PASSED)
    wait_calls(rpc, fake_openai, before + 1)

    woke = next(
        str(request["input"])
        for request in fake_openai.requests[before:]
        if CHECK_PASSED.subject in str(request["input"])
    )
    assert "Keep an eye on PR #248 and tell me when its CI fails." in woke, woke
    assert "only what those words ask to hear" in woke, woke
    assert 'CI fails." Tell them' in woke, "the quote ends the sentence once"


def test_the_users_own_reply_on_a_watched_thread_is_still_decided(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    # The user writing on the thread is the user acting, not news coming to them: the Decision
    # model still judges it, and "the user already handled it" can leave it asleep.
    account = connected(rpc, browser, fake_google, fake_openai)
    an_item(asked=True, cites=(account, CHECK_PASSED.thread_id))
    decision_model.by_words["I'll merge it after lunch"] = {"open_item": 0.9, "nothing_new": 1.0}
    reply = Mail(
        CHECK_PASSED.thread_id,
        sender=f"Sam <{ME}>",
        subject=CHECK_PASSED.subject,
        text="Thanks, I'll merge it after lunch.",
    )
    asked = len(decision_model.states)

    arrive(fake_google, clock, account, reply)
    decided(decision_model, asked + 1)

    assert outcome(reply.subject) != "woke"


def test_a_watched_item_wakes_atlas_unasked_though_an_older_item_of_atlas_cites_the_thread_too(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    # Live 2026-11-18 (run 2026-11-18-15-34-00-30702): the merge's mail on the PR's thread went to
    # the Decision model, since the oldest item citing that thread was one Atlas opened on Dana's
    # order form, not the PR #512 watch the user asked for, which cited it too.
    account = connected(rpc, browser, fake_google, fake_openai)
    an_item(asked=False, cites=(account, CHECK_PASSED.thread_id), goal="dana-order-form")
    watch = an_item(asked=True, cites=(account, CHECK_PASSED.thread_id))
    fake_openai.reply("PR #248's checks passed; nothing to tell the user yet.")
    asked, before = len(decision_model.states), len(fake_openai.requests)

    arrive(fake_google, clock, account, CHECK_PASSED)

    assert outcome(CHECK_PASSED.subject) == "woke"
    wait_calls(rpc, fake_openai, before + 1)
    assert len(decision_model.states) == asked, "the Decision model was asked"
    assert decision(CHECK_PASSED.subject) == (1, watch, "watched item", None)
