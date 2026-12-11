"""Fill and pay: type a one-time card into a checkout's card fields, click pay, read the outcome.
The card goes only to Chrome and only to the checkout's own site
(docs/adr/2026-10-12-card-numbers-go-from-the-server-to-the-checkout-never-to-the-model.md).
"""

import asyncio
import contextlib
import json
import re
import time
from collections.abc import Awaitable, Callable, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Any, Literal

from cloud_computer.contracts import CheckoutCard, CheckoutOutcome, Page
from cloud_computer.page_scripts import called
from cloud_computer.private_fill import LeftSite, Typing, UnloggedPage, type_in

NO_FIELDS = (
    "Atlas couldn't find the card fields on this checkout, so nothing was typed or paid: "
    "take over to pay."
)
CHANGED = (
    "The checkout changed since Atlas recorded it, so nothing was typed or paid: record it "
    "again, or take over to pay."
)
UNCHECKED = (
    "Atlas can't check this checkout for private fields (a card frame from another site, say), "
    "so nothing was typed or paid: take over to pay."
)
LEFT_SITE = (
    "The checkout moved to another site, so nothing more was typed and nothing was paid: read "
    "the page again, or take over to pay."
)
_REFUSED_CARD = (
    "The checkout wouldn't take the card in its {field} field, so nothing was paid: take over "
    "to pay."
)
_UNKNOWN = (
    "Atlas clicked pay, but the site didn't say whether the payment went through: check the "
    "page before paying again."
)
_ECHOED = (
    "Atlas clicked pay, but the page shows the card's number, so Atlas won't read it: take over "
    "to see how it went."
)
_SETTLED_SECONDS = 2.0
_POLL_SECONDS = 0.25
# The browser's maxLength for a field without a limit.
_ANY_LENGTH = -1
_FIELD_NAMES = {
    "number": "card number",
    "exp": "expiry",
    "exp_month": "expiry month",
    "exp_year": "expiry year",
    "cvc": "security code",
    "name": "name on card",
}


_IN_PAGE = ("private_fill.js", "checkout.js")
_FIND = called("findCard", *_IN_PAGE)
_CHOOSE = called("choose", *_IN_PAGE)
_OUTCOME = called("outcome", *_IN_PAGE)
_PRESENT = called("cardPresent", *_IN_PAGE)
_CLEAR = called("clearCard", *_IN_PAGE)


type Outcome = Literal["confirmed", "declined", "unknown", "take_over"]


@dataclass(frozen=True)
class _Field:
    """A card field `_FIND` marked: a list to choose from, or a text field taking at most
    `longest` characters."""

    kind: Literal["list", "text"]
    longest: int = _ANY_LENGTH


async def pay(
    card: CheckoutCard,
    *,
    chrome: UnloggedPage,
    hushed: AbstractContextManager[None],
    click: Callable[[], Awaitable[None]],
    give_up_after: float,
    approach: Callable[[], Awaitable[None]] | None = None,
) -> CheckoutOutcome:
    """Type `card` into the checkout's card fields in `chrome` inside `hushed`, then `click` pay and
    wait up to `give_up_after` seconds for the site's word. Take over, nothing paid, when the fields
    can't take the card; no field Atlas filled holds any of the card when this returns or raises."""
    with hushed:
        async with chrome.child_frames() as frames:
            touched: list[UnloggedPage] = [chrome]
            try:
                try:
                    refused, number_frame = await _typed_card(card, chrome, frames, touched)
                    if refused is None and approach is not None:
                        await approach()
                        await chrome.evaluate("() => ''")
                except LeftSite:
                    return CheckoutOutcome(outcome="take_over", detail=LEFT_SITE)
                if refused is not None:
                    return CheckoutOutcome(outcome="take_over", detail=refused)
                try:
                    await click()
                except Exception:  # noqa: BLE001 - the click may have landed before it failed
                    return CheckoutOutcome(outcome="unknown", detail=_UNKNOWN)
                watch = number_frame.anywhere() if number_frame is not chrome else None
                outcome, detail = await _outcome(chrome.anywhere(), give_up_after, watch)
                last4 = card.number.get_secret_value()[-4:]
                if outcome == "confirmed":
                    detail = f"Paid with the card ending {last4}: the site confirmed the order."
                if _shows_number(detail, card):
                    detail = _ECHOED
                return CheckoutOutcome(outcome=outcome, detail=detail)
            finally:
                with contextlib.suppress(Exception):
                    async with asyncio.timeout(5):
                        for frame in touched:
                            with contextlib.suppress(Exception):
                                await frame.evaluate(_CLEAR, card.number.get_secret_value())


def shown(
    paid: CheckoutOutcome, page: Page, jpeg: str | None, card: CheckoutCard
) -> CheckoutOutcome:
    """`paid` with the page afterwards and its picture (`jpeg`); with neither, in plain words, if
    any of it shows the card's number."""
    answer = paid.model_copy(update={"page": page, "picture": jpeg})
    if _shows_number(answer.model_dump_json(), card):
        return CheckoutOutcome(outcome=paid.outcome, detail=_ECHOED)
    return answer


def _shows_number(text: str, card: CheckoutCard) -> bool:
    return re.search("[ -]?".join(card.number.get_secret_value()), text) is not None


def _split_expiry(found: dict[str, tuple[UnloggedPage, _Field]]) -> bool:
    return {"exp_month", "exp_year"} <= found.keys()


async def _find_in_frame(frame: UnloggedPage, billing: str, *, required: bool) -> dict[str, Any]:
    try:
        raw = await frame.evaluate(_FIND, billing)
    except LeftSite:
        raise
    except Exception:
        if required:
            raise
        return {}
    return json.loads(raw or "{}")


async def _find_card_fields(
    chrome: UnloggedPage,
    frames: Sequence[UnloggedPage],
    billing: str,
    touched: list[UnloggedPage],
) -> dict[str, tuple[UnloggedPage, _Field]]:
    found: dict[str, tuple[UnloggedPage, _Field]] = {}
    for frame in (chrome, *frames):
        marked = await _find_in_frame(frame, billing, required=frame is chrome)
        if not marked:
            continue
        if frame not in touched:
            touched.append(frame)
        for role, each in marked.items():
            if role not in found or found[role][1].longest == 0:
                found[role] = (frame, _Field(**each))
    return found


async def _typed_card(
    card: CheckoutCard,
    chrome: UnloggedPage,
    frames: Sequence[UnloggedPage],
    touched: list[UnloggedPage],
) -> tuple[str | None, UnloggedPage]:
    billing = "yes" if card.billing_address else ""
    found = await _find_card_fields(chrome, frames, billing, touched)
    if "number" not in found or not ({"exp"} <= found.keys() or _split_expiry(found)):
        return NO_FIELDS, chrome
    number_frame = found["number"][0]
    for role, (frame, field) in found.items():
        if field.kind == "list":
            if await frame.evaluate(_CHOOSE, role, json.dumps(_options(card, role))) != "yes":
                return _refused_card(role), number_frame
            continue
        typed, how, held = _typing(card, role, field.longest)
        if not typed:
            continue
        if not await type_in(frame, Typing(role, typed, how, tuple(held))):
            return _refused_card(role), number_frame
    return None, number_frame


def _refused_card(role: str) -> str:
    field = _FIELD_NAMES.get(role, role.removeprefix("billing_").replace("_", " "))
    return _REFUSED_CARD.format(field=field)


def _typing(
    card: CheckoutCard, role: str, longest: int
) -> tuple[str, Literal["digits", "exact"], list[str]]:
    month, year = f"{card.expiry_month:02d}", str(card.expiry_year)
    match role:
        case "number" | "cvc":
            secret = (card.number if role == "number" else card.cvc).get_secret_value()
            return secret, "digits", [secret]
        case "exp":
            return f"{month}/{year[2:]}", "digits", [month + year[2:], month + year]
        case "exp_month":
            return month, "digits", [month, str(card.expiry_month)]
        case "exp_year":
            typed = year[2:] if 0 < longest <= 2 else year
            return typed, "digits", [typed]
        case "name":
            return card.name, "exact", [card.name]
        case _:
            address = card.billing_address
            words = str(getattr(address, role.removeprefix("billing_"), "")) if address else ""
            return words, "exact", [words]


def _options(card: CheckoutCard, role: str) -> list[str]:
    month, year = card.expiry_month, card.expiry_year
    if role == "exp_month":
        name = _MONTHS[month - 1]
        return [str(month), f"{month:02d}", name, name[:3], f"{month:02d} - {name}"]
    if role == "exp_year":
        return [str(year), f"{year % 100:02d}"]
    return [_typing(card, role, _ANY_LENGTH)[0]]


async def _outcome(
    chrome: UnloggedPage,
    give_up_after: float,
    number_frame: UnloggedPage | None = None,
) -> tuple[Outcome, str]:
    deadline = time.monotonic() + give_up_after
    settled_at: float | None = None
    while time.monotonic() < deadline:
        await asyncio.sleep(_POLL_SECONDS)
        try:
            async with asyncio.timeout(2):
                state = json.loads(await chrome.evaluate(_OUTCOME))
        except Exception:  # noqa: BLE001 - a page between documents answers nothing yet
            continue
        present = bool(state["present"])
        if not present and number_frame is not None:
            with contextlib.suppress(Exception):
                async with asyncio.timeout(1):
                    present = await number_frame.evaluate(_PRESENT) == "yes"
        if state["error"]:
            return "declined", str(state["error"])
        if state["confirmed"] and not present:
            return "confirmed", ""
        if not present and state["loaded"]:
            settled_at = settled_at or time.monotonic()
            if time.monotonic() - settled_at > _SETTLED_SECONDS:
                break
        else:
            settled_at = None
    return "unknown", _UNKNOWN


_MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
