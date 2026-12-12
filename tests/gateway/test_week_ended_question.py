"""A guest whose free week ended unpaid is asked one question on the Plan-ended page: why they
didn't keep Atlas. The answer is kept in the Accounts store for the builder to tell Slack, once."""

import pytest
from fastapi.testclient import TestClient

from atlas.bearer import RunsOn
from atlas.gateway.invites import FREE_WEEK
from atlas.gateway.plans import PaidPlan
from tests.gateway.servers import WEBSITE, Server
from tests.gateway.test_invite_pages import WINDOWS, dana, guest_browser, invite_of

QUESTION = "What would have made Atlas worth paying for?"
TOO_LONG = "Your answer was too long to send. Shorten it and send it again."


def _week_ended(server: Server) -> TestClient:
    code = invite_of(server)
    browser = guest_browser(server, code, WINDOWS)
    browser.get(f"/invite/{code}/join")
    browser.post("/invite/start", headers={"Origin": WEBSITE})
    accounts = server.accounts()
    accounts.set_profile_token("dana", "dana-token")
    accounts.give_profile(dana(server), "dana")
    server.wall[0] += FREE_WEEK + 60
    return browser


def test_a_guest_whose_week_ended_is_asked_why_and_the_answer_is_kept_once(
    server: Server,
) -> None:
    browser = _week_ended(server)

    page = browser.get("/plan")
    answered = browser.post(
        "/plan/why",
        data={"why": "  It needs to read Outlook, not just Gmail  "},
        headers={"Origin": WEBSITE},
    )
    after = browser.get(answered.headers["location"])

    assert "Your plan ended" in page.text and QUESTION in page.text
    assert answered.status_code == 303
    assert "Thanks" in after.text and QUESTION not in after.text
    kept = server.accounts().feedback.of(dana(server))
    assert [(each.kind, each.email, each.words) for each in kept] == [
        ("week-ended", "dana@acme.com", "It needs to read Outlook, not just Gmail")
    ]


def test_another_site_cant_answer_and_a_blank_answer_keeps_nothing(
    server: Server,
) -> None:
    browser = _week_ended(server)

    refused = browser.post("/plan/why", data={"why": "spam"}, headers={"Origin": "https://evil"})
    blank = browser.post("/plan/why", data={"why": "   "}, headers={"Origin": WEBSITE})

    assert refused.status_code == 403
    assert blank.status_code == 303
    assert server.accounts().feedback.of(dana(server)) == []


def test_only_the_first_answer_is_kept_however_many_are_sent(server: Server) -> None:
    browser = _week_ended(server)

    for words in ("It needs Outlook", "Too pricey", "It needs Outlook"):
        browser.post("/plan/why", data={"why": words}, headers={"Origin": WEBSITE})

    kept = server.accounts().feedback.of(dana(server))
    assert [each.words for each in kept] == ["It needs Outlook"]


@pytest.mark.parametrize("runs_on", ["atlas-key", "own-key"])
def test_a_guest_who_paid_and_let_it_lapse_isnt_asked_and_their_answer_isnt_kept(
    server: Server, runs_on: RunsOn
) -> None:
    browser = _week_ended(server)
    server.accounts().plans.set_paid(
        dana(server),
        PaidPlan(
            customer="cus_1",
            subscription="sub_1",
            status="canceled",
            until=server.wall[0] - 60,
            payment_failed_at=None,
            runs_on=runs_on,
        ),
    )

    page = browser.get("/plan")
    browser.post("/plan/why", data={"why": "Moved on"}, headers={"Origin": WEBSITE})

    assert "Your plan ended" in page.text and QUESTION not in page.text
    assert server.accounts().feedback.of(dana(server)) == []


@pytest.mark.parametrize(
    # The box takes 2,000 characters; form-encoded, Hindi takes 9 bytes each and an emoji 12.
    "words",
    ["क" * 2000, "😀" * 2000],
    ids=["hindi", "emoji"],
)
def test_an_answer_as_long_as_the_box_allows_is_kept_and_thanked_once(
    server: Server, words: str
) -> None:
    browser = _week_ended(server)

    answered = browser.post("/plan/why", data={"why": words}, headers={"Origin": WEBSITE})
    after = browser.get(answered.headers["location"])

    assert after.text.count("Thanks for telling us") == 1
    assert QUESTION not in after.text
    assert [each.words for each in server.accounts().feedback.of(dana(server))] == [words]


def test_an_answer_too_big_to_read_says_so_and_keeps_nothing(server: Server) -> None:
    browser = _week_ended(server)

    answered = browser.post("/plan/why", data={"why": "😀" * 4000}, headers={"Origin": WEBSITE})
    after = browser.get(answered.headers["location"])

    assert answered.status_code == 303
    assert TOO_LONG in after.text and QUESTION in after.text
    assert server.accounts().feedback.of(dana(server)) == []


def test_an_answer_while_the_week_is_still_good_isnt_kept(server: Server) -> None:
    browser = _week_ended(server)
    server.wall[0] -= FREE_WEEK

    browser.post("/plan/why", data={"why": "Too early"}, headers={"Origin": WEBSITE})

    assert server.accounts().feedback.of(dana(server)) == []
