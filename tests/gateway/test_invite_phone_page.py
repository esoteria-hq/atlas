"""The user's invite on their phone (`/invite/<code>/show`): the invite link's QR code filling the
screen for a guest to scan, with no sign-in, saved to the phone's home screen as "My Atlas
invite"; and the same QR on the user's own link page."""

import io
import json

from PIL import Image

from atlas.gateway import qr
from tests.fakes.fake_openid import google
from tests.gateway.servers import WEBSITE, Server
from tests.gateway.test_invite_pages import guest_browser, invite_of
from tests.gateway.test_sign_in import sign_in


def guest_qr(code: str) -> str:
    return qr.svg(f"{WEBSITE}/invite/{code}")


def test_the_phone_page_shows_the_guests_link_as_a_qr_with_no_sign_in(server: Server) -> None:
    code = invite_of(server)

    page = server.website().get(f"/invite/{code}/show")

    assert page.status_code == 200
    assert guest_qr(code) in page.text
    assert qr.svg(f"{WEBSITE}/invite/{code}/show") not in page.text
    assert "Scan to get Atlas free for a week" in page.text
    assert "10 places left" in page.text
    assert page.headers["Cache-Control"] == "no-store"


def test_the_phone_page_saves_to_a_home_screen_as_my_atlas_invite(server: Server) -> None:
    code = invite_of(server)

    page = server.website().get(f"/invite/{code}/show").text

    assert "<title>My Atlas invite</title>" in page
    assert "<meta name='apple-mobile-web-app-title' content='My Atlas invite'>" in page
    assert "<meta name='apple-mobile-web-app-capable' content='yes'>" in page
    assert "<meta name='mobile-web-app-capable' content='yes'>" in page
    assert "<link rel='apple-touch-icon' href='/invite/icon.png'>" in page
    assert f"<link rel='manifest' href='/invite/{code}/manifest.webmanifest'>" in page
    assert "maximum-scale=1, user-scalable=no" in page


def test_its_manifest_opens_the_phone_page_on_its_own(server: Server) -> None:
    code = invite_of(server)

    answer = server.website().get(f"/invite/{code}/manifest.webmanifest")

    assert answer.headers["content-type"].startswith("application/manifest+json")
    manifest = json.loads(answer.text)
    assert manifest["name"] == "My Atlas invite"
    assert manifest["start_url"] == f"/invite/{code}/show"
    assert manifest["display"] == "standalone"
    assert [icon["src"] for icon in manifest["icons"]] == ["/invite/icon.png"]


def test_the_home_screen_icon_is_an_opaque_square_of_the_atlas_mark(server: Server) -> None:
    answer = server.website().get("/invite/icon.png")

    assert answer.status_code == 200
    assert answer.headers["content-type"] == "image/png"
    icon = Image.open(io.BytesIO(answer.content))
    assert icon.size == (512, 512)
    assert icon.mode == "RGB"
    assert len(icon.getcolors(maxcolors=512 * 512) or []) > 2


def test_with_every_place_taken_the_phone_page_says_so_and_shows_no_qr(server: Server) -> None:
    code = invite_of(server, places=1)
    guest_browser(server, code).get(f"/invite/{code}/join")

    page = server.website().get(f"/invite/{code}/show").text

    assert "Every place on your invite is taken" in page
    assert "Everyone it had room for has joined, so there's nothing left to scan." in page
    assert "<svg" not in page.replace("<svg class='mark'", "")


def test_a_phone_page_for_a_code_atlas_never_made_is_not_found(server: Server) -> None:
    assert server.website().get("/invite/nosuchcode/show").status_code == 404
    assert server.website().get("/invite/nosuchcode/manifest.webmanifest").status_code == 404


def test_the_users_own_link_page_shows_its_qr(server: Server) -> None:
    code = invite_of(server)
    server.issuers.who = google("rowan@example.com", sub="rowan-subject")
    browser = server.website()
    sign_in(browser, server)

    page = browser.get(f"/invite/{code}/join").text

    assert "This is your own invite link" in page
    assert guest_qr(code) in page
