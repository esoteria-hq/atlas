"""A share's address goes to the profile it names without a token, as an admin link does, naming
in `x-atlas-viewer` the email the viewer's website sign-in proved, and carrying none of the
viewer's own credentials."""

from tests.gateway.servers import Server

LINK = "/shared/alice." + "ab" * 32


def test_a_share_reaches_the_profile_it_names_with_nobody_named_when_nobody_signed_in(
    server: Server,
) -> None:
    opened = server.website().get(LINK)

    assert opened.status_code == 200
    assert opened.json() == {
        "profile": "alice",
        "path": LINK,
        "viewer": None,
        "cookie": None,
        "authorization": None,
    }


def test_a_signed_in_viewer_is_named_by_the_email_their_sign_in_proved_and_their_key_stays_back(
    server: Server,
) -> None:
    accounts = server.accounts()
    dana = accounts.make_account("dana@acme.com")
    _, key = accounts.add_device(dana.id, "website", "Chrome on a Mac")
    browser = server.website()
    browser.cookies.set("__Host-atlas", key, domain="atlas.esoteria.ai")

    opened = browser.get(LINK, headers={"x-atlas-viewer": "ceo@acme.com"})

    assert opened.json()["viewer"] == "dana@acme.com"
    assert opened.json()["cookie"] is None


def test_a_viewer_header_a_client_sends_never_reaches_the_profile(server: Server) -> None:
    opened = server.website().get(LINK, headers={"x-atlas-viewer": "ceo@acme.com"})

    assert opened.json()["viewer"] is None


def test_a_desktop_key_names_no_viewer(server: Server) -> None:
    accounts = server.accounts()
    accounts.set_profile_token("bob", "bob-token")
    bob = accounts.account_of_profile("bob") or accounts.make_account(
        "bob@example.com", profile="bob"
    )
    _, key = accounts.add_device(bob.id, "desktop", "Bob's PC")
    browser = server.website()
    browser.cookies.set("__Host-atlas", key, domain="atlas.esoteria.ai")

    assert browser.get(LINK).json()["viewer"] is None


def test_a_share_of_no_profile_gets_the_expired_link_page(server: Server) -> None:
    gone = server.website().get("/shared/mallory." + "ab" * 32)

    assert gone.status_code == 400
    assert gone.text == server.gateway().get("/oauth/callback").text


def test_ended_shares_count_toward_the_throttle(server: Server) -> None:
    browser = server.website()
    for _ in range(10):
        browser.get("/shared/alice." + "0" * 64)

    assert browser.get(LINK).status_code == 429
