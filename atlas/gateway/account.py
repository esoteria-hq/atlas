"""The user's Account as the gateway answers it, reaching no profile and needing no Plan: who signs
in, the Devices signed in, signing them out, the Plan and its billing, and its invite link
(`atlas/api/contracts/account.py`, `plan.py`, `billing.py` and `invite.py` are the wire's shapes).

`GET /account`; `GET /account/plan`; `GET /account/invite` (the invite link, made at the first ask,
its phone page, its places left and its guests; 404 with no Account, or no address of this server
to put in it); `POST /account/invite/email` (the phone page asked for by email: 202 once the
builder has the ask, 409 for an Account with no email);
`GET /account/billing` (the card and invoices Stripe holds); `POST /account/billing/stripe`
(`{"to": "card" | "invoices" | "cancel" | "renew"}`: Stripe's customer portal at that step, as
`{"url"}`; 409 for a Plan not paid through Stripe, 413 for a body past 256 bytes); `POST
/account/billing/cancel` (`{"reason"?}`: the Plan cancelled at the end of the period paid for) and
`POST /account/billing/keep` (that undone), each answering `{"renews", "until"}` (409, 413 and 502
as above); `POST /account/billing/card/start` (a SetupIntent for Stripe's card box, as
`{"client_secret", "publishable_key"}`; 409 with no publishable key) and `POST
/account/billing/card` (`{"setup_intent"}`: its card made the Plan's, as `{"card"}`; 403 for
another customer's); `POST /account/sign-out` (the Device asking), `POST
/account/sign-out-others` (every Device but the one asking) and `POST
/account/devices/<id>/sign-out`. A website Device's requests reach here only from the website
itself (`atlas.gateway.browser`).
"""

import json
import logging
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import cast

from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import Receive, Scope, Send

from atlas import sign_in_return
from atlas.bearer import RunsOn
from atlas.gateway import billing, downloads, invite_pages, plans
from atlas.gateway.accounts import Account, Accounts, Device
from atlas.gateway.billing import ShownPrice
from atlas.gateway.stripe import StripeError
from atlas.gateway.stripe_events import Billing

PATH = "/account"
PLAN = f"{PATH}/plan"
INVITE = f"{PATH}/invite"
INVITE_EMAIL = f"{INVITE}/email"
BILLING = f"{PATH}/billing"
STRIPE = f"{BILLING}/stripe"
CANCEL = f"{BILLING}/cancel"
KEEP = f"{BILLING}/keep"
CARD = f"{BILLING}/card"
CARD_START = f"{CARD}/start"
_BILLING_POSTS = (STRIPE, CANCEL, KEEP, CARD, CARD_START)
_ASK_BYTES = 256

log = logging.getLogger("atlas.gateway")
_SETUP_INTENT = re.compile(r"seti_[A-Za-z0-9]+")
_ONE = re.compile(r"/account/devices/(dev_[0-9a-f]{16})/sign-out")


def handles(scope: Scope) -> bool:
    if scope["type"] != "http" or not scope["path"].startswith(PATH):
        return False
    path, method = scope["path"], scope["method"]
    if method == "GET":
        return path in (PATH, PLAN, BILLING, INVITE)
    return method == "POST" and (
        path in (f"{PATH}/sign-out", f"{PATH}/sign-out-others", INVITE_EMAIL, *_BILLING_POSTS)
        or bool(_ONE.fullmatch(path))
    )


@dataclass(frozen=True)
class AccountContext:
    """The gateway collaborators and caller identity for one `/account` request."""

    accounts: Accounts
    account: Account | None
    asking: Device | None
    shared_key: bool
    signed_out: Callable[[str], None]
    shown_prices: Mapping[RunsOn, ShownPrice]
    paying: Billing


async def answer(
    scope: Scope,
    receive: Receive,
    send: Send,
    context: AccountContext,
) -> int:
    """`context.account`: None for a profile's shared key that no Account has; `context.asking`:
    the Device the request came from, None for the shared key; `context.signed_out` is told each
    Device signed out, so its open sockets close; `context.shown_prices` reads each Plan's price,
    and `context.paying` is Esoteria's Stripe."""
    accounts, account, asking, shared_key, signed_out, shown_prices, paying = (
        context.accounts,
        context.account,
        context.asking,
        context.shared_key,
        context.signed_out,
        context.shown_prices,
        context.paying,
    )
    path = scope["path"]
    if path == BILLING or path in _BILLING_POSTS:
        response = await _billing(scope, receive, accounts, account, paying)
        await response(scope, receive, send)
        return response.status_code
    if path in (INVITE, INVITE_EMAIL):
        response = _invite(scope, accounts, account)
        await response(scope, receive, send)
        return response.status_code
    if path == PLAN:
        standing = (
            accounts.plans.standing(account)
            if account
            else plans.Standing("ok", None, None, payment_failed=False)
        )
        runs_on = standing.plan.runs_on if standing.plan else "atlas-key"
        shown = plans.view(standing, await shown_prices[runs_on](), can_pay=billing.can_pay(paying))
        await JSONResponse(shown)(scope, receive, send)
        return 200
    devices = accounts.devices(account.id) if account else []
    if scope["method"] == "GET":
        body: dict[str, object] = {
            "email": account.email if account else None,
            "signed_in_with": account.issuer if account else None,
            "devices": [
                {
                    "id": device.id,
                    "kind": device.kind,
                    "label": device.label,
                    "signed_in_at": device.created_at,
                    "last_seen": device.last_seen_at,
                    "here": asking is not None and device.id == asking.id,
                }
                for device in devices
            ],
            "shared_key": shared_key,
            "mac_app": downloads.PATH if paying.settings().downloads else None,
        }
        await JSONResponse(body)(scope, receive, send)
        return 200
    ended: list[str] = []
    if account is not None and path == f"{PATH}/sign-out":
        ended = [asking.id] if asking and accounts.sign_out(account.id, asking.id) else []
    elif account is not None and path == f"{PATH}/sign-out-others":
        # Signs out every other device while keeping the asking device signed in.
        kept = asking.id if asking else ""
        ended = [d.id for d in devices if d.id != kept]
        accounts.sign_out_others(account.id, kept)
    elif account is not None:
        match = _ONE.fullmatch(path)
        device_id = match[1] if match else ""
        ended = [device_id] if accounts.sign_out(account.id, device_id) else []
    for device_id in ended:
        signed_out(device_id)
    await JSONResponse({"signed_out": len(ended)})(scope, receive, send)
    return 200


def _invite(scope: Scope, accounts: Accounts, account: Account | None) -> Response:
    public_url = sign_in_return.public_url(Headers(scope=scope))
    if account is None or public_url is None:
        return Response(status_code=404)
    invite = accounts.invites.of(account.id)
    if scope["path"] == INVITE_EMAIL:
        if not account.email:
            return JSONResponse({"error": "Your account has no email address to send it to."}, 409)
        accounts.invites.ask_to_email(account.id)
        return Response(status_code=202)
    guests: list[dict[str, object]] = []
    for guest in accounts.invites.guests_of(account.id):
        who = accounts.account(guest.account)
        guests.append(
            {
                "name": who.name if who else None,
                "email": who.email if who else None,
                "joined_at": guest.joined_at,
                "started_at": guest.started_at,
            }
        )
    body = {
        "link": invite_pages.link(public_url, invite.code),
        "phone_page": invite_pages.phone_page(public_url, invite.code),
        "places": invite.places,
        "places_left": accounts.invites.places_left(invite),
        "guests": guests,
    }
    return JSONResponse(body, headers={"Cache-Control": "no-store"})


@dataclass(frozen=True)
class _BillingTarget:
    accounts: Accounts
    account: Account | None
    plan: plans.Plan | None
    paying: Billing


async def _billing(
    scope: Scope, receive: Receive, accounts: Accounts, account: Account | None, paying: Billing
) -> Response:
    plan = accounts.plans.of(account.id) if account else None
    if scope["path"] == BILLING:
        return JSONResponse(await billing.view(paying, plan))
    parsed = await _read_json_body(scope, receive)
    if isinstance(parsed, Response):
        return parsed
    return await _billing_post(scope, parsed, _BillingTarget(accounts, account, plan, paying))


async def _read_json_body(scope: Scope, receive: Receive) -> dict[str, object] | Response:
    asked = b""
    async for chunk in Request(scope, receive).stream():
        asked += chunk
        if len(asked) > _ASK_BYTES:
            return Response(status_code=413)
    try:
        sent = json.loads(asked or b"{}")
    except ValueError:
        return Response(status_code=400)
    return cast(dict[str, object], sent) if isinstance(sent, dict) else Response(status_code=400)


async def _billing_post(
    scope: Scope,
    sent: dict[str, object],
    target: _BillingTarget,
) -> Response:
    path = scope["path"]
    if path in (CANCEL, KEEP):
        return await _renewing(target, renews=path == KEEP, reason=sent.get("reason"))
    if path == CARD_START:
        # Starting takes no SetupIntent: one sent here is a mistaken save, never a new box.
        if "setup_intent" in sent:
            return Response(status_code=400)
        return await _card(target.account, target.plan, target.paying, None)
    if path == CARD:
        setup_intent = sent.get("setup_intent")
        if not isinstance(setup_intent, str) or not _SETUP_INTENT.fullmatch(setup_intent):
            return Response(status_code=400)
        return await _card(target.account, target.plan, target.paying, setup_intent)
    return await _billing_portal(scope, sent.get("to"), target)


async def _billing_portal(
    scope: Scope,
    to: object,
    target: _BillingTarget,
) -> Response:
    public_url = sign_in_return.public_url(Headers(scope=scope))
    if public_url is None or to not in billing.STEPS:
        return Response(status_code=400)
    try:
        url = await billing.portal(target.paying, target.plan, to, public_url)
    except StripeError as refused:
        log.warning(
            "Stripe's portal for %s refused: %s",
            target.account.id if target.account else "-",
            refused,
        )
        return JSONResponse({"error": "Stripe couldn't open your billing. Try again."}, 502)
    if url is None:
        return JSONResponse({"error": "This plan isn't paid through Stripe."}, 409)
    return JSONResponse({"url": url})


async def _renewing(
    target: _BillingTarget,
    *,
    renews: bool,
    reason: object,
) -> Response:
    if reason is not None and (not isinstance(reason, str) or reason not in billing.REASONS):
        return Response(status_code=400)
    try:
        now = await billing.set_renewing(
            target.paying,
            target.accounts.plans,
            target.plan,
            renews=renews,
            reason=reason if isinstance(reason, str) else None,
        )
    except StripeError as refused:
        log.warning(
            "Stripe refused %s's plan change: %s",
            target.account.id if target.account else "-",
            refused,
        )
        return JSONResponse({"error": "Stripe couldn't change your plan. Try again."}, 502)
    if now is None:
        return JSONResponse({"error": "This plan isn't paid through Stripe."}, 409)
    return JSONResponse({"renews": now.renews, "until": now.until})


async def _card(
    account: Account | None, plan: plans.Plan | None, paying: Billing, setup_intent: str | None
) -> Response:
    """Stripe's card box started (`setup_intent` None), or the card it set up saved."""
    try:
        if setup_intent is None:
            started = await billing.start_card(paying, plan)
            if started is None:
                return JSONResponse({"error": "The card can't be changed here."}, 409)
            return JSONResponse(started)
        card = await billing.save_card(paying, plan, setup_intent)
    except billing.NotTheirs:
        return JSONResponse({"error": "That card wasn't set up for this plan."}, 403)
    except StripeError as refused:
        log.warning("Stripe refused %s's card: %s", account.id if account else "-", refused)
        return JSONResponse({"error": "Stripe couldn't save your card. Try again."}, 502)
    if card is None:
        return JSONResponse({"error": "This plan isn't paid through Stripe."}, 409)
    return JSONResponse({"card": {"brand": card.brand, "last4": card.last4}})
