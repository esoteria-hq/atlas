"""`RequestCardPurchase`, chat and a routine's run: buying something with the user's Ramp Agent Card
or a card in their Link wallet, once Atlas has filled a checkout on its cloud computer up to the
payment step (`.scratch/finance-connections/spec.md`, Buying). Pay with lists the cards the user
could pay with: the Ramp Agent Card first (one for each fund it pays from) when Ramp is connected,
then Link's cards, the default first; `pay_with` picks one, else the first pays.

It records the checkout (the page, the pay button's number and the cloud computer's evidence
digest of it, the task whose browser holds it) and refuses a purchase over the card's limits (the
Ramp fund's, Link's) before anyone is asked. With Link it then makes Link's spend request at once
(keyed by the new purchase card's id) and proposes the purchase card (`finance.buy`,
`approvals.purchases`): "Waiting for you in Link"; nothing is paid until the rep taps Allow in Link,
after which the engine pays without the model (`approvals.link_purchases`). Ramp asks nobody, so
a Ramp purchase card waits for the rep's Pay, which pays (`approvals.ramp_purchases`). It
returns at once. The model never sees a card number: it is told a Link card's brand and last four
digits, or the Ramp fund paying.
"""

import json
import uuid
from dataclasses import dataclass
from typing import cast
from urllib.parse import urlsplit

import httpx

from atlas.approvals import approvals, purchases, ramp_purchases
from atlas.approvals.purchases import LINK, RAMP
from atlas.connections import link_spend
from atlas.connections.reach import Reach
from atlas.integrations import link, money
from atlas.integrations.cloud_computer import CloudComputerError
from atlas.integrations.cloud_computer_config import browser_configured
from atlas.integrations.errors import ProviderError
from atlas.store import purchases as purchase_store
from atlas.store.connections import PROVIDER_NAMES
from atlas.store.jobs import set_due_now
from atlas.tools.arguments import text
from atlas.tools.call_targets import NO_ACCOUNT_YET
from atlas.tools.cloud_computer_asks import NO_CLOUD_COMPUTER, STOPPED, Stopped, ask_cloud_computer
from atlas.tools.finance import Refused, account_name, connected, described_accounts, named
from atlas.tools.proposed_cards import ProposedCard, proposes
from atlas.tools.registry import Account, Effects, JsonObject, ToolContext, register, tool_error

_REF = "The pay button's number on the page, the N in [N]."


@dataclass(frozen=True)
class _Card:
    """One card the rep could pay with: who pays, through which account, as Pay with lists it,
    what `pay_with` may call it, and what the purchase card keeps of it."""

    provider: str
    reach: Reach
    label: str
    names: frozenset[str]
    shown: JsonObject
    # The Ramp fund the Agent Card pays from; None for a Link card.
    fund: JsonObject | None = None


async def finance_buy(args: JsonObject, context: ToolContext) -> str:
    try:
        payers = _payers(context, text(args, "account"))
        asked = _asked(args)
    except Refused as refused:
        return tool_error(str(refused))
    if context.cloud_computer is None:
        return tool_error(NO_CLOUD_COMPUTER)
    try:
        cards, me = await _pay_with(payers)
    except Refused as refused:
        return tool_error(str(refused))
    pay_with = text(args, "pay_with")
    card = _chosen(cards, pay_with)
    if card is None:
        return tool_error(_no_card(cards, pay_with, payers))
    from atlas.tools.permission_gate import payment_permission

    checked = payment_permission(card.reach.connection.id, context)
    if isinstance(checked, str):
        return tool_error(checked, category="switched_off")
    context = checked
    amount = cast(JsonObject, asked["amount"])
    over = (
        ramp_purchases.over_limit(card.fund, amount)
        if card.fund is not None
        else purchases.over_limit(me, amount)
    )
    if over is not None:
        return tool_error(over)
    try:
        checkout = await _checkout(context, cast(int, asked.pop("pay_button")))
    except Stopped:
        return tool_error(STOPPED)
    except CloudComputerError as error:
        return tool_error(f"Atlas couldn't read the pay button on the page: {error}")
    card_id = uuid.uuid4().hex
    payload: JsonObject = {
        "provider": card.provider,
        "app": PROVIDER_NAMES[card.provider],
        **asked,
        "card": card.shown,
        "pay_with": [each.label for each in cards],
        "checkout": checkout,
        "test": card.provider == LINK and link.test_mode(),
    }
    if card.provider == LINK:
        try:
            made = await _spend_request(card.reach, payload, card_id)
        except ProviderError as error:
            return tool_error(f"{error} Nothing was asked of the user in Link.")
        except httpx.HTTPError:
            return tool_error("Link didn't answer, so nothing was asked of the user in Link.")
        payload |= {"spend_request": made.id, "link_status": made.status}
    proposed = approvals.propose(
        context.database,
        session_id=context.session_id,
        tool_call_id=context.tool_call_id,
        reach=card.reach,
        account=account_name(card.reach),
        kind="finance.buy",
        payload=payload,
        summary=purchases.summary(payload),
        now=context.clock().timestamp(),
        card_id=card_id,
    )
    if card.provider == LINK:
        set_due_now(context.database, purchase_store.JOB, now=context.clock().timestamp())
    message = f"Proposed: “{proposed.summary}”. {_waits(card)}{_others(cards, card)}"
    return proposes(
        ProposedCard(proposed.id),
        json.dumps({"approval_id": proposed.id, "message": message}, ensure_ascii=False),
    )


def _waits(card: _Card) -> str:
    """What the model is told the purchase waits for, and that it never presses pay itself."""
    yourself = (
        " checkout and presses the pay button itself: don't click it, and don't say it's bought."
    )
    if card.provider == RAMP:
        return (
            "The purchase waits for the user's Pay on its card, and nothing is charged before."
            " Once the user approves, Atlas gets a one-time card from the user's"
            f" {card.label}, fills it into the" + yourself
        )
    return (
        "Link asked the user to Allow or Deny it on the user's phone; the purchase waits for the"
        " user's Allow in Link, and nothing is charged before. Once the user allows it, Atlas fills"
        f" the {card.shown['brand']} card ending {card.shown['last4']} into the" + yourself
    )


def _others(cards: list[_Card], card: _Card) -> str:
    others = [each.label for each in cards if each is not card]
    if not others:
        return ""
    return f" The user could pay with {', '.join(others)} instead: ask again with pay_with."


def _payers(context: ToolContext, account: str | None) -> dict[str, Reach]:
    """The rep's Ramp and Link accounts Atlas could pay through (the one `account` names, where
    it names one). Raises Refused when there is none, or several at one app and none named."""
    found: dict[str, Reach] = {}
    refusals: list[str] = []
    for provider in (RAMP, LINK):
        try:
            reaches = connected(context, provider)
        except Refused as refused:
            refusals.append(str(refused))
            continue
        try:
            reaches = named(reaches, account)
        except Refused:
            continue
        if len(reaches) > 1:
            name = PROVIDER_NAMES[provider]
            raise Refused(f"Say which {name} account. Connected: {described_accounts(reaches)}.")
        found[provider] = reaches[0]
    if found:
        return found
    if account:
        raise Refused(f"{account} isn't a connected Ramp or Link account.")
    raise Refused(
        "Atlas pays with the user's Ramp Agent Card or Link wallet. " + " ".join(refusals)
    )


async def _pay_with(payers: dict[str, Reach]) -> tuple[list[_Card], JsonObject]:
    """Every card the rep could pay with, the Ramp Agent Card first, and Link's limits (`me`,
    empty without Link). Raises Refused when an app can't be read."""
    cards: list[_Card] = []
    me: JsonObject = {}
    if (reach := payers.get(RAMP)) is not None:
        answer = await _read(reach, "agent_card_funds")
        cards += [
            _Card(
                RAMP,
                reach,
                ramp_purchases.label(fund),
                frozenset(ramp_purchases.names(fund)),
                ramp_purchases.card_shown(fund),
                fund,
            )
            for fund in ramp_purchases.funds(answer)
        ]
    if (reach := payers.get(LINK)) is not None:
        me = await _read(reach, "me")
        for each in purchases.link_cards(await _read(reach, "payment_methods_list")):
            shown = purchases.card_shown(each)
            words = f"{shown['brand']} ending {shown['last4']}"
            names = purchases.card_names(each) | {"link", words.lower()}
            cards.append(_Card(LINK, reach, words, frozenset(names), shown))
    return cards, me


async def _read(reach: Reach, action: str) -> JsonObject:
    name = PROVIDER_NAMES[reach.connection.provider]
    try:
        return await reach.finance().read(reach, action, {})
    except ProviderError as error:
        raise Refused(
            f"Atlas couldn't read your {name} cards: {error} Nothing was asked."
        ) from None
    except httpx.HTTPError:
        raise Refused(f"{name} didn't answer, so nothing was asked.") from None


def _chosen(cards: list[_Card], pay_with: str | None) -> _Card | None:
    """The card `pay_with` names, else the first; None when none is, or there is none."""
    if not pay_with:
        return cards[0] if cards else None
    wanted = " ".join(pay_with.lower().replace("ending", " ").split())
    return next((card for card in cards if wanted in card.names), None)


def _no_card(cards: list[_Card], pay_with: str | None, payers: dict[str, Reach]) -> str:
    if not cards:
        where = " or ".join(
            "a Ramp fund an Agent Card pays from" if provider == RAMP else "a card in Link"
            for provider in payers
        )
        return f"The user has nothing to pay with until the user adds {where}. Nothing was asked."
    listed = ", ".join(card.label for card in cards)
    return (
        f"Nothing the user can pay with is {pay_with}. Pay with: {listed}; name one (a Link card"
        " by its last four digits, a Ramp fund by its name). Nothing was asked."
    )


def _asked(args: JsonObject) -> JsonObject:
    """The purchase as the model asked it, checked: item, merchant, its site and country, the
    amount as money, the lines and the pay button's number. Raises Refused saying what is
    wrong."""
    item, merchant, site = text(args, "item"), text(args, "merchant"), text(args, "merchant_url")
    if not item or not merchant:
        raise Refused("Say what is bought (`item`) and from whom (`merchant`).")
    parts = urlsplit(site or "")
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise Refused("`merchant_url` is the merchant's web address, such as https://saastr.com.")
    currency = (text(args, "currency") or "USD").upper()
    if len(currency) != 3 or not currency.isalpha():
        raise Refused("`currency` is a three-letter code, such as USD or CAD.")
    try:
        amount = money.from_major(str(args.get("amount")), currency)
    except ArithmeticError:
        raise Refused("`amount` is the checkout's total, such as 1299.00.") from None
    if amount["amount_minor"] <= 0:
        raise Refused("`amount` is the checkout's total, more than nothing.")
    country = (text(args, "merchant_country") or "US").upper()
    if len(country) != 2 or not country.isalpha():
        raise Refused("`merchant_country` is a two-letter code, such as US or CA.")
    ref = args.get("pay_button")
    if not isinstance(ref, int) or isinstance(ref, bool):
        raise Refused(f"Give `pay_button`: {_REF}")
    try:
        lines = purchases.line_items(args.get("line_items"), item, amount)
    except ValueError as wrong:
        raise Refused(str(wrong)) from None
    return {
        "item": item,
        "merchant": merchant,
        "merchant_url": site,
        "merchant_country": country,
        "amount": amount,
        "line_items": lines,
        "pay_button": ref,
    }


async def _checkout(context: ToolContext, pay_button: int) -> JsonObject:
    """The checkout as Atlas records it: the page, the pay button's number and the cloud
    computer's evidence digest of it, checked again before it is pressed, and the task whose
    browser holds the page. Raises CloudComputerError, Stopped."""
    evidence = await ask_cloud_computer(
        context, lambda computer, asker: computer.action_evidence(asker, pay_button)
    )
    seen = evidence.get("context")
    page = cast(JsonObject, seen) if isinstance(seen, dict) else {}
    task = context.task
    return {
        "url": str(page.get("url") or ""),
        "title": str(page.get("title") or ""),
        "button": str(page.get("label") or ""),
        "pay_button": pay_button,
        "evidence": str(evidence["digest"]),
        "task_id": task.id if task else None,
        "epoch": task.epoch if task else None,
    }


async def _spend_request(
    reach: Reach, payload: JsonObject, card_id: str
) -> link_spend.SpendRequest:
    """Link's spend request for the purchase, keyed by the card's id, so asking again after Link
    didn't answer makes none twice."""
    asked = purchases.spend_ask(payload, test=bool(payload["test"]))
    try:
        return await link_spend.create(reach, asked, once=card_id)
    except httpx.HTTPError:
        return await link_spend.create(reach, asked, once=card_id)


register(
    "RequestCardPurchase",
    {
        "description": (
            "Buy something with the user's Ramp Agent Card or a card in their Link wallet, once"
            " you have filled the checkout on your cloud computer up to the payment step"
            " (everything but the card). Give the pay button's number; never type a card"
            " yourself. The Ramp Agent Card pays unless pay_with names another card. With Ramp"
            " the purchase card waits for the user's Pay; with Link, Link asks the user to"
            " Allow or Deny it on their phone and the card waits for that. Once they say yes,"
            " Atlas types a one-time card into the checkout and presses pay itself. Tell the user"
            " what it waits for; never say it's bought. A purchase over the card's limit is"
            " refused before they're asked. Returns the purchase card's approval_id and what it"
            " waits for. Not for an invoice, refund or other change in a finance app"
            " (ProposeFinanceChange)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "item": {"type": "string", "description": "What is bought, in a few words."},
                "amount": {
                    "type": "string",
                    "description": "The checkout's total, as the page shows it: 1299.00.",
                },
                "currency": {"type": "string", "description": "USD unless the page says CAD."},
                "merchant": {"type": "string", "description": "Who sells it."},
                "merchant_url": {"type": "string", "description": "The merchant's web address."},
                "merchant_country": {
                    "type": "string",
                    "description": "The merchant's country, two letters: US unless the site says.",
                },
                "line_items": {
                    "type": "array",
                    "description": "The checkout's lines, when it has several.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"},
                            "quantity": {"type": "integer"},
                            "unit_amount": {"type": "string", "description": "Such as 49.99."},
                        },
                        "required": ["name"],
                    },
                },
                "pay_with": {
                    "type": "string",
                    "description": (
                        'Which card: "Ramp" or a Ramp fund\'s name for the Ramp Agent Card, or'
                        " a Link card's last four digits or nickname. Default: the Ramp Agent"
                        " Card when Ramp is connected, else the user's default Link card."
                    ),
                },
                "pay_button": {"type": "integer", "description": _REF},
                "account": {
                    "type": "string",
                    "description": (
                        "The Ramp or Link account's address, when the user connected several."
                    ),
                },
            },
            "required": ["item", "amount", "merchant", "merchant_url", "pay_button"],
        },
    },
    finance_buy,
    check_fn=browser_configured,
    needs=Account("finance"),
    namespace="finance",
    step=("prepare", "a purchase for your approval"),
    effects=Effects(makes_card=True, always_asks=True),
    row=("Buy and pay", "spends"),
    # It chooses its paying account after reading payment methods, and checks that account then.
    target=NO_ACCOUNT_YET,
)
