"""The Account's own invite link as the app reads it from the gateway: the link, its places left,
and who has joined through it, with whether each one's free week has started."""

import pytest

from atlas.api.contracts.invite import InviteView
from atlas.gateway.invites import PLACES
from tests.gateway.servers import Server, account_id, bearer

CADDY = {"X-Forwarded-Host": "atlas.esoteria.ai", "X-Forwarded-Proto": "https"}


@pytest.fixture
def mac_key(server: Server) -> str:
    accounts = server.accounts()
    accounts.set_profile_token("alice", "alice-token")
    _, key = accounts.add_device(account_id(accounts, "alice"), "desktop", "Priya's MacBook")
    return key


def invite_of(server: Server, key: str) -> InviteView:
    answer = server.gateway().get("/account/invite", headers={**bearer(key), **CADDY})
    assert answer.status_code == 200, answer.text
    return InviteView.model_validate(answer.json())


def test_the_first_ask_makes_the_link_with_every_place_left(server: Server, mac_key: str) -> None:
    view = invite_of(server, mac_key)

    invite = server.accounts().invites.of(account_id(server.accounts(), "alice"))
    assert view.link == f"https://atlas.esoteria.ai/invite/{invite.code}"
    assert (view.places, view.places_left, view.guests) == (PLACES, PLACES, [])
    assert invite_of(server, mac_key).link == view.link


def test_a_guest_shows_as_joined_then_with_their_week_started(server: Server, mac_key: str) -> None:
    accounts = server.accounts()
    code = accounts.invites.of(account_id(accounts, "alice")).code
    dana = accounts.make_account("dana@acme.com")
    accounts.record_sign_in(dana.id, "google", "dana-subject", "Dana Reyes")
    server.wall[0] = 1_800_000_000
    assert accounts.invites.join(code, dana.id) == "joined"

    joined = invite_of(server, mac_key)

    assert joined.places_left == PLACES - 1
    assert [(g.name, g.email, g.joined_at, g.started_at) for g in joined.guests] == [
        ("Dana Reyes", "dana@acme.com", 1_800_000_000, None)
    ]

    server.wall[0] += 3600
    assert accounts.invites.start(dana.id, server.most_reps)

    assert invite_of(server, mac_key).guests[0].started_at == 1_800_003_600


def test_another_accounts_guests_never_show(server: Server, mac_key: str) -> None:
    accounts = server.accounts()
    accounts.set_profile_token("bob", "bob-token")
    bobs = accounts.invites.of(account_id(accounts, "bob")).code
    dana = accounts.make_account("dana@acme.com")
    accounts.invites.join(bobs, dana.id)

    assert invite_of(server, mac_key).guests == []


def test_with_no_address_to_put_in_the_link_there_is_none(server: Server, mac_key: str) -> None:
    answer = server.gateway().get("/account/invite", headers=bearer(mac_key))

    assert answer.status_code == 404


def test_no_key_gets_no_invite(server: Server) -> None:
    assert server.gateway().get("/account/invite", headers=CADDY).status_code == 401


def test_the_view_names_the_invites_phone_page(server: Server, mac_key: str) -> None:
    view = invite_of(server, mac_key)

    assert view.phone_page == f"{view.link}/show"


def test_asking_to_email_the_phone_page_records_one_ask(server: Server, mac_key: str) -> None:
    gateway = server.gateway()
    alice = account_id(server.accounts(), "alice")
    server.accounts().set_email(alice, "alice@acme.com")

    asked = gateway.post("/account/invite/email", headers={**bearer(mac_key), **CADDY})
    again = gateway.post("/account/invite/email", headers={**bearer(mac_key), **CADDY})

    assert (asked.status_code, again.status_code) == (202, 202)
    assert [ask.account for ask in server.accounts().invites.emails_asked()] == [alice]


def test_no_key_asks_for_no_email(server: Server) -> None:
    assert server.gateway().post("/account/invite/email", headers=CADDY).status_code == 401


def test_an_account_with_no_email_is_told_so(server: Server, mac_key: str) -> None:
    answer = server.gateway().post("/account/invite/email", headers={**bearer(mac_key), **CADDY})

    assert answer.status_code == 409
    assert answer.json() == {"error": "Your account has no email address to send it to."}
    assert server.accounts().invites.emails_asked() == []
