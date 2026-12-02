"""Fill and pay: type a one-time card into a checkout's card fields, click pay, read the outcome.

The card is typed through the private fill's path (`private_fill.type_in`), so its number goes
only to Chrome, with the protocol's logging hushed, and only to its field on the checkout's own
site: every step until pay is clicked checks the page is still on the site it was on as payment
began, and one that left it gets nothing more typed and nothing paid
(docs/adr/2026-10-12-card-numbers-go-from-the-server-to-the-checkout-never-to-the-model.md).
Unlike a password, which stays in its field for the site's own submit, every card field Atlas
filled is emptied again once pay was clicked and before anything reads the page: the model never
submits a card, so nothing after the click needs it there. The fields are found in the page, its
open shadow roots and its same-origin frames. A checkout whose card fields live in a cross-origin
frame is left to the user without typing or paying. This module drives the page only through the
callables `browser_private_input.py` hands it.
"""

import asyncio
import contextlib
import json
import re
import time
from collections.abc import Awaitable, Callable
from contextlib import AbstractContextManager
from typing import Literal

from cloud_computer.contracts import CheckoutCard, CheckoutOutcome, Page
from cloud_computer.private_fill import FIELD_HELPERS, LeftSite, Typing, UnloggedPage, type_in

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
# How long the page has to say how it went once the card fields are gone and it has loaded.
_SETTLED_SECONDS = 2.0
_POLL_SECONDS = 0.25
# What `_FIND` answers for a list (a <select>) in place of its longest value.
_LIST = -2
_FIELD_NAMES = {
    "number": "card number",
    "exp": "expiry",
    "exp_month": "expiry month",
    "exp_year": "expiry year",
    "cvc": "security code",
    "name": "name on card",
}


# Marks each card field found with its role and answers {role: its longest value}: -2 for a list,
# -1 for any length. Billing address fields count only when empty and not a shipping address's.
_FIND = (
    "(billing) => {"
    + FIELD_HELPERS
    + """
  const all = roots(document, []);
  for (const root of all)
    for (const old of root.querySelectorAll('[data-atlas-fill]'))
      old.removeAttribute('data-atlas-fill');
  const skip = /^(hidden|submit|button|checkbox|radio|image|reset|file|password)$/i;
  const fields = [];
  for (const root of all) for (const node of root.querySelectorAll('input, select')) {
    if (node.disabled || node.readOnly || !node.getClientRects().length) continue;
    if (node.tagName === 'INPUT' && skip.test(node.type)) continue;
    fields.push(node);
  }
  const tokens = (node) => String(node.getAttribute('autocomplete') || '').toLowerCase()
    .split(/\\s+/);
  const says = (node) => [node.name, node.id, node.getAttribute('aria-label'), node.placeholder,
    ...[...(node.labels || [])].map((label) => label.textContent)].join(' ');
  const card = {
    number: (s) => /card.?(number|num|no\\b)|cardnumber|cc-?num/i.test(s),
    cvc: (s) => /cvc|cvv|cvn|csc|security.?code|card.?code|verification/i.test(s),
    exp_month: (s) => /exp/i.test(s) && /month/i.test(s),
    exp_year: (s) => /exp/i.test(s) && /year/i.test(s),
    exp: (s) => /expir|exp.?date|card.?exp|mm.{0,3}yy/i.test(s) && !/month|year/i.test(s),
    name: (s) => /name.?on.?card|card.?holder|cc-?name/i.test(s),
  };
  const autocomplete = {number: 'cc-number', cvc: 'cc-csc', exp_month: 'cc-exp-month',
    exp_year: 'cc-exp-year', exp: 'cc-exp', name: 'cc-name'};
  const address = {line1: 'address-line1', line2: 'address-line2', city: 'address-level2',
    region: 'address-level1', postal_code: 'postal-code', country: 'country'};
  const found = {};
  const claim = (role, field) => {
    field.setAttribute('data-atlas-fill', role);
    found[role] = field.tagName === 'SELECT' ? -2 : field.maxLength;
  };
  for (const [role, token] of Object.entries(autocomplete)) {
    const field = fields.find((f) => !f.hasAttribute('data-atlas-fill')
      && tokens(f).includes(token));
    if (field) claim(role, field);
  }
  for (const [role, test] of Object.entries(card)) {
    if (found[role]) continue;
    const field = fields.find((f) => !f.hasAttribute('data-atlas-fill') && test(says(f)));
    if (field) claim(role, field);
  }
  if (billing) for (const [role, token] of Object.entries(address)) {
    const field = fields.find((f) => !f.hasAttribute('data-atlas-fill')
      && tokens(f).some((t) => t === token || (token === 'country' && t === 'country-name'))
      && !tokens(f).includes('shipping') && (f.tagName === 'SELECT' || !f.value));
    if (field) claim('billing_' + role, field);
  }
  return JSON.stringify(found);
}"""
)

# Chooses the option of the list playing `role` whose value or words are one of `wanted` (JSON).
_CHOOSE = (
    "(role, wanted) => {"
    + FIELD_HELPERS
    + """
  const field = marked(role);
  if (!field) return 'no';
  const names = JSON.parse(wanted).map((name) => name.toLowerCase());
  const option = [...field.options].find((option) =>
    names.includes(option.value.trim().toLowerCase())
    || names.includes(option.text.trim().toLowerCase()));
  if (!option) return 'no';
  setValue(field, option.value);
  return 'yes';
}"""
)

# What a site says when it refuses a card, and when it took the order.
_REFUSAL = (
    "declin|fail|error|invalid|incorrect|insufficient|unable|denied|rejected|expired|"
    "not.{0,20}(processed|authori[sz]ed|accepted)"
)
_DONE = (
    "thank you|thanks for your (order|purchase)|order (is )?(confirmed|placed|complete)|"
    "order (number|#|no)|confirmation (number|#)|"
    "payment (successful|received|complete|confirmed)|purchase (complete|confirmed|successful)|"
    "receipt"
)
# How the checkout stands after pay was clicked: whether its card number field is still shown, the
# site's words of refusal, and whether it says it took the order.
_OUTCOME = (
    "() => {"
    + FIELD_HELPERS
    + """
  const refusal = new RegExp("""
    + json.dumps(_REFUSAL)
    + """, 'i');
  let error = '';
  for (const root of roots(document, []))
    for (const node of root.querySelectorAll(
        '[role=alert], [aria-live], [class*=error i], [id*=error i]')) {
      const words = (node.innerText || '').trim();
      if (!error && node.getClientRects().length && refusal.test(words))
        error = words.slice(0, 300);
    }
  const done = new RegExp("""
    + json.dumps(_DONE)
    + """, 'i');
  return JSON.stringify({
    present: Boolean(marked('number') && marked('number').getClientRects().length),
    loaded: document.readyState === 'complete',
    error,
    confirmed: done.test(document.body ? document.body.innerText : ''),
  });
}"""
)

# Empties every field Atlas filled, and any other that holds the card's number (`number`), as a
# page that moved the focus mid-typing would leave it; then forgets which fields were the card's.
_CLEAR = (
    "(number) => {"
    + FIELD_HELPERS
    + """
  for (const root of roots(document, []))
    for (const field of root.querySelectorAll('input, textarea')) {
      const card = field.hasAttribute('data-atlas-fill');
      if (field.value && (card || field.value.replace(/\\D/g, '').includes(number)))
        setValue(field, '');
      field.removeAttribute('data-atlas-fill');
    }
  for (const root of roots(document, []))
    for (const field of root.querySelectorAll('[data-atlas-fill]'))
      field.removeAttribute('data-atlas-fill');
  return 'yes';
}"""
)


type Outcome = Literal["confirmed", "declined", "unknown", "take_over"]


async def pay(
    card: CheckoutCard,
    *,
    chrome: UnloggedPage,
    hushed: AbstractContextManager[None],
    click: Callable[[], Awaitable[None]],
    give_up_after: float,
    approach: Callable[[], Awaitable[None]] | None = None,
) -> CheckoutOutcome:
    """Type `card` into the card fields of the checkout in `chrome` inside `hushed` (the page's
    `HeldFills.typing`), then `approach` pay (the pointer glides onto it), check the page is
    still on the checkout's site, `click` pay and wait up to `give_up_after` seconds for the site
    to say how it went. Take over, with nothing paid, when the fields can't be found or won't take
    the card. Whatever happens, no field Atlas filled holds any of the card when this returns or
    raises."""
    with hushed:
        try:
            try:
                refused = await _typed_card(card, chrome)
                if refused is None and approach is not None:
                    # Only a pointer move: one that fails leaves the click to go as it would.
                    with contextlib.suppress(Exception):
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
            # The site may confirm on a page of another site; reading it carries no card.
            outcome, detail = await _outcome(chrome.anywhere(), give_up_after)
            last4 = card.number.get_secret_value()[-4:]
            if outcome == "confirmed":
                detail = f"Paid with the card ending {last4}: the site confirmed the order."
            if _shows_number(detail, card):
                detail = _ECHOED
            return CheckoutOutcome(outcome=outcome, detail=detail)
        finally:
            with contextlib.suppress(Exception):
                async with asyncio.timeout(5):
                    await chrome.evaluate(_CLEAR, card.number.get_secret_value())


def shown(
    paid: CheckoutOutcome, page: Page, jpeg: str | None, card: CheckoutCard
) -> CheckoutOutcome:
    """`paid` with the page afterwards and a picture of it (`jpeg`, None when the page failed the
    strict picture check); with neither, and in plain words, if any of it shows the card's
    number (a site that echoes it back)."""
    answer = paid.model_copy(update={"page": page, "picture": jpeg})
    if _shows_number(answer.model_dump_json(), card):
        return CheckoutOutcome(outcome=paid.outcome, detail=_ECHOED)
    return answer


def _shows_number(text: str, card: CheckoutCard) -> bool:
    return re.search("[ -]?".join(card.number.get_secret_value()), text) is not None


def _split_expiry(found: dict[str, int]) -> bool:
    return {"exp_month", "exp_year"} <= found.keys()


async def _typed_card(card: CheckoutCard, chrome: UnloggedPage) -> str | None:
    """Find the card fields and fill each; why the user must pay instead (no card fields, or one
    that won't hold its value), or None once every field holds the card. LeftSite when the page
    leaves the checkout's site."""
    billing = "yes" if card.billing_address else ""
    found: dict[str, int] = json.loads(await chrome.evaluate(_FIND, billing) or "{}")
    if "number" not in found or not ({"exp"} <= found.keys() or _split_expiry(found)):
        return NO_FIELDS
    for role, longest in found.items():
        if longest == _LIST:
            if await chrome.evaluate(_CHOOSE, role, json.dumps(_options(card, role))) != "yes":
                return _refused_card(role)
            continue
        typed, how, held = _typing(card, role, longest)
        if not typed:
            continue
        if not await type_in(chrome, Typing(role, typed, how, tuple(held))):
            return _refused_card(role)
    return None


def _refused_card(role: str) -> str:
    field = _FIELD_NAMES.get(role, role.removeprefix("billing_").replace("_", " "))
    return _REFUSED_CARD.format(field=field)


def _typing(
    card: CheckoutCard, role: str, longest: int
) -> tuple[str, Literal["digits", "exact"], list[str]]:
    """What to type in the field playing `role`, how to compare what it then holds ("digits" or
    "exact"), and each value it may hold once it took the card."""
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
    """The values or words of a list's option that would choose what the card says."""
    month, year = card.expiry_month, card.expiry_year
    if role == "exp_month":
        name = _MONTHS[month - 1]
        return [str(month), f"{month:02d}", name, name[:3], f"{month:02d} - {name}"]
    if role == "exp_year":
        return [str(year), f"{year % 100:02d}"]
    return [_typing(card, role, -1)[0]]


async def _outcome(chrome: UnloggedPage, give_up_after: float) -> tuple[Outcome, str]:
    """Watch the page until it confirms, refuses, or settles without a word; unknown if the
    page says nothing within `give_up_after` seconds."""
    deadline = time.monotonic() + give_up_after
    settled_at: float | None = None
    while time.monotonic() < deadline:
        await asyncio.sleep(_POLL_SECONDS)
        try:
            async with asyncio.timeout(2):
                state = json.loads(await chrome.evaluate(_OUTCOME))
        except Exception:  # noqa: BLE001 - a page between documents answers nothing yet
            continue
        if state["error"]:
            return "declined", str(state["error"])
        if state["confirmed"] and not state["present"]:
            return "confirmed", ""
        if not state["present"] and state["loaded"]:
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
