"""The pages an invite link opens, made to be read on a phone
(docs/adr/2026-11-25-an-invite-link-gives-a-free-week-that-starts-in-the-app.md).

`GET /invite/<code>` says who invited the visitor and offers Continue with Google or Microsoft; a
browser already signed in goes straight on. `GET /invite/<code>/show` is the invite's phone page,
for the user who owns it: the invite link's QR code filling the screen for a guest to scan, and
its places left, saved to the phone's home screen as "My Atlas invite" (its manifest beside it,
the Atlas mark at `/invite/icon.png` its icon). It needs no sign-in: its address carries the code,
which anyone holding can already join through. `GET /invite/<code>/join` (signed in) takes the
visitor's place on the invite and says what's next: the Mac app's download, with the free week
starting when they first sign in there. `POST /invite/start` (from the website alone) starts the
week for a guest who will use Atlas in the browser instead, and opens Atlas there. Someone who has
a Plan goes to the Plan's page; someone not new (who joined or had a Plan before, under an Account
since deleted) is told the free week is for people new to Atlas; a guest with a Plan (their week
started, or one got some other way) goes to Atlas, or to the Plan's page once it has ended. An
invite with every place taken says so, offering Atlas to a signed-in visitor and a sign-in to
anyone else.
"""

import html
import re
from collections.abc import Callable, Sequence

from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse, Response
from starlette.types import Receive, Scope, Send

from atlas import sign_in_return
from atlas.gateway import brand, browser, downloads, pages, qr, sign_in
from atlas.gateway.accounts import Account, Accounts
from atlas.gateway.invites import Invite
from atlas.gateway.plans import MANAGE
from atlas.gateway.settings import Settings

START = "/invite/start"
ICON = "/invite/icon.png"
_LINK = re.compile(r"/invite/([A-Za-z0-9_-]{6,32})(/join|/show|/manifest\.webmanifest)?")
# What the phone page is called once saved to a home screen.
PHONE_PAGE_NAME = "My Atlas invite"
_PHONES = ("iPhone", "iPad", "Android")


def link(public_url: str, code: str) -> str:
    """The invite link people are given."""
    return f"{public_url}/invite/{code}"


def _join_path(code: str) -> str:
    return f"/invite/{code}/join"


def phone_page(public_url: str, code: str) -> str:
    """The invite's phone page, for the user to open on their phone and save to its home screen;
    its QR code is the invite link, never this address."""
    return f"{link(public_url, code)}/show"


def handles(scope: Scope) -> bool:
    if scope["type"] != "http":
        return False
    if scope["method"] == "POST":
        return scope["path"] == START
    path = scope["path"]
    return scope["method"] == "GET" and (path == ICON or bool(_LINK.fullmatch(path)))


class InvitePages:
    def __init__(
        self,
        accounts: Accounts,
        providers: Callable[[], Sequence[str]],
        settings: Callable[[], Settings],
    ) -> None:
        """`providers` names the sign-ins set up here; `settings` says where the Mac app is
        downloaded and how many users' Atlases the server holds."""
        self._accounts = accounts
        self._providers = providers
        self._settings = settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> int:
        response = self._respond(scope, Request(scope, receive))
        response.headers.setdefault("Cache-Control", "no-store")
        await response(scope, receive, send)
        return response.status_code

    def _respond(self, scope: Scope, request: Request) -> Response:
        public_url = sign_in_return.public_url(Headers(scope=scope))
        if public_url is None:
            return Response(status_code=404)
        if scope["path"] == ICON:
            return Response(
                brand.icon_png(), media_type="image/png", headers={"Cache-Control": "max-age=86400"}
            )
        account = self._signed_in(scope)
        if scope["path"] == START:
            return self._respond_start(scope, public_url, account)
        return self._respond_link(scope, request, public_url, account)

    def _respond_start(self, scope: Scope, public_url: str, account: Account | None) -> Response:
        if not browser.same_site(scope, public_url):
            return Response(status_code=403)
        if account is not None:
            self._accounts.invites.start(account.id, self._settings().most_reps)
        # Atlas itself: it shows its Free plan setting up and opens once built (or, on a full
        # server, sends the guest to the Plan's page and its waiting list).
        return RedirectResponse("/", status_code=303)

    def _respond_link(
        self, scope: Scope, request: Request, public_url: str, account: Account | None
    ) -> Response:
        found = _LINK.fullmatch(scope["path"])
        assert found is not None
        invite = self._accounts.invites.found(found[1])
        if invite is None:
            return pages.page(
                "Invite not found",
                "<h1>This invite link isn't one Atlas made</h1>"
                "<p>Ask whoever sent it to share it again.</p>",
                404,
            )
        if found[2] == "/show":
            return self._phone_page(invite, public_url)
        if found[2] == "/manifest.webmanifest":
            return _manifest(invite)
        if account is None:
            return self._welcome(invite, signed_in=False)
        if not found[2]:
            return RedirectResponse(_join_path(invite.code), status_code=303)
        return self._join(invite, account, request.headers.get("user-agent", ""), public_url)

    def _signed_in(self, scope: Scope) -> Account | None:
        key = browser.website_key(scope)
        device = self._accounts.device_for(key) if key else None
        if device is None or device.kind != "website":
            return None
        return self._accounts.account(device.account)

    def _welcome(self, invite: Invite, *, signed_in: bool) -> Response:
        who = html.escape(self._inviter(invite), quote=False)
        if self._accounts.invites.places_left(invite) <= 0:
            onward = (
                "<a class='button' href='/'>Open Atlas</a>"
                if signed_in
                else "<a class='button' href='/sign-in'>Sign in to Atlas</a>"
            )
            return pages.page(
                "Invite used up",
                f"<h1>Every place on {who}'s invite is taken</h1>"
                f"<p>Ask them for another, or start Atlas yourself.</p>{onward}",
            )
        buttons = sign_in.buttons(self._providers(), _join_path(invite.code))
        return pages.page(
            "You're invited",
            "<div class='centered'>"
            f"<h1>{who} invited you to Atlas</h1>"
            "<p>Atlas works through your mail, calendar and apps for you, and tells you what"
            " it did. It's free for a week, with no card.</p>"
            f"{buttons}"
            "<p class='small'>Your week starts when you first open Atlas on your Mac, not"
            " now. By continuing you agree to the"
            " <a href='https://esoteria.ai/terms.html'>Terms</a> and the"
            " <a href='https://esoteria.ai/privacy.html'>Privacy policy</a>.</p></div>",
        )

    def _join(self, invite: Invite, account: Account, user_agent: str, public_url: str) -> Response:
        outcome = self._accounts.invites.join(invite.code, account.id)
        if outcome == "own":
            left = self._accounts.invites.places_left(invite)
            return pages.page(
                "Your invite link",
                "<h1>This is your own invite link</h1>"
                "<p>Show this code to scan, or share the link: each guest gets Atlas free for a"
                f" week. {_places(left)} left.</p>"
                f"{qr.svg(link(public_url, invite.code))}"
                f"<p class='notice'>{html.escape(link(public_url, invite.code))}</p>",
            )
        if outcome == "has-plan":
            return RedirectResponse(MANAGE, status_code=303)
        if outcome == "not-new":
            return pages.page(
                "Not a new account",
                "<h1>The free week is for people new to Atlas</h1>"
                "<p>This account has used Atlas before, so an invite can't give it another free"
                " week.</p>"
                f"<a class='button' href='{MANAGE}'>Start your Atlas</a>",
            )
        if outcome != "joined":
            return self._welcome(invite, signed_in=True)
        if self._accounts.plans.of(account.id) is not None:
            # A guest with a Plan, their week's or one got some other way: nothing to start.
            ok = self._accounts.plans.standing(account).state in ("ok", "setting-up")
            return RedirectResponse("/" if ok else MANAGE, status_code=303)
        return pages.page("You're in", self._next(account, user_agent, public_url))

    def _next(self, account: Account, user_agent: str, public_url: str) -> str:
        """What a guest does now, by the computer they're reading this on."""
        who = html.escape(account.email or "you", quote=False)
        where = html.escape(f"{public_url.removeprefix('https://')}{downloads.PATH}", quote=False)
        published = self._settings().downloads
        opening = (
            "<h1>You're in</h1><p>Your free week starts when you first open Atlas on your Mac"
            " and sign in.</p>"
        )
        in_browser = (
            f"<form method='post' action='{START}'><button class='link' type='submit'>"
            "No Mac? Start your week in this browser instead</button></form>"
        )
        if any(phone in user_agent for phone in _PHONES):
            return (
                f"{opening}<p class='notice'>On your Mac, open <b>{where}</b>. We're emailing"
                f" that link to {who} too.</p>"
                "<p class='small'>Then open Atlas and sign in with the same account.</p>"
            )
        if published is None or "Macintosh" not in user_agent:
            return (
                f"{opening}<p>On a Mac, open <b>{where}</b>, then sign in with the same"
                " account.</p>"
                f"<form method='post' action='{START}'><button class='button' type='submit'>"
                "Start my week in this browser</button></form>"
                f"<p class='small'>Signed in as {who}.</p>"
            )
        return (
            f"{opening}<a class='button' href='{html.escape(downloads.mac_app(published))}'"
            " download>Download for Mac</a>"
            "<p class='small'>Open it, drag Atlas to Applications, then sign in with the same"
            f" account ({who}).</p><div class='small'>{in_browser}</div>"
        )

    def _phone_page(self, invite: Invite, public_url: str) -> Response:
        """The invite link's QR filling a phone's screen, or, with every place taken, that."""
        head = (
            f"<link rel='apple-touch-icon' href='{ICON}'>\n"
            f"<link rel='icon' type='image/png' href='{ICON}'>\n"
            f"<link rel='manifest' href='/invite/{invite.code}/manifest.webmanifest'>\n"
            "<meta name='theme-color' media='(prefers-color-scheme: light)' content='#f3f2f4'>\n"
            "<meta name='theme-color' media='(prefers-color-scheme: dark)' content='#121117'>"
        )
        left = self._accounts.invites.places_left(invite)
        if left <= 0:
            body = (
                "<h1>Every place on your invite is taken</h1>"
                "<p>Everyone it had room for has joined, so there's nothing left to scan.</p>"
            )
        else:
            body = (
                f"{qr.svg(link(public_url, invite.code))}"
                "<h1>Scan to get Atlas free for a week</h1>"
                f"<p class='small'>{_places(left)} left</p>"
            )
        return pages.home_screen_page(PHONE_PAGE_NAME, head, body)

    def _inviter(self, invite: Invite) -> str:
        account = self._accounts.account(invite.account)
        if account is None:
            return "A friend"
        return account.name or account.email or "A friend"


def _manifest(invite: Invite) -> Response:
    """What an Android phone saves the phone page as: its name, icon, and opening on its own."""
    return JSONResponse(
        {
            "name": PHONE_PAGE_NAME,
            "short_name": "Atlas invite",
            "start_url": f"/invite/{invite.code}/show",
            "scope": f"/invite/{invite.code}/",
            "display": "standalone",
            "background_color": "#f3f2f4",
            "theme_color": "#f3f2f4",
            "icons": [{"src": ICON, "sizes": "512x512", "type": "image/png"}],
        },
        media_type="application/manifest+json",
    )


def _places(left: int) -> str:
    return "1 place" if left == 1 else f"{left} places"
