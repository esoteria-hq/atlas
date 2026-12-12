"""What an Account's Plan lets it do at the gateway: anyone signs in; only a good Plan with its
profile built reaches Atlas, and anything else is told why with 402."""

import pytest
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketDenialResponse

from atlas.api.contracts.plan import PlanView
from atlas.gateway.plans import KEPT_FOR, PAYMENT_GRACE, PaidPlan
from tests.fakes.fake_openid import google
from tests.gateway.servers import Server, bearer
from tests.gateway.test_sign_in import sign_in

DAY = 86_400.0


def _desktop(server: Server, account: str) -> str:
    _, key = server.accounts().add_device(account, "desktop", "Priya's MacBook")
    return key


def test_anyone_signs_in_and_without_a_plan_is_told_so_not_signed_out(server: Server) -> None:
    server.issuers.who = google("someone@new.co")
    browser = server.website()

    back = sign_in(browser, server)
    refused = browser.get("/whoami")

    assert (back.status_code, back.headers["location"]) == (303, "/")
    assert refused.status_code == 402
    assert PlanView.model_validate(refused.json()).plan == "no-plan"
    assert "set-cookie" not in refused.headers
    account = server.accounts().account_for_email("someone@new.co")
    assert account is not None and account.profile is None


def test_a_plan_whose_atlas_isnt_built_yet_is_setting_up(server: Server) -> None:
    accounts = server.accounts()
    account = accounts.make_account("priya@acme.com")
    accounts.plans.give_free(account.id, None)

    refused = server.gateway().get("/whoami", headers=bearer(_desktop(server, account.id)))

    assert (refused.status_code, refused.json()["plan"]) == (402, "setting-up")


def test_a_good_plan_with_its_profile_reaches_it(server: Server) -> None:
    key = _desktop(server, server.user("alice", "priya@acme.com"))

    seen = server.gateway().get("/whoami", headers=bearer(key))

    assert seen.json() == {"profile": "alice", "authorization": "Bearer alice-token"}


def test_a_free_plan_past_its_date_is_locked_its_data_kept_90_days(server: Server) -> None:
    account = server.user("alice", "priya@acme.com")
    ends = server.wall[0] + 10 * DAY
    server.accounts().plans.give_free(account, ends)
    key = _desktop(server, account)
    server.wall[0] = ends + 1

    refused = server.gateway().get("/whoami", headers=bearer(key))

    view = PlanView.model_validate(refused.json())
    assert (refused.status_code, view.plan, view.kept_until) == (402, "locked", ends + KEPT_FOR)


def test_a_failed_renewal_works_three_days_then_locks(server: Server) -> None:
    account = server.user("alice", "priya@acme.com")
    failed = server.wall[0]
    server.accounts().plans.set_paid(
        account,
        PaidPlan(
            customer="cus_1",
            subscription="sub_1",
            status="past_due",
            until=failed + 30 * DAY,
            payment_failed_at=failed,
            runs_on="atlas-key",
        ),
    )
    key = _desktop(server, account)
    gateway = server.gateway()

    server.wall[0] = failed + PAYMENT_GRACE - 60
    still = gateway.get("/account/plan", headers=bearer(key))
    works = gateway.get("/whoami", headers=bearer(key))
    server.wall[0] = failed + PAYMENT_GRACE + 60
    ended = gateway.get("/whoami", headers=bearer(key))

    assert works.status_code == 200
    assert PlanView.model_validate(still.json()).payment_failed is True
    assert (ended.status_code, ended.json()["plan"]) == (402, "locked")


def test_the_plan_is_answered_to_an_account_with_none(server: Server) -> None:
    account = server.accounts().make_account("someone@new.co")

    answer = server.gateway().get("/account/plan", headers=bearer(_desktop(server, account.id)))

    view = PlanView.model_validate(answer.json())
    assert (answer.status_code, view.plan, view.kind, view.manage) == (
        200,
        "no-plan",
        None,
        "/plan",
    )


def test_the_account_is_answered_to_an_account_with_no_profile(server: Server) -> None:
    account = server.accounts().make_account("someone@new.co")

    answer = server.gateway().get("/account", headers=bearer(_desktop(server, account.id)))

    assert (answer.status_code, answer.json()["email"]) == (200, "someone@new.co")


def test_being_refused_for_the_plan_never_counts_toward_the_throttle(server: Server) -> None:
    account = server.accounts().make_account("someone@new.co")
    gateway = server.gateway()
    key = _desktop(server, account.id)

    statuses = {gateway.get("/whoami", headers=bearer(key)).status_code for _ in range(40)}

    assert statuses == {402}


def test_a_socket_without_a_plan_is_refused_with_402(server: Server) -> None:
    account = server.accounts().make_account("someone@new.co")
    key = _desktop(server, account.id)

    with (
        pytest.raises(WebSocketDenialResponse) as refused,
        server.gateway().websocket_connect("/echo", subprotocols=[f"atlas-bearer.{key}"]),
    ):
        pass

    assert refused.value.status_code == 402


def test_the_desktop_signs_in_without_a_plan_and_its_key_is_told_no_plan(server: Server) -> None:
    server.issuers.who = google("someone@new.co")
    browser: TestClient = server.website()
    sign_in(browser, server)
    challenge = "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"
    asked = {
        "challenge": challenge,
        "return": "http://127.0.0.1:53682/back",
        "state": "s",
        "name": "Priya's MacBook",
    }

    ask = browser.get("/desktop/authorize", params=asked)
    yes = browser.post(
        "/desktop/authorize", data=asked, headers={"Origin": "https://atlas.esoteria.ai"}
    )
    code = yes.headers["location"].split("code=")[1].split("&")[0]
    traded = server.gateway().post(
        "/desktop/token",
        data={
            "code": code,
            "verifier": "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk",
            "return": asked["return"],
        },
    )
    refused = server.gateway().get("/whoami", headers=bearer(traded.json()["key"]))

    assert ask.status_code == 200
    assert (refused.status_code, refused.json()["plan"]) == (402, "no-plan")


def test_an_email_given_a_free_plan_gets_it_and_its_build_at_its_first_sign_in(
    server: Server,
) -> None:
    server.accounts().plans.add_to_guest_list("sam@acme.com", None)
    server.issuers.who = google("Sam@Acme.com", sub="g-sam")
    browser = server.website()

    sign_in(browser, server)
    building = browser.get("/whoami")

    accounts = server.accounts()
    account = accounts.account_for_email("sam@acme.com")
    assert account is not None
    plan = accounts.plans.of(account.id)
    assert plan is not None and (plan.kind, plan.until) == ("free", None)
    assert accounts.jobs.pending(account.id, "build") is not None
    assert (building.status_code, building.json()["plan"]) == (402, "setting-up")
