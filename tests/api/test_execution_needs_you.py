"""When an execution card needs the user: while its work waits on them, or while an approval card
its work prepared waits for their yes, never for a pause they chose."""

from contextlib import closing

from fastapi.testclient import TestClient

from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.api.test_linear_events import ambient, body, post
from tests.api.test_proactive_notifications import comment, reviewing
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.reviewer import hold_what_reaches_people


def test_a_finished_card_needs_the_rep_while_an_approval_card_it_prepared_waits(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    hold_what_reaches_people(fake_openai)
    ambient(rpc, browser)
    account = rpc.call("connection.list")["connections"][-1]["id"]
    fake_openai.reply(comment(account, "Confirming Friday for the pilot."))
    fake_openai.reply("The pilot comment waits for your review.")
    assert post(browser, body()).status_code == 200
    card, draft = reviewing(rpc)
    with closing(connect()) as database:
        database.execute(
            "UPDATE tasks SET status='completed',wait_reason=NULL WHERE id=?", (card["id"],)
        )
        database.commit()

    [finished] = rpc.call("execution.list")["cards"]

    assert finished["task"]["status"] == "completed"
    assert [review["id"] for review in finished["reviews"]] == [draft["id"]]
    assert finished["needs_you"] is True
