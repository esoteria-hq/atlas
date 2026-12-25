"""`RequestCardPurchase`: buying something with the user's Ramp Agent Card or a card in their Link
wallet, once Atlas has filled a checkout up to the payment step."""

import json
import sqlite3
import uuid
from dataclasses import dataclass
from typing import Literal, cast
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, Field

from atlas.approvals import approvals, purchases, ramp_purchases
from atlas.approvals.purchases import CHECKOUT_TTL_SECONDS, LINK, RAMP, SHOP_PAY, VAULT_PROVIDERS
from atlas.connections import link_spend
from atlas.connections.reach import Reach
from atlas.integrations import link, money
from atlas.integrations.cloud_computer import CloudComputerError
from atlas.integrations.cloud_computer_config import browser_configured
from atlas.integrations.errors import ProviderError
from atlas.store import purchases as purchase_store
from atlas.store import vault
from atlas.store.connections import PROVIDER_NAMES
from atlas.store.jobs import set_due_now
from atlas.tools.arguments import text
from atlas.tools.call_targets import NO_ACCOUNT_YET
from atlas.tools.cloud_computer_asks import (
    NO_CLOUD_COMPUTER,
    STOPPED,
    Stopped,
    ask_cloud_computer,
    computer_client,
    run_asker,
)
from atlas.tools.finance import Refused, account_name, connected, described_accounts, named
from atlas.tools.proposed_cards import ProposedCard, proposes
from atlas.tools.registry import (
    Account,
    Effects,
    JsonObject,
    ToolContext,
    register,
    schema_from_model,
    tool_error,
)
from atlas.vault_entries import PaymentCardDetails

_REF = "The pay button's number on the page, the N in [N]."


class PurchaseLineItem(BaseModel):
    name: str
    quantity: int | None = None
    unit_amount: str | None = Field(default=None, description="Such as 49.99.")


class RequestCardPurchaseParams(BaseModel):
    item: str = Field(description="What is bought, in a few words.")
    amount: str = Field(description="The checkout's total, as the page shows it: 1299.00.")
    currency: str | None = Field(default=None, description="USD unless the page says CAD.")
    merchant: str = Field(description="Who sells it.")
    merchant_url: str = Field(description="The merchant's web address.")
    merchant_country: str | None = Field(
        default=None,
        description="The merchant's country, two letters: US unless the site says.",
    )
    line_items: list[PurchaseLineItem] | None = Field(
        default=None, description="The checkout's lines, when it has several."
    )
    pay_with: str | None = Field(
        default=None,
        description=(
            "Which card: \"Ramp\" or a Ramp fund's name for the Ramp Agent Card, a Link card's"
            ' last four digits or nickname, or a saved Vault payment card ("Shop Pay", brand, '
            "last four digits, or nickname). Default: Ramp when connected, else Link, else Vault."
        ),
    )
    pay_button: int = Field(description=_REF)
    account: str | None = Field(
        default=None,
        description="The Ramp or Link account's address, when the user connected several.",
    )
    ship_to: str | None = Field(
        default=None, description="Shipping destination shown on the checkout page, if any."
    )
    return_policy: str | None = Field(
        default=None, description="Merchant return policy shown on the checkout page, if any."
    )
    promo_note: str | None = Field(
        default=None, description="Applied promo code or discount summary, if any."
    )
    savings_display: str | None = Field(
        default=None, description="Verified savings shown against a regular price, if any."
    )
    gift_note: str | None = Field(
        default=None, description="Gift note or gift receipt setting shown on checkout, if any."
    )
    accepted_brands: list[str] | None = Field(
        default=None,
        description="Card brands accepted on this merchant checkout when restricted.",
    )
    buy_then_ceiling: str | None = Field(
        default=None,
        description="Price ceiling or buy-then condition from the user's request, if any.",
    )
    place_in_approvals: bool | None = Field(
        default=None,
        description="True when preparing a purchase card in Approvals outside an active chat.",
    )
    category: Literal["grow", "save", "answer"] | None = Field(
        default=None,
        description="Optional routine outcome category, such as 'save' when capturing savings.",
    )


@dataclass(frozen=True)
class _Card:
    """One funding source the user could pay with across Ramp, Link, and Vault payment cards."""

    provider: str
    wallet_id: str
    app: str
    reach: Reach | None
    account: str
    brand: str
    last4: str
    label: str
    hint: str
    names: frozenset[str]
    shown: JsonObject
    fund: JsonObject | None = None


async def finance_buy(args: JsonObject, context: ToolContext) -> str:
    try:
        payers, has_vault = _payers(context, text(args, "account"))
        asked = _asked(args)
        if prior := _unconfirmed_prior(context, asked):
            return tool_error(purchases.double_pay_blocked(prior))
        if computer_client(context) is None:
            return tool_error(NO_CLOUD_COMPUTER)
        cards, me = await _pay_with(payers, context.database, has_vault=has_vault)
    except Refused as refused:
        return tool_error(str(refused))
    pay_with = text(args, "pay_with")
    card = _chosen(cards, pay_with)
    if card is None:
        return tool_error(_no_card(cards, pay_with, payers, has_vault=has_vault))
    checked, blocked = _gated_context(card, context, me, cast(JsonObject, asked["amount"]))
    if blocked is not None or checked is None:
        return blocked or tool_error("Purchase blocked.")
    return await _propose_checked_buy(asked, cards, card, checked)


def _gated_context(
    card: _Card, context: ToolContext, me: JsonObject, amount: JsonObject
) -> tuple[ToolContext | None, str | None]:
    if card.reach is not None:
        from atlas.tools.permission_gate import payment_permission

        checked = payment_permission(card.reach.connection.id, context)
        if isinstance(checked, str):
            return None, tool_error(checked, category="switched_off")
        context = checked
    if over := _limit_problem(card, me, amount):
        return None, tool_error(over)
    return context, None


async def _propose_checked_buy(
    asked: JsonObject, cards: list[_Card], card: _Card, context: ToolContext
) -> str:
    try:
        checkout = await _checkout(context, cast(int, asked.pop("pay_button")))
    except Stopped:
        return tool_error(STOPPED)
    except CloudComputerError as error:
        return tool_error(f"Atlas couldn't read the pay button on the page: {error}")
    if prior := _unconfirmed_prior(context, asked, checkout_url=str(checkout.get("url") or "")):
        return tool_error(purchases.double_pay_blocked(prior))
    card_id = uuid.uuid4().hex
    now = context.clock().timestamp()
    payload = _build_payload(asked, cards, card, checkout, now=now)
    if card.provider == LINK:
        assert card.reach is not None
        try:
            made = await _spend_request(card.reach, payload, card_id)
        except ProviderError as error:
            return tool_error(f"{error} Nothing was asked of the user in Link.")
        except httpx.HTTPError:
            return tool_error("Link didn't answer, so nothing was asked of the user in Link.")
        payload |= {"spend_request": made.id, "link_status": made.status}
    proposed = _propose_card(context, card, payload, card_id=card_id, now=now)
    if card.provider == LINK:
        set_due_now(context.database, purchase_store.JOB, now=now)
    message = f"Proposed: “{proposed.summary}”. {_waits(card)}{_others(cards, card)}"
    return proposes(
        ProposedCard(proposed.id),
        json.dumps({"approval_id": proposed.id, "message": message}, ensure_ascii=False),
    )


def _unconfirmed_prior(
    context: ToolContext, asked: JsonObject, *, checkout_url: str = ""
) -> purchases.UnconfirmedStoreOrder | None:
    task_id = context.run_state.task.id if context.run_state.task is not None else None
    return purchases.unconfirmed_store_order(
        context.database,
        purchases.StoreOrderQuery(
            session_id=context.session_id,
            merchant=str(asked.get("merchant") or ""),
            merchant_url=str(asked.get("merchant_url") or ""),
            checkout_url=checkout_url,
            task_id=task_id,
        ),
    )


def _limit_problem(card: _Card, me: JsonObject, amount: JsonObject) -> str | None:
    if card.provider == RAMP and card.fund is not None:
        return ramp_purchases.over_limit(card.fund, amount)
    if card.provider == LINK:
        return purchases.over_limit(me, amount)
    return None


def _build_payload(
    asked: JsonObject,
    cards: list[_Card],
    card: _Card,
    checkout: JsonObject,
    *,
    now: float,
) -> JsonObject:
    wallet_options = [
        {
            "id": each.wallet_id,
            "label": each.label,
            "provider": each.provider,
            "brand": each.brand,
            "last4": each.last4,
            "hint": each.hint,
            "selected": each is card,
        }
        for each in cards
    ]
    wallet_targets = {
        each.wallet_id: {
            "id": each.wallet_id,
            "provider": each.provider,
            "app": each.app,
            "connection_id": each.reach.connection.id if each.reach is not None else None,
            "account": each.account,
            "card": each.shown,
        }
        for each in cards
    }
    return {
        "provider": card.provider,
        "app": card.app,
        **asked,
        "card": card.shown,
        "pay_with": [each.label for each in cards],
        "wallet_options": wallet_options,
        "wallet_targets": wallet_targets,
        "expires_at": now + CHECKOUT_TTL_SECONDS,
        "price_verified_at": now,
        "checkout": checkout,
        "test": card.provider == LINK and link.test_mode(),
    }


def _propose_card(
    context: ToolContext, card: _Card, payload: JsonObject, *, card_id: str, now: float
) -> approvals.Card:
    if card.reach is None:
        return purchases.propose_vault_card(
            context.database,
            purchases.VaultProposal(
                session_id=context.session_id,
                tool_call_id=context.run_state.tool_call_id,
                account=card.account,
                payload=payload,
                now=now,
                card_id=card_id,
            ),
        )
    return approvals.propose(
        context.database,
        session_id=context.session_id,
        tool_call_id=context.run_state.tool_call_id,
        reach=card.reach,
        account=card.account,
        kind="finance.buy",
        payload=payload,
        summary=purchases.summary(payload),
        now=now,
        card_id=card_id,
    )


def _waits(card: _Card) -> str:
    yourself = (
        " checkout and presses the pay button itself: don't click it, and don't say it's bought."
    )
    if card.provider == RAMP:
        return (
            "The purchase waits for the user's Pay on its card, and nothing is charged before."
            " Once the user approves, Atlas gets a one-time card from the user's"
            f" {card.label}, fills it into the" + yourself
        )
    if card.provider in VAULT_PROVIDERS:
        return (
            "The purchase waits for the user's Pay on its card, and nothing is charged before."
            f" Once the user approves, Atlas opens {card.label} from your Vault, checks the live"
            " total, fills it into the" + yourself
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


def _has_vault_card_rows(database: sqlite3.Connection) -> bool:
    row = database.execute(
        "SELECT 1 FROM vault_entries WHERE kind = 'payment_card' LIMIT 1"
    ).fetchone()
    return row is not None


def _payers(context: ToolContext, account: str | None) -> tuple[dict[str, Reach], bool]:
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
    has_vault = _has_vault_card_rows(context.database) if account is None else False
    if found or has_vault:
        return found, has_vault
    if account:
        raise Refused(f"{account} isn't a connected Ramp or Link account.")
    raise Refused(
        "Atlas pays with the user's Ramp Agent Card, Link wallet, or a saved Vault card. "
        + " ".join(refusals)
    )


async def _pay_with(
    payers: dict[str, Reach], database: sqlite3.Connection, *, has_vault: bool
) -> tuple[list[_Card], JsonObject]:
    cards: list[_Card] = []
    me: JsonObject = {}
    if (reach := payers.get(RAMP)) is not None:
        answer = await _read(reach, "agent_card_funds")
        acct = account_name(reach)
        cards += [
            _Card(
                provider=RAMP,
                wallet_id=f"ramp:{fund['id']}",
                app=PROVIDER_NAMES[RAMP],
                reach=reach,
                account=acct,
                brand="Ramp",
                last4="",
                label=ramp_purchases.label(fund),
                hint="",
                names=frozenset(ramp_purchases.names(fund)),
                shown=ramp_purchases.card_shown(fund),
                fund=fund,
            )
            for fund in ramp_purchases.funds(answer)
        ]
    if (reach := payers.get(LINK)) is not None:
        me = await _read(reach, "me")
        acct = account_name(reach)
        for each in purchases.link_cards(await _read(reach, "payment_methods_list")):
            shown = purchases.card_shown(each)
            words = f"{shown['brand']} ending {shown['last4']}"
            names = purchases.card_names(each) | {"link", words.lower()}
            cards.append(
                _Card(
                    provider=LINK,
                    wallet_id=f"link:{shown['id']}",
                    app=PROVIDER_NAMES[LINK],
                    reach=reach,
                    account=acct,
                    brand=str(shown["brand"]),
                    last4=str(shown["last4"]),
                    label=words,
                    hint="",
                    names=frozenset(names),
                    shown=shown,
                )
            )
    if has_vault:
        cards.extend(_vault_cards(database, raise_on_unavailable=not payers))
    return cards, me


def _vault_cards(database: sqlite3.Connection, *, raise_on_unavailable: bool) -> list[_Card]:
    try:
        entries = vault.payment_cards(database)
    except vault.VaultUnavailable as error:
        if raise_on_unavailable:
            raise Refused(str(error)) from None
        return []
    found: list[_Card] = []
    for entry in entries:
        details = cast(PaymentCardDetails, entry.details)
        provider = purchases.vault_provider(details)
        found.append(
            _Card(
                provider=provider,
                wallet_id=f"vault:{entry.id}",
                app="Shop Pay" if provider == SHOP_PAY else "Vault",
                reach=None,
                account=details.display_label(),
                brand=str(details.brand),
                last4=details.last4,
                label=details.display_label(),
                hint=details.hint,
                names=frozenset(purchases.vault_card_names(entry)),
                shown=purchases.vault_card_shown(entry),
            )
        )
    return found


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
    if not pay_with:
        return cards[0] if cards else None
    wanted = " ".join(pay_with.lower().replace("ending", " ").split())
    return next((card for card in cards if wanted in card.names), None)


def _no_card(
    cards: list[_Card], pay_with: str | None, payers: dict[str, Reach], *, has_vault: bool
) -> str:
    if not cards:
        places = [
            "a Ramp fund an Agent Card pays from" if provider == RAMP else "a card in Link"
            for provider in payers
        ]
        if not has_vault and not places:
            places.append("a saved payment card in Settings › Vault")
        where = " or ".join(places)
        return f"The user has nothing to pay with until the user adds {where}. Nothing was asked."
    listed = ", ".join(card.label for card in cards)
    return (
        f"Nothing the user can pay with is {pay_with}. Pay with: {listed}; name one (a card"
        " by its last four digits or nickname, or a Ramp fund by its name). Nothing was asked."
    )


def _asked(args: JsonObject) -> JsonObject:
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
    asked: JsonObject = {
        "item": item,
        "merchant": merchant,
        "merchant_url": site,
        "merchant_country": country,
        "amount": amount,
        "line_items": lines,
        "pay_button": ref,
    }
    _apply_optional_fields(args, asked)
    return asked


def _apply_optional_fields(args: JsonObject, asked: JsonObject) -> None:
    for key in (
        "ship_to",
        "return_policy",
        "promo_note",
        "savings_display",
        "gift_note",
        "buy_then_ceiling",
    ):
        if value := text(args, key):
            asked[key] = value
    if raw_brands := args.get("accepted_brands"):
        if not isinstance(raw_brands, list):
            raise Refused("`accepted_brands` must be a list of card brand names.")
        brands = [str(each).strip() for each in cast(list[object], raw_brands) if str(each).strip()]
        if brands:
            asked["accepted_brands"] = brands
    if args.get("place_in_approvals") is not None:
        asked["place_in_approvals"] = bool(args.get("place_in_approvals"))
    if category := text(args, "category"):
        if category not in ("grow", "save", "answer"):
            raise Refused("`category` must be grow, save, or answer.")
        asked["category"] = category


async def _checkout(context: ToolContext, pay_button: int) -> JsonObject:
    evidence = await ask_cloud_computer(
        context, lambda computer, asker: computer.action_evidence(asker, pay_button)
    )
    seen = evidence.get("context")
    page = cast(JsonObject, seen) if isinstance(seen, dict) else {}
    browsing = run_asker(context)
    return {
        "url": str(page.get("url") or ""),
        "title": str(page.get("title") or ""),
        "button": str(page.get("label") or ""),
        "pay_button": pay_button,
        "evidence": str(evidence["digest"]),
        "task_id": browsing.task_id,
        "epoch": browsing.epoch,
        **({"browser_only": True} if browsing.browser_only else {}),
    }


async def _spend_request(
    reach: Reach, payload: JsonObject, card_id: str
) -> link_spend.SpendRequest:
    asked = purchases.spend_ask(payload, test=bool(payload["test"]))
    try:
        return await link_spend.create(reach, asked, once=card_id)
    except httpx.HTTPError:
        return await link_spend.create(reach, asked, once=card_id)


register(
    "RequestCardPurchase",
    schema_from_model(
        "Buy something with the user's Ramp Agent Card, Link wallet, or saved Vault payment card"
        " (card or Shop Pay), once you have filled the checkout on your cloud computer up to the"
        " payment step (everything but the card). Give the pay button's number; never type a card"
        " yourself. Ramp pays first when connected unless pay_with names another card (including"
        " a Link or Vault card). With Ramp or Vault the purchase card waits for the user's Pay"
        " (or lets them switch wallets); with Link, Link asks them to Allow or Deny it. Once"
        " approved, Atlas checks the live total, fills the card, and presses pay. Tell the user"
        " what it waits for; never say it's bought. Returns approval_id and what it waits for."
        " Not for an invoice, refund or other change in a finance app (ProposeFinanceChange).",
        RequestCardPurchaseParams,
    ),
    finance_buy,
    check_fn=browser_configured,
    needs=Account("finance"),
    namespace="finance",
    step=("prepare", "a purchase for your approval"),
    effects=Effects(makes_card=True, always_asks=True),
    row=("Buy and pay", "spends"),
    target=NO_ACCOUNT_YET,
)
