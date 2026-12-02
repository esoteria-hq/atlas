"""An Open item is found before a second one is made
(.scratch/acts-ahead/issues/02-an-item-is-found-before-a-second-one-is-made.md): work Atlas started
itself that adds an item citing a source an open item already cites adds nothing and is shown that
item, to write onto or, when it really is another thing, to add again naming it as separate. The
user's own chat, a source no open item cites, a closed item and a source naming a whole account
never stop an add, nor does an item the run wrote itself."""

import json
import time
from collections.abc import Callable
from contextlib import closing

from fastapi.testclient import TestClient

from atlas.store import open_items
from atlas.store.db import connect
from tests.api.open_item_steps import perform
from tests.api.open_item_writes import file_call
from tests.api.rpc import Json, Rpc
from tests.api.test_an_item_owns_its_works_card import SECOND, output_of
from tests.api.test_linear_events import ambient, body, post
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.api.tracked_items import TRACKED
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.waits import until

# The issue every Linear change in these tests is about (`test_linear_events.body`).
ISSUE = "22222222-2222-4222-8222-222222222222"
OTHER_ISSUE = "33333333-3333-4333-8333-333333333333"


def linear_account(rpc: Rpc, browser: TestClient) -> str:
    ambient(rpc, browser)
    return rpc.call("connection.list")["connections"][-1]["id"]


def wake_up_writes(
    fake_openai: FakeOpenAI,
    browser: TestClient,
    delivery: str,
    *writes: tuple[str, Json | Callable[[Json], Json]],
) -> list[Json]:
    """A Wake-up on the issue making these UpdateOpenItems calls, by call id, then ending quietly:
    each call's result."""
    for call_id, arguments in writes:
        fake_openai.reply(ToolCall("UpdateOpenItems", file_call(arguments), call_id=call_id))
    fake_openai.reply("Nothing else needs doing.")
    # Each later delivery is a later change of the issue.
    later = {"one": 0, "two": 60}[delivery]
    assert post(browser, body(when=time.time() + later), delivery=delivery).status_code == 200
    return [output_of(fake_openai, call_id) for call_id, _ in writes]


def separately(fields: Json, *items: str) -> Callable[[Json], Json]:
    """A write adding `fields` as a new item, naming `items` as other things."""
    made = file_call(fields)
    assert callable(made)
    return lambda request: {**made(request), "separate_from": list(items)}


def citing(fields: Json, source: str, account: str, resource: str) -> Json:
    return {
        **fields,
        "source_refs": [{"source": source, "connection_id": account, "resource": resource}],
    }


def open_now() -> list[str]:
    with closing(connect()) as database:
        return [item.id for item in open_items.open_now(database)]


def test_a_second_wake_up_on_the_same_source_adds_nothing_and_is_shown_the_first_item(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    linear_account(rpc, browser)
    [first] = wake_up_writes(fake_openai, browser, "one", ("first", TRACKED))
    item = first["item"]["id"]

    [second] = wake_up_writes(fake_openai, browser, "two", ("second", SECOND))

    assert open_now() == [item]
    said = second["error"]
    assert f"(id: {item})" in said and TRACKED["text"] in said, said
    assert f"linear.issue · {first['item']['source_refs'][0]['connection_id']} · {ISSUE}" in said
    assert "separate_from" in said


def test_an_add_naming_the_item_it_was_shown_as_separate_is_added(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    linear_account(rpc, browser)
    [first] = wake_up_writes(fake_openai, browser, "one", ("first", TRACKED))
    item = first["item"]["id"]

    refused, added = wake_up_writes(
        fake_openai,
        browser,
        "two",
        ("second", SECOND),
        ("separate", separately(SECOND, item)),
    )

    assert "error" in refused and "error" not in added, added
    assert open_now() == [item, added["item"]["id"]]


def test_an_add_naming_another_item_as_separate_is_still_shown_the_one_it_shares_with(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    linear_account(rpc, browser)
    [first] = wake_up_writes(fake_openai, browser, "one", ("first", TRACKED))
    item = first["item"]["id"]

    [second] = wake_up_writes(fake_openai, browser, "two", ("second", separately(SECOND, "0" * 32)))

    assert f"(id: {item})" in second["error"]
    assert open_now() == [item]


def test_an_item_citing_no_source_an_open_item_cites_is_added(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    linear_account(rpc, browser)
    session = rpc.call("session.create")["session_id"]
    other = perform(
        fake_openai, rpc, session, citing(TRACKED, "mail.thread", "acme-mail", "thread-1")
    )["item"]["id"]

    [added] = wake_up_writes(fake_openai, browser, "one", ("first", SECOND))

    assert "error" not in added, added
    assert open_now() == [other, added["item"]["id"]]


def test_the_users_chat_adds_an_item_on_a_source_an_open_item_cites(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    account = linear_account(rpc, browser)
    [first] = wake_up_writes(fake_openai, browser, "one", ("first", TRACKED))
    session = rpc.call("session.create")["session_id"]

    added = perform(fake_openai, rpc, session, citing(SECOND, "linear.issue", account, ISSUE))

    assert "error" not in added, added
    assert open_now() == [first["item"]["id"], added["item"]["id"]]


def test_a_closed_item_citing_the_source_never_stops_a_new_one(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    account = linear_account(rpc, browser)
    session = rpc.call("session.create")["session_id"]
    closed = perform(fake_openai, rpc, session, citing(TRACKED, "linear.issue", account, ISSUE))
    perform(
        fake_openai,
        rpc,
        session,
        {"action": "close", "id": closed["item"]["id"], "why": "done", "evidence": "It shipped."},
    )

    [added] = wake_up_writes(fake_openai, browser, "one", ("first", SECOND))

    assert "error" not in added, added
    assert open_now() == [added["item"]["id"]]


def test_a_source_naming_a_whole_account_never_stops_a_new_item(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    account = linear_account(rpc, browser)
    session = rpc.call("session.create")["session_id"]
    whole = citing(TRACKED, "connection.ready", account, account)
    reviewed = perform(fake_openai, rpc, session, whole)["item"]["id"]

    [added] = wake_up_writes(
        fake_openai, browser, "one", ("first", citing(SECOND, "connection.ready", account, account))
    )

    assert "error" not in added, added
    assert open_now() == [reviewed, added["item"]["id"]]


def another_issue(when: float) -> bytes:
    """A change to another Linear issue, one no item cites."""
    event = json.loads(body(when=when))
    event["data"]["id"] = OTHER_ISSUE
    return json.dumps(event).encode()


def about(issue: str) -> Callable[[Json], bool]:
    """The requests of the Wake-up on `issue`."""
    return lambda request: issue in json.dumps(request.get("input", []))


def started_before_the_item(
    fake_openai: FakeOpenAI, browser: TestClient, *writes: tuple[str, Json | Callable[[Json], Json]]
) -> tuple[str, list[Json]]:
    """A Wake-up on another issue starts, then a Wake-up on the issue adds an item while it works,
    and then the first makes these writes: that item's id and each write's result."""
    hold = Hold()
    on_other = about(OTHER_ISSUE)
    first, *rest = writes
    fake_openai.reply(
        hold, ToolCall("UpdateOpenItems", file_call(first[1]), call_id=first[0]), when=on_other
    )
    for call_id, arguments in rest:
        fake_openai.reply(
            ToolCall("UpdateOpenItems", file_call(arguments), call_id=call_id), when=on_other
        )
    fake_openai.reply("Nothing else needs doing.", when=on_other)
    assert post(browser, another_issue(time.time()), delivery="other").status_code == 200
    hold.wait_reached()

    def on_the_issue(request: Json) -> bool:
        return about(ISSUE)(request) and not on_other(request)

    try:
        fake_openai.reply(
            ToolCall("UpdateOpenItems", file_call(TRACKED), call_id="first"), when=on_the_issue
        )
        fake_openai.reply("Nothing else needs doing.", when=on_the_issue)
        assert post(browser, body(when=time.time() + 30), delivery="one").status_code == 200
        made = output_of(fake_openai, "first")
        until(lambda: open_now() == [made["item"]["id"]])
    finally:
        hold.release()
    return made["item"]["id"], [output_of(fake_openai, call_id) for call_id, _ in writes]


def test_a_wake_up_is_shown_an_item_other_work_made_since_it_started_before_adding_its_own(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    """Live run 2026-11-15-20-02-39-56862: Dana's email and DocuSign's "Completed" woke Atlas
    seconds apart, on two threads. Neither run found an item when it started, and each added one
    for the one deal. The run adding second is shown the item made meanwhile instead."""
    linear_account(rpc, browser)

    item, [second] = started_before_the_item(fake_openai, browser, ("second", SECOND))

    assert open_now() == [item]
    said = second["error"]
    assert f"(id: {item})" in said and TRACKED["text"] in said, said
    assert "since this work started" in said and "separate_from" in said, said


def test_an_add_naming_the_item_made_meanwhile_as_separate_is_added(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    linear_account(rpc, browser)

    item, [refused, added] = started_before_the_item(
        fake_openai,
        browser,
        ("second", SECOND),
        ("separate", lambda request: separately(SECOND, open_now()[0])(request)),
    )

    assert "error" in refused and "error" not in added, added
    assert open_now() == [item, added["item"]["id"]]


def test_a_run_adds_a_second_item_beside_one_it_wrote_itself(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    linear_account(rpc, browser)

    first, second = wake_up_writes(
        fake_openai, browser, "one", ("first", TRACKED), ("second", SECOND)
    )

    assert "error" not in second, second
    assert open_now() == [first["item"]["id"], second["item"]["id"]]
