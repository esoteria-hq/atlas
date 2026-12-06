"""The card tour's send chat, whose Linear comment Auto Review holds on its own card, says nothing
about its cards while that card waits: the card is the whole ask (`card_claims`)."""

from fastapi.testclient import TestClient

from tests.api.rpc import Rpc
from tests.api.test_verify_atlas_chats import card_tour, of
from tests.api.test_ws_linear import Linear, connect
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.reviewer import hold_what_reaches_people


def test_the_tour_send_chat_says_only_that_it_is_on_it_while_its_comment_waits(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, linear: Linear
) -> None:
    connect(rpc, browser)
    hold_what_reaches_people(fake_openai)
    tour = card_tour(fake_openai, issue="22222222-2222-4222-8222-222222222222")
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, tour.CHATS["send"])

    headings = [request["card"]["heading"] for request in of("approval.request", events)]
    assert "Allow Atlas to comment on Pilot in Linear?" in headings
    assert [sent["content"] for sent in of("message.sent", events)] == [
        "On it: the email to Priya, the kickoff and a note on ENG-42."
    ]
