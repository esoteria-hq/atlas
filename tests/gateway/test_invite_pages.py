"""An invite link as a guest's browser meets it: who invited them, signing in, their place, the
Mac app's download, and the free week starting at their first sign-in to the app."""

from pathlib import Path

from fastapi.testclient import TestClient

from atlas.gateway.invites import FREE_WEEK
from tests.fakes.fake_openid import google
from tests.gateway.servers import WEBSITE, Server
from tests.gateway.test_desktop_sign_in import said_yes, trade
from tests.gateway.test_sign_in import sign_in

IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Safari/604.1"
MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/141.0.0.0"
WINDOWS = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/141.0.0.0"
DOWNLOADS = "https://downloads.esoteria.ai/atlas"


def invite_of(server: Server, places: int | None = None) -> str:
    """The code of the invite link of rowan@example.com, a user with an Atlas."""
    accounts = server.accounts()
    rowan = accounts.account_for_email("rowan@example.com") or accounts.make_account(
        "rowan@example.com"
    )
    accounts.record_sign_in(rowan.id, "google", "rowan-subject", "Rowan Holland")
    return accounts.invites.of(rowan.id, places=places).code


def guest_browser(server: Server, code: str, user_agent: str = IPHONE) -> TestClient:
    """dana@acme.com's browser, signed in from the invite link and on its join page."""
    server.issuers.who = google("dana@acme.com")
    browser = server.website()
    browser.headers["User-Agent"] = user_agent
    back = sign_in(browser, server, path=f"?next=/invite/{code}/join")
    assert back.headers["location"] == f"/invite/{code}/join"
    return browser


def dana(server: Server) -> str:
    account = server.accounts().account_for_email("dana@acme.com")
    assert account is not None
    return account.id


def test_the_link_says_who_invited_you_and_offers_the_sign_ins(server: Server) -> None:
    code = invite_of(server)

    page = server.website().get(f"/invite/{code}")

    assert page.status_code == 200
    assert "Rowan Holland invited you to Atlas" in page.text
    assert "free for a week" in page.text
    assert f"/sign-in/google?next=%2Finvite%2F{code}%2Fjoin" in page.text
    assert f"/sign-in/microsoft?next=%2Finvite%2F{code}%2Fjoin" in page.text
    assert "width=device-width" in page.text


def test_a_link_atlas_never_made_says_so(server: Server) -> None:
    page = server.website().get("/invite/nosuchcode")

    assert page.status_code == 404
    assert "isn't one Atlas made" in page.text


def test_signing_in_from_the_link_holds_a_place_and_starts_nothing(server: Server) -> None:
    code = invite_of(server)
    browser = guest_browser(server, code)

    page = browser.get(f"/invite/{code}/join")

    accounts = server.accounts()
    guest = accounts.invites.guest(dana(server))
    assert page.status_code == 200
    assert "You're in" in page.text
    assert guest is not None and guest.started_at is None
    assert accounts.plans.of(dana(server)) is None
    assert accounts.jobs.pending(dana(server)) is None


def test_on_a_phone_the_guest_is_sent_to_their_mac(server: Server) -> None:
    server.downloads = DOWNLOADS
    code = invite_of(server)

    page = guest_browser(server, code, IPHONE).get(f"/invite/{code}/join")

    assert "atlas.esoteria.ai/download" in page.text
    assert "dana@acme.com" in page.text
    assert "Atlas-latest.dmg" not in page.text
    assert "/invite/start" not in page.text


def test_on_a_mac_the_guest_gets_the_download(server: Server) -> None:
    server.downloads = DOWNLOADS
    code = invite_of(server)

    page = guest_browser(server, code, MAC).get(f"/invite/{code}/join")

    assert f"{DOWNLOADS}/stable/darwin/universal/Atlas-latest.dmg" in page.text
    assert "Download for Mac" in page.text


def test_a_signed_in_browser_opening_the_link_goes_straight_on(server: Server) -> None:
    code = invite_of(server)
    browser = guest_browser(server, code)

    again = browser.get(f"/invite/{code}")

    assert (again.status_code, again.headers["location"]) == (303, f"/invite/{code}/join")


def test_the_week_starts_when_the_guest_first_signs_in_to_the_app(server: Server) -> None:
    code = invite_of(server)
    browser = guest_browser(server, code, MAC)
    browser.get(f"/invite/{code}/join")
    server.wall[0] += 2 * 86_400

    traded = trade(server, said_yes(browser)["code"])

    plan = server.accounts().plans.of(dana(server))
    assert traded.status_code == 200
    assert plan is not None
    assert (plan.kind, plan.until) == ("free", server.wall[0] + FREE_WEEK)
    assert server.accounts().jobs.pending(dana(server), "build") is not None


def test_a_second_computer_doesnt_start_the_week_again(server: Server) -> None:
    code = invite_of(server)
    browser = guest_browser(server, code, MAC)
    browser.get(f"/invite/{code}/join")
    trade(server, said_yes(browser)["code"])
    first = server.accounts().plans.of(dana(server))
    server.wall[0] += 3 * 86_400

    trade(server, said_yes(browser)["code"])

    assert server.accounts().plans.of(dana(server)) == first


def test_a_guest_with_no_mac_starts_the_week_in_the_browser(server: Server) -> None:
    code = invite_of(server)
    browser = guest_browser(server, code, WINDOWS)
    page = browser.get(f"/invite/{code}/join")
    assert "Start my week in this browser" in page.text

    started = browser.post("/invite/start", headers={"Origin": WEBSITE})

    plan = server.accounts().plans.of(dana(server))
    assert (started.status_code, started.headers["location"]) == (303, "/")
    assert plan is not None and plan.until == server.wall[0] + FREE_WEEK
    plan_page = browser.get("/plan").text
    assert "Setting up your Atlas" in plan_page
    assert "Payment received" not in plan_page


def test_another_sites_page_cant_start_a_guests_week(server: Server) -> None:
    code = invite_of(server)
    browser = guest_browser(server, code, WINDOWS)
    browser.get(f"/invite/{code}/join")

    refused = browser.post("/invite/start", headers={"Origin": "https://evil.example"})

    assert refused.status_code == 403
    assert server.accounts().plans.of(dana(server)) is None


def test_a_guest_whose_week_hasnt_started_sees_how_to_start_it_not_the_price(
    server: Server,
) -> None:
    code = invite_of(server)
    browser = guest_browser(server, code)
    browser.get(f"/invite/{code}/join")

    plan_page = browser.get("/plan")

    assert (plan_page.status_code, plan_page.headers["location"]) == (303, f"/invite/{code}/join")


def test_a_guest_whose_week_hasnt_started_can_delete_their_account(server: Server) -> None:
    code = invite_of(server)
    browser = guest_browser(server, code)
    browser.get(f"/invite/{code}/join")

    asked = browser.get("/plan", params={"delete": "1"})
    deleted = browser.post(
        "/plan/delete", data={"email": "dana@acme.com"}, headers={"Origin": WEBSITE}
    )

    assert asked.status_code == 200
    assert "action='/plan/delete'" in asked.text
    assert "Continue to payment" not in asked.text
    assert deleted.status_code == 200 and "being deleted" in deleted.text
    assert server.accounts().jobs.pending(dana(server), "forget") is not None


def test_a_guest_given_a_plan_before_starting_opens_their_link_to_atlas(server: Server) -> None:
    code = invite_of(server)
    browser = guest_browser(server, code, MAC)
    browser.get(f"/invite/{code}/join")
    accounts = server.accounts()
    accounts.plans.give_free(dana(server), None)
    accounts.set_profile_token("dana", "dana-token")
    accounts.give_profile(dana(server), "dana")

    again = browser.get(f"/invite/{code}/join")

    assert (again.status_code, again.headers["location"]) == (303, "/")


def test_a_guest_whose_plan_ended_before_starting_opens_their_link_to_their_plan(
    server: Server,
) -> None:
    code = invite_of(server)
    browser = guest_browser(server, code, MAC)
    browser.get(f"/invite/{code}/join")
    server.accounts().plans.give_free(dana(server), None)
    server.accounts().plans.end_now(dana(server))

    again = browser.get(f"/invite/{code}/join")

    assert (again.status_code, again.headers["location"]) == (303, "/plan")


def test_an_invite_with_every_place_taken_says_so(server: Server) -> None:
    code = invite_of(server, places=1)
    guest_browser(server, code).get(f"/invite/{code}/join")
    server.issuers.who = google("lee@acme.com", sub="g-2002")
    late = server.website()

    first = late.get(f"/invite/{code}")
    sign_in(late, server, path=f"?next=/invite/{code}/join")
    after = late.get(f"/invite/{code}/join")

    assert "Every place on Rowan Holland's invite is taken" in first.text
    assert "Every place on Rowan Holland's invite is taken" in after.text
    lee = server.accounts().account_for_email("lee@acme.com")
    assert lee is not None and server.accounts().invites.guest(lee.id) is None


def test_a_signed_in_visitor_to_a_used_up_invite_is_offered_atlas_not_a_sign_in(
    server: Server,
) -> None:
    code = invite_of(server, places=1)
    guest_browser(server, code).get(f"/invite/{code}/join")
    server.issuers.who = google("lee@acme.com", sub="g-2002")
    late = server.website()
    signed_out = late.get(f"/invite/{code}")
    sign_in(late, server)

    signed_in = late.get(f"/invite/{code}/join")

    assert "href='/sign-in'>Sign in to Atlas</a>" in signed_out.text
    assert "href='/'>Open Atlas</a>" in signed_in.text
    assert "Sign in to Atlas" not in signed_in.text


def test_a_guest_who_deleted_their_account_cant_join_again(server: Server) -> None:
    code = invite_of(server)
    guest_browser(server, code).get(f"/invite/{code}/join")
    server.accounts().forget(dana(server))
    browser = guest_browser(server, code)

    page = browser.get(f"/invite/{code}/join")

    assert page.status_code == 200
    assert "free week is for people new to Atlas" in page.text
    assert "href='/plan'" in page.text
    accounts = server.accounts()
    assert accounts.invites.guest(dana(server)) is None
    invite = accounts.invites.found(code)
    assert invite is not None and accounts.invites.places_left(invite) == 9


def test_a_user_with_a_plan_opening_a_link_goes_to_their_plan(server: Server) -> None:
    code = invite_of(server)
    accounts = server.accounts()
    accounts.plans.give_free(accounts.make_account("dana@acme.com").id, None)
    browser = guest_browser(server, code)

    opened = browser.get(f"/invite/{code}/join")

    assert (opened.status_code, opened.headers["location"]) == (303, "/plan")
    assert server.accounts().invites.guest(dana(server)) is None


def test_the_inviter_opening_their_own_link_sees_it_and_the_places_left(server: Server) -> None:
    code = invite_of(server)
    server.issuers.who = google("rowan@example.com", sub="rowan-subject")
    browser = server.website()
    sign_in(browser, server)

    page = browser.get(f"/invite/{code}/join")

    assert "your own invite link" in page.text
    assert f"{WEBSITE}/invite/{code}" in page.text
    assert "10 places left" in page.text


def test_a_guest_whose_week_started_goes_to_atlas(server: Server) -> None:
    code = invite_of(server)
    browser = guest_browser(server, code, WINDOWS)
    browser.get(f"/invite/{code}/join")
    browser.post("/invite/start", headers={"Origin": WEBSITE})

    again = browser.get(f"/invite/{code}/join")

    assert (again.status_code, again.headers["location"]) == (303, "/")


def test_atlas_in_the_browser_sends_a_guest_whose_week_hasnt_started_to_start_it(
    server: Server, tmp_path: Path
) -> None:
    server.website_root = website_build(tmp_path)
    code = invite_of(server)
    browser = guest_browser(server, code, MAC)
    browser.get(f"/invite/{code}/join")

    atlas = browser.get("/")

    assert (atlas.status_code, atlas.headers["location"]) == (303, "/plan")
    assert browser.get("/plan").headers["location"] == f"/invite/{code}/join"


def test_on_a_full_server_a_guest_whose_week_hasnt_started_is_put_on_no_waiting_list(
    server: Server, tmp_path: Path
) -> None:
    server.website_root = website_build(tmp_path)
    code = invite_of(server)
    browser = guest_browser(server, code, MAC)
    browser.get(f"/invite/{code}/join")
    server.most_reps = 0

    atlas = browser.get("/")
    plan_page = browser.get("/plan")

    assert (atlas.status_code, atlas.headers["location"]) == (303, "/plan")
    assert (plan_page.status_code, plan_page.headers["location"]) == (303, f"/invite/{code}/join")
    assert server.accounts().jobs.waiting() == []


def test_on_a_full_server_a_guest_who_asked_for_their_week_sees_the_waiting_list(
    server: Server,
) -> None:
    code = invite_of(server)
    browser = guest_browser(server, code, WINDOWS)
    browser.get(f"/invite/{code}/join")
    server.most_reps = 0
    browser.post("/invite/start", headers={"Origin": WEBSITE})

    plan_page = browser.get("/plan")

    assert plan_page.status_code == 200
    assert server.accounts().jobs.waiting() == [dana(server)]


def test_on_a_full_server_a_guest_on_the_waiting_list_can_delete_their_account(
    server: Server,
) -> None:
    code = invite_of(server)
    browser = guest_browser(server, code, WINDOWS)
    browser.get(f"/invite/{code}/join")
    server.most_reps = 0
    browser.post("/invite/start", headers={"Origin": WEBSITE})

    asked = browser.get("/plan", params={"delete": "1"})
    deleted = browser.post(
        "/plan/delete", data={"email": "dana@acme.com"}, headers={"Origin": WEBSITE}
    )

    assert "Atlas is at capacity" in asked.text and "action='/plan/delete'" in asked.text
    assert "its invite can't give it a free week again" in asked.text
    assert deleted.status_code == 200 and "being deleted" in deleted.text
    assert "Your plan is cancelled" not in deleted.text
    assert server.accounts().jobs.pending(dana(server), "forget") is not None


def test_atlas_in_the_browser_opens_for_a_guest_whose_week_started(
    server: Server, tmp_path: Path
) -> None:
    server.website_root = website_build(tmp_path)
    code = invite_of(server)
    browser = guest_browser(server, code, WINDOWS)
    browser.get(f"/invite/{code}/join")
    browser.post("/invite/start", headers={"Origin": WEBSITE})

    atlas = browser.get("/")

    assert atlas.status_code == 200
    assert "<div id='root'>" in atlas.text


def website_build(tmp_path: Path) -> Path:
    root = tmp_path / "web"
    (root / "web").mkdir(parents=True)
    (root / "web" / "index.html").write_text("<!doctype html><div id='root'></div>")
    return root
