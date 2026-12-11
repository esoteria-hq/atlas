"""The Plan's pages, where a signed-in browser starts, restarts and manages its Plan
(docs/adr/2026-10-17-the-gateway-checks-plans-and-a-builder-makes-profiles.md).

`GET /plan` shows the one page the Account's standing calls for: Start your Atlas (each Plan on
offer at the price Stripe says: the full Plan, Atlas's AI included, and the Own-key plan where
`own_key_price` is set; and Not you? to sign out), Atlas at capacity, Setting up your Atlas (one
page from Stripe confirming the payment to the Atlas built, as ticks, reading itself again), Your
plan (saying which Plan; on an invited guest's Free week, also each Plan to start now in its
place, as they need once its Model allowance is used up), or Your plan ended (restarting either).
Back from paying (`?paid=1`) a ready Atlas opens at once (`/`), and the Mac app's own visit
(`?from=app`, carried through Checkout) ends on Payment received, back to the app, where setting
up shows. `POST /plan/start` (from the website alone) opens Stripe Checkout for the Plan its form
names (`runs_on`; the full Plan when it names none), unless that is the Own-key plan and it isn't
offered here, when it says so, or the server is full, when the Account joins the waiting list
instead and nobody is charged, or the Account's Plan is already good, when it goes back to the
Plan's page and nothing is charged again. A Free plan that ends is paid over (`plans.paid_over`):
the paid Plan takes its place once Stripe says so (`stripe_events`), on the key that Plan runs on.
Card, invoices and cancelling are Atlas's Settings › Billing (`/#billing`), where an old tab's
`POST /plan/manage` goes too. `POST /plan/delete`, the Account's email typed to confirm, cancels
any subscription now, signs every Device out and has the builder delete the Account, its Atlas and
its data. On Your plan ended an invited guest is asked one question, why they didn't keep Atlas
(`POST /plan/why`), kept for Esoteria in the Accounts store until they answer. A browser not
signed in signs in first and comes back. The desktop app and the website
send people here. An invited guest with no Plan whose free week hasn't started goes to their
invite's page, which shows how to start the week, before any price or waiting list: only their
asking for the week puts them on it (`atlas.gateway.invite_pages`); asked with `?delete=1`, they
get the delete form instead. Atlas at capacity has Delete my account too, and `?delete=1` on a
full server reaches its form without joining the waiting list. A Free plan's Setting up page has
no payment to tick.
"""

import html
import logging
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from urllib.parse import urlencode

from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.responses import RedirectResponse, Response
from starlette.types import Receive, Scope, Send

from atlas import sign_in_return
from atlas.bearer import RunsOn
from atlas.gateway import browser, pages
from atlas.gateway.accounts import Account, Accounts, normal_email
from atlas.gateway.billing import BACK, ShownPrice
from atlas.gateway.invites import Guest, on_free_week
from atlas.gateway.plans import MANAGE, Standing, good, paid_over
from atlas.gateway.sign_in import SIGN_OUT
from atlas.gateway.stripe import StripeError
from atlas.gateway.stripe_events import Billing

START = f"{MANAGE}/start"
# Where the Plan's page once opened Stripe's portal; an old tab's post now goes to Billing.
PORTAL = f"{MANAGE}/manage"
BILLING = BACK
DELETE = f"{MANAGE}/delete"
# A guest whose free week ended says why they didn't keep Atlas.
WHY = f"{MANAGE}/why"
WHY_ASKED = "What would have made Atlas worth paying for?"
_WHY_CHARS = 2000
# The box's 2,000 characters form-encoded at their largest: 4 UTF-8 bytes each, 3 bytes per byte
# as %XX, with room for the field's name.
_WHY_BYTES = 24 * 1024
_WHY_TOO_LONG = "Your answer was too long to send. Shorten it and send it again."
# The Plan's page as the Mac app opens it to pay: once paid, it sends the user back to the app.
FROM_APP = f"{MANAGE}?from=app"
_FORM_BYTES = 2048
# How long after Checkout comes back the page waits for Stripe's event before saying so.
CONFIRMING_FOR = 300.0
# Stripe's subscription statuses with nothing left to cancel.
_ENDED = frozenset({"canceled", "incomplete_expired", "refunded", "ended"})
# What each Plan gives beside what every Plan does, and its button on Start your Atlas.
_OFFERS: dict[RunsOn, tuple[str, str]] = {
    "atlas-key": ("Atlas's AI included", "Continue to payment"),
    "own-key": (
        "Bring your own AI key: OpenAI, Anthropic (Claude) or OpenRouter. You add it in Atlas,"
        " under Settings › Model.",
        "Continue with your own AI key",
    ),
}

log = logging.getLogger("atlas.gateway")


def handles(scope: Scope) -> bool:
    if scope["type"] != "http":
        return False
    path, method = scope["path"], scope["method"]
    return (path, method) in (
        (MANAGE, "GET"),
        (START, "POST"),
        (PORTAL, "POST"),
        (DELETE, "POST"),
        (WHY, "POST"),
    )


@dataclass(frozen=True)
class _PageQuery:
    paid: bool
    from_app: bool
    deleting: bool
    told: bool
    too_long: bool


class PlanPages:
    def __init__(
        self,
        accounts: Accounts,
        billing: Billing,
        shown_prices: Mapping[RunsOn, ShownPrice],
        now: Callable[[], float],
        signed_out: Callable[[str], None],
    ) -> None:
        """`shown_prices` reads each Plan's price; `signed_out` is told each Device signed out
        here, so its open sockets close."""
        self._accounts = accounts
        self._billing = billing
        self._shown_prices = shown_prices
        self._now = now
        self._signed_out = signed_out

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> int:
        response = await self._respond(scope, Request(scope, receive))
        await response(scope, receive, send)
        return response.status_code

    async def _respond(self, scope: Scope, request: Request) -> Response:
        public_url = sign_in_return.public_url(Headers(scope=scope))
        account = self._signed_in(scope)
        if public_url is None:
            return Response(status_code=404)
        if account is None:
            # Back here after signing in, the ask kept (`?from=app`: paying from the Mac app).
            query = request.url.query
            after = urlencode({"next": f"{MANAGE}?{query}"}) if query else f"next={MANAGE}"
            return RedirectResponse(f"/sign-in?{after}", status_code=303)
        if scope["method"] == "POST":
            return await self._respond_post(scope, request, account, public_url)
        return await self._page(
            account,
            _PageQuery(
                paid="paid" in request.query_params,
                from_app=request.query_params.get("from") == "app",
                deleting="delete" in request.query_params,
                told="told" in request.query_params,
                too_long="too_long" in request.query_params,
            ),
        )

    async def _respond_post(
        self, scope: Scope, request: Request, account: Account, public_url: str
    ) -> Response:
        if not browser.same_site(scope, public_url):
            return Response(status_code=403)
        path = scope["path"]
        if path == START:
            asked = await pages.form(request, _FORM_BYTES) or {}
            runs_on: RunsOn = "own-key" if asked.get("runs_on") == ["own-key"] else "atlas-key"
            return await self._start(
                account, public_url, runs_on, from_app=asked.get("from") == ["app"]
            )
        if path == PORTAL:
            return RedirectResponse(BILLING, status_code=303)
        if path == DELETE:
            return await self._delete(account, await pages.form(request, _FORM_BYTES) or {})
        return self._why(account, await pages.form(request, _WHY_BYTES))

    def _signed_in(self, scope: Scope) -> Account | None:
        key = browser.website_key(scope)
        device = self._accounts.device_for(key) if key else None
        if device is None or device.kind != "website":
            return None
        return self._accounts.account(device.account)

    async def _start(
        self, account: Account, public_url: str, runs_on: RunsOn, *, from_app: bool
    ) -> Response:
        before = self._accounts.plans.of(account.id)
        if good(before, self._now()) and not paid_over(before):
            # Paying again would only start a second subscription (two tabs, the app and the site);
            # a guest's Free week is paid over, the payment taking its place.
            return RedirectResponse(FROM_APP if from_app else MANAGE, status_code=303)
        stripe, settings = self._billing.stripe, self._billing.settings()
        if stripe is None or settings.price is None or not account.email:
            return _page("Can't start", "<p>Paying for Atlas isn't set up on this server yet.</p>")
        price = settings.price_of(runs_on)
        if price is None:
            return _page(
                "Can't start", "<p>The plan on your own AI key isn't offered here.</p>", 400
            )
        if self._full(account):
            self._accounts.jobs.wait(account.id)
            return RedirectResponse(MANAGE, status_code=303)
        try:
            url = await stripe.checkout(
                price=price,
                account=account.id,
                email=account.email,
                customer=before.customer if before else None,
                back=public_url + (FROM_APP if from_app else MANAGE),
            )
        except StripeError as refused:
            log.warning("Stripe Checkout for %s refused: %s", account.id, refused)
            return _page("Can't start", "<p>Stripe couldn't start the payment. Try again.</p>", 502)
        return RedirectResponse(url, status_code=303)

    async def _delete(self, account: Account, form: dict[str, list[str]]) -> Response:
        typed = normal_email(form.get("email", [""])[0])
        if not account.email or typed != account.email:
            return _page(
                "Not deleted",
                "<p>That isn't the email you sign in with, so nothing was deleted.</p>"
                f"<a class='button' href='{MANAGE}?delete=1'>Back</a>",
                400,
            )
        plan = self._accounts.plans.of(account.id)
        if plan is not None and plan.subscription and plan.status not in _ENDED:
            if self._billing.stripe is None:
                return _page("Not deleted", "<p>Your plan can't be cancelled here. Try again.</p>")
            try:
                await self._billing.stripe.cancel(plan.subscription)
            except StripeError as refused:
                log.warning("cancelling %s's subscription refused: %s", account.id, refused)
                return _page(
                    "Not deleted", "<p>Stripe couldn't cancel your plan. Try again.</p>", 502
                )
        self._accounts.plans.end_now(account.id)
        for device in self._accounts.devices(account.id):
            self._accounts.sign_out(account.id, device.id)
            self._signed_out(device.id)
        self._accounts.jobs.queue(account.id, "forget")
        signed_out = (
            "Your plan is cancelled and you're signed out everywhere."
            if plan is not None
            else "You're signed out everywhere."
        )
        gone = (
            "Your Atlas, its data and its cloud computer are deleted within a few minutes."
            if account.profile is not None
            else "Your account is deleted within a few minutes."
        )
        response = _page(
            "Account deleted", f"<h1>Your account is being deleted</h1><p>{signed_out} {gone}</p>"
        )
        response.delete_cookie(browser.KEY_COOKIE, secure=True, httponly=True, samesite="lax")
        return response

    def _full(self, account: Account) -> bool:
        """Whether starting a Plan would need a place the server hasn't got. A Locked Account
        restarting has its Atlas on the server already, and comes back whatever the room."""
        held = self._accounts.jobs.reps_held()
        return account.profile is None and held >= self._billing.settings().most_reps

    async def _page(self, account: Account, query: _PageQuery) -> Response:
        standing = self._accounts.plans.standing(account)
        plan = standing.plan
        if query.paid and query.from_app and standing.state in ("ok", "setting-up"):
            return _back_to_the_app(paid=True)
        guest = self._accounts.invites.guest(account.id)
        if standing.state == "ok":
            return await self._ok_page(account, standing, guest, query)
        if standing.state == "setting-up":
            if query.from_app:
                return _back_to_the_app(paid=False)
            free = plan is not None and plan.kind == "free"
            return _waiting(confirmed=True, from_app=query.from_app, free=free)
        if standing.state == "locked":
            return await self._ended(account, standing, told=query.told, too_long=query.too_long)
        return await self._unbuilt_page(account, standing, guest, query)

    async def _ok_page(
        self,
        account: Account,
        standing: Standing,
        guest: Guest | None,
        query: _PageQuery,
    ) -> Response:
        plan = standing.plan
        # An invited guest's Free week offers each Plan, from the app too (its Start a plan).
        offering = not query.paid and guest is not None and on_free_week(guest, plan)
        offers = await self._pay_over(from_app=query.from_app) if offering else ""
        if query.from_app and not offers:
            return _back_to_the_app(paid=False)
        if query.paid:
            return RedirectResponse("/", status_code=303)
        return _yours(account, standing, offers)

    async def _unbuilt_page(
        self,
        account: Account,
        standing: Standing,
        guest: Guest | None,
        query: _PageQuery,
    ) -> Response:
        plan = standing.plan
        paid, from_app, deleting = query.paid, query.from_app, query.deleting
        delete_form = _delete_form(
            account, has_plan=good(plan, self._now()), guest=guest is not None
        )
        if standing.state == "full":
            return _full_page(account, delete_form)
        if plan is None and guest is not None and guest.started_at is None and not paid:
            # An invited guest whose free week hasn't started: how to start it, not the price,
            # and never the waiting list, which only their asking for the week puts them on.
            # Settings › Account's Delete my account still reaches its form.
            join = f"/invite/{guest.invite}/join"
            if deleting:
                return _page(
                    "Delete your account",
                    "<h1>Delete your account</h1><p>Your free week hasn't started."
                    f" <a href='{join}'>Start it instead</a>.</p>{delete_form}",
                )
            return RedirectResponse(join, status_code=303)
        # Settings › Account's Delete my account reaches its form without joining the waiting list.
        if standing.state == "no-plan" and self._full(account) and not deleting:
            self._accounts.jobs.wait(account.id)
            return _full_page(account, delete_form)
        if paid and (plan is None or self._now() - plan.started_at < CONFIRMING_FOR):
            return _waiting(confirmed=False, from_app=from_app)
        return await self._start_page(
            account,
            refunded=plan is not None and plan.status == "refunded",
            from_app=from_app,
            delete=delete_form if deleting else "",
        )

    async def _offered(self) -> dict[RunsOn, str]:
        """Each Plan on offer here and its price, the full Plan first; a Plan whose price isn't
        set or Stripe hasn't told is left out, never shown at a price Stripe didn't say."""
        offered: dict[RunsOn, str] = {}
        for runs_on, shown_price in self._shown_prices.items():
            price = await shown_price()
            if price is not None:
                offered[runs_on] = price
        return offered

    async def _pay_over(self, *, from_app: bool) -> str:
        """The buttons that pay for each Plan on offer in place of a guest's Free week, at Stripe's
        price, paying from the app (`from_app`) ending on Payment received, back to the app."""
        return "".join(
            _start_form(runs_on, f"{_PAY_OVER[runs_on]}{_at(price)}", from_app=from_app)
            for runs_on, price in (await self._offered()).items()
        )

    async def _start_page(
        self, account: Account, *, refunded: bool, from_app: bool, delete: str
    ) -> Response:
        offered = await self._offered()
        if "atlas-key" not in offered:
            return _page(
                "Start your Atlas", "<p>Paying for Atlas isn't set up on this server yet.</p>"
            )
        told = (
            "<p class='notice'>We couldn't set up your Atlas last time, and refunded your payment"
            " in full. You can try again.</p>"
            if refunded
            else ""
        )
        offers = "".join(
            f"<p class='price'>{html.escape(price)}</p><p>{_OFFERS[runs_on][0]}</p>"
            + _start_form(runs_on, _OFFERS[runs_on][1], from_app=from_app)
            for runs_on, price in offered.items()
        )
        return _page(
            "Start your Atlas",
            f"<h1>Start your Atlas</h1>{told}"
            "<ul><li>Your own private Atlas, working through your mail, calendar and apps</li>"
            "<li>In your browser and the Mac app</li>"
            "<li>Nothing goes out unless you ask or your rules allow it</li></ul>"
            f"{offers}"
            "<p class='small'>Paid monthly by card through Stripe; cancel any time in Settings.</p>"
            # A div, not a p: a form inside a p closes the p, putting Not you? on a line of its own.
            f"<div class='small'>Signed in as {html.escape(account.email or 'you', quote=False)} · "
            f"<form class='inline' method='post' action='{SIGN_OUT}'>"
            "<button class='link' type='submit'>Not you?</button></form></div>"
            # Settings › Account's Delete my account comes here with ?delete=1.
            f"{delete}",
        )

    def _why(self, account: Account, form: dict[str, list[str]] | None) -> Response:
        """A guest's answer to why they didn't keep Atlas, kept for Esoteria; a blank one keeps
        nothing, and one too big to read is sent back saying so."""
        if form is None:
            return RedirectResponse(f"{MANAGE}?too_long=1", status_code=303)
        words = " ".join(form.get("why", [""])[0].split())
        if not words or not self._asked_why(account):
            return RedirectResponse(MANAGE, status_code=303)
        self._accounts.feedback.why_not(account.id, words[:_WHY_CHARS])
        return RedirectResponse(f"{MANAGE}?told=1", status_code=303)

    def _asked_why(self, account: Account) -> bool:
        """Whether the question is the Account's to answer: an invited guest who never paid,
        whose Plan has ended."""
        standing = self._accounts.plans.standing(account)
        never_paid = standing.plan is None or standing.plan.kind != "paid"
        guest = self._accounts.invites.guest(account.id)
        return guest is not None and never_paid and standing.state == "locked"

    async def _ended(
        self, account: Account, standing: Standing, *, told: bool, too_long: bool
    ) -> Response:
        offered = await self._offered()
        kept = _day(standing.kept_until)
        ended = f" on {_day(standing.ended_at)}" if standing.ended_at else ""
        restart = "".join(
            _start_form(runs_on, f"{_RESTART[runs_on]}{_at(price)}", from_app=False)
            for runs_on, price in offered.items()
        )
        return _page(
            "Your plan ended",
            f"<h1>Your plan ended{ended}</h1>"
            f"<p>Atlas is paused. Your data is kept until {kept}; restart your plan before then"
            " and everything is as you left it.</p>"
            f"{restart}{self._why_form(account, told=told, too_long=too_long)}"
            f"<p class='small'>{_signed_in_as(account)}</p>{_delete_form(account)}",
        )

    def _why_form(self, account: Account, *, told: bool, too_long: bool) -> str:
        """One question for a guest whose free week ended unpaid, until they answer it."""
        if told:
            return "<p class='notice'>Thanks for telling us. We read every answer.</p>"
        if not self._asked_why(account) or self._accounts.feedback.answered_why_not(account.id):
            return ""
        notice = f"<p class='notice'>{_WHY_TOO_LONG}</p>" if too_long else ""
        return (
            f"{notice}<form method='post' action='{WHY}'>"
            f"<label for='why'>{WHY_ASKED}</label>"
            f"<textarea id='why' name='why' rows='3' maxlength='{_WHY_CHARS}' required></textarea>"
            "<button class='button' type='submit'>Tell us</button></form>"
        )


def _yours(account: Account, standing: Standing, offers: str = "") -> Response:
    """Your plan; `offers`, on an invited guest's Free week, the forms that pay for a Plan in its
    place."""
    plan = standing.plan
    assert plan is not None
    if plan.kind == "free":
        held = f"Free until {_day(plan.until)}." if plan.until else "Free, from Esoteria."
    elif plan.runs_on == "own-key":
        held = "Paid, on your own AI key. " + (
            f"It renews on {_day(plan.until)}."
            if plan.renews
            else f"It's paid until {_day(plan.until)}, and cancelled, so it won't renew."
        )
    else:
        held = (
            f"Paid. It renews on {_day(plan.until)}."
            if plan.renews
            else f"Paid until {_day(plan.until)}. It's cancelled, so it won't renew."
        )
    failed = (
        "<p class='notice'>Your last payment didn't go through. Update your card within a few"
        " days to keep Atlas working.</p>"
        if standing.payment_failed
        else ""
    )
    billing = (
        f"<a class='button' href='{BILLING}'>Card, invoices and cancelling</a>"
        if plan.kind == "paid"
        else ""
    )
    return _page(
        "Your plan",
        f"<h1>Your plan</h1>{failed}<p>{held}</p>"
        f"<a class='button' href='/'>Open Atlas</a>{billing}{offers}"
        f"<p class='small'>{_signed_in_as(account)} Card, invoices and cancelling are in Atlas,"
        f" under Settings › Billing.</p>{_delete_form(account)}",
    )


def _delete_form(account: Account, *, has_plan: bool = True, guest: bool = False) -> str:
    """Delete my account, at the foot of the Plan's pages; with no Plan, nothing to cancel, and
    for an invited guest, no second free week from their invite."""
    if not account.email:
        return ""
    if has_plan:
        said = (
            "This cancels your plan now, with no refund, and deletes your Atlas, its data and its"
            " cloud computer for good."
        )
    elif guest:
        said = "This deletes your account for good, and its invite can't give it a free week again."
    else:
        said = "This deletes your account for good."
    return (
        "<details><summary class='small'>Delete my account</summary>"
        f"<p class='small'>{said}</p>"
        f"<form method='post' action='{DELETE}'>"
        "<label for='email'>Type the email you sign in with</label>"
        "<input id='email' name='email' type='email' autocomplete='off' required>"
        "<button class='button' type='submit'>Delete my account</button></form></details>"
    )


_FROM_APP_FIELD = "<input type='hidden' name='from' value='app'>"
_PAY_OVER: dict[RunsOn, str] = {
    "atlas-key": "Start your plan now",
    "own-key": "Start on your own AI key now",
}
_RESTART: dict[RunsOn, str] = {
    "atlas-key": "Restart your plan",
    "own-key": "Restart on your own AI key",
}


def _start_form(runs_on: RunsOn, button: str, *, from_app: bool) -> str:
    """A button that starts the Plan running on `runs_on`."""
    return (
        f"<form method='post' action='{START}'>{_FROM_APP_FIELD if from_app else ''}"
        f"<input type='hidden' name='runs_on' value='{runs_on}'>"
        f"<button class='button' type='submit'>{button}</button></form>"
    )


def _waiting(*, confirmed: bool, from_app: bool, free: bool = False) -> Response:
    """The one page between paying and Atlas: Stripe confirming the payment, then the Atlas being
    built, as ticks; it reads itself again until Atlas is ready (paid from the Mac app, until the
    payment is confirmed, when the user is sent back to the app). A Free plan has no payment to
    tick."""
    if free:
        paid = ""
    elif confirmed:
        paid = "<li class='done'>Payment received</li>"
    else:
        paid = "<li class='now'>Confirming your payment</li>"
    building = "now" if confirmed else "next"
    said = (
        "Once your payment is confirmed, head back to the Atlas app."
        if from_app
        else "About a minute. Atlas opens by itself when it's ready."
    )
    return _page(
        "Setting up your Atlas",
        f"<h1>Setting up your Atlas</h1><p>{said}</p><ol class='ticks'>{paid}"
        f"<li class='{building}'>Setting up your private Atlas</li>"
        "<li class='next'>Ready</li></ol>",
        refresh=3,
    )


def _back_to_the_app(*, paid: bool) -> Response:
    """Paid from the Mac app, or signed in from it with a Plan already: what's left happens
    there."""
    title, said = (
        (
            "Payment received",
            "Head back to the Atlas app to finish. It's already setting up your Atlas.",
        )
        if paid
        else ("You're signed in", "Head back to the Atlas app. It opens by itself.")
    )
    return _page(
        title, f"<h1>{title}</h1><p>{said}</p><p class='small'>You can close this tab.</p>"
    )


def _full_page(account: Account, delete: str) -> Response:
    who = html.escape(account.email or "you", quote=False)
    return _page(
        "Atlas is at capacity",
        "<h1>Atlas is at capacity</h1>"
        f"<p>There's no room for another Atlas right now. We'll email {who} as soon as there is;"
        f" nothing has been charged.</p>{delete}",
    )


def _page(title: str, body: str, status: int = 200, *, refresh: int | None = None) -> Response:
    response = pages.page(title, body + (_LOCAL_DAYS if "data-day" in body else ""), status)
    if refresh is not None:
        response.headers["Refresh"] = str(refresh)
    response.headers["Cache-Control"] = "no-store"
    return response


def _signed_in_as(account: Account) -> str:
    return f"Signed in as {html.escape(account.email or 'you', quote=False)}."


def _at(price: str | None) -> str:
    return f": {html.escape(price, quote=False)}" if price else ""


def _day(at: float | None) -> str:
    """The day of the moment `at`, as the browser prints it on its own clock (`_LOCAL_DAYS`), as
    the app prints the user's day; the UTC day
    without script. A renewal at 01:00 UTC is the evening before in New York."""
    if at is None:
        return "-"
    moment = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(at))
    return (
        f"<time datetime='{moment}' data-day>{time.strftime('%-d %B %Y', time.gmtime(at))}</time>"
    )


# Each day `_day` wrote, printed on the browser's clock in the same words ("19 November 2026").
_LOCAL_DAYS = (
    "<script>for (const day of document.querySelectorAll('time[data-day]')) {"
    " const at = new Date(day.dateTime); if (!isNaN(at)) day.textContent ="
    " at.toLocaleDateString('en-GB', {day: 'numeric', month: 'long', year: 'numeric'}); }"
    "</script>"
)
