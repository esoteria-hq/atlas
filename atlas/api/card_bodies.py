"""Each kind of approval card's own part on the wire, built from the card's stored payload."""

import json
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any, cast
from urllib.parse import quote, urlencode, urlsplit
from zoneinfo import ZoneInfo

from atlas import item_links
from atlas.api.contracts.approval_actions import (
    ApiRequest,
    BrowserSend,
    CalendarBefore,
    CalendarChange,
    CalendarDayEvent,
    CrmChange,
    CrmFieldChange,
    NoteAddition,
    PageField,
    SlackDestination,
    SlackMessage,
    SlackThread,
    TextDraft,
    TextReply,
)
from atlas.api.contracts.approval_email import (
    CardFile,
    EmailDraft,
    EmailForwarding,
    EmailReplyingTo,
    EmailSenderOption,
    EmailSignalContext,
    EmailSignalSpan,
)
from atlas.api.contracts.approval_money import (
    ActionArgument,
    AppActionOutcome,
    AppActionSpend,
    AppLaunch,
    AppLaunchOutcome,
    CampaignSend,
    CardCharge,
    CreditSpend,
    FinanceChange,
    FinanceLine,
    FinanceMoney,
    FinancePurchase,
    PurchaseProvider,
    PurchaseReceipt,
    PurchaseWalletOption,
    SequenceEmail,
    SpendOutcome,
)
from atlas.api.contracts.approvals import RuleBefore, RuleChange
from atlas.approvals import (
    card_files,
    cost_cards,
    launch_cards,
    purchases,
    site_sends,
    spend_approval,
)
from atlas.card_kinds import CardKind
from atlas.connections import crm_changes, slack_sends
from atlas.integrations import provider_catalogues
from atlas.integrations.mail_text import html_to_text
from atlas.integrations.mail_types import sent_by
from atlas.store import card_headings, read_names
from atlas.store.approvals import Card, JsonObject
from atlas.store.connections import PROVIDER_NAMES
from atlas.store.site_buttons import site_cancels, site_total
from atlas.tools import action_cards


def _card_files(entries: list[dict[str, Any]]) -> list[CardFile]:
    return [
        CardFile(
            name=str(entry["name"]),
            size=int(entry["size"]) if isinstance(entry.get("size"), int) else None,
            source=entry["source"],
            drive_state=entry.get("drive_state"),
        )
        for entry in entries
    ]


def _signal_context_of(payload: JsonObject) -> EmailSignalContext | None:
    raw = payload.get("signal_context")
    if not isinstance(raw, dict):
        return None
    ctx = cast(dict[str, Any], raw)
    chain = [
        str(step).strip()
        for step in cast(list[object], ctx.get("provenance_chain") or [])
        if str(step).strip()
    ]
    spans: list[EmailSignalSpan] = []
    for item in cast(list[object], ctx.get("injected_signals") or []):
        if not isinstance(item, dict):
            continue
        entry = cast(dict[str, Any], item)
        chip = str(entry.get("chip_label") or "").strip()
        span = str(entry.get("span_text") or "").strip()
        if chip and span:
            spans.append(
                EmailSignalSpan(
                    chip_label=chip,
                    span_text=span,
                    source_connector=str(entry.get("source_connector") or "").strip(),
                )
            )
    generic_raw = ctx.get("generic_template")
    generic = (
        str(generic_raw).strip() if isinstance(generic_raw, str) and generic_raw.strip() else None
    )
    if not chain and not spans and generic is None:
        return None
    return EmailSignalContext(
        provenance_chain=chain,
        injected_signals=spans,
        generic_template=generic,
    )


def _safe_http_url(raw: object) -> str | None:
    if not isinstance(raw, str):
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    parts = urlsplit(cleaned)
    return cleaned if parts.scheme in ("http", "https") and bool(parts.hostname) else None


def reply_link_of(payload: JsonObject, account: str, *, mailbox: str | None = None) -> str | None:
    """Web deep-link to the email a reply answers, when one is stored or can be built."""
    answered = cast(dict[str, Any] | None, payload.get("replying_to"))
    candidates: tuple[object, ...] = (
        payload.get("reply_link"),
        answered.get("reply_link") if isinstance(answered, dict) else None,
        answered.get("web_link") if isinstance(answered, dict) else None,
        payload.get("web_link"),
    )
    for candidate in candidates:
        if (link := _safe_http_url(candidate)) is not None:
            return link
    provider = str(payload.get("provider") or "").strip().lower()
    shown_mailbox = str(mailbox or payload.get("mailbox") or "").strip().lower()
    thread_id = str(payload.get("thread_id") or "").strip()
    reply_to = str(
        payload.get("reply_to")
        or (answered.get("message_id") if isinstance(answered, dict) else "")
        or ""
    ).strip()
    if provider == "google" or shown_mailbox == "gmail":
        target = thread_id or reply_to
        return item_links.gmail(account or None, target) if target else None
    if provider == "microsoft" or shown_mailbox == "outlook":
        target = reply_to or thread_id
        if target:
            return f"https://outlook.office.com/mail/deeplink/read/{quote(target, safe='')}"
    return None


def email_of(payload: JsonObject, account: str) -> EmailDraft:
    """The email a card sends from `account`, and the email it answers or forwards, if any."""
    answered = cast(dict[str, Any] | None, payload.get("replying_to"))
    forwarded = cast(dict[str, Any] | None, payload.get("forwarding"))
    attachments = card_files.carried("email.send", payload)
    return EmailDraft(
        to=list(payload["to"]),
        cc=list(payload.get("cc", [])),
        bcc=list(payload.get("bcc", [])),
        subject=str(payload["subject"]),
        body=str(payload["body"]),
        thread_id=payload.get("thread_id"),
        attached=_card_files(attachments),
        replying_to=EmailReplyingTo(
            sender=str(answered.get("sender", "")),
            date=str(answered.get("date", "")),
            subject=str(answered.get("subject", "")),
            preview=str(answered.get("preview", "")),
            messages=int(answered.get("messages", 1) or 1),
            mine=sent_by(str(answered.get("sender", "")), account),
        )
        if isinstance(answered, dict)
        else None,
        forwarding=EmailForwarding(
            sender=str(forwarded.get("sender", "")),
            to=str(forwarded.get("to", "")),
            cc=str(forwarded.get("cc", "")),
            date=str(forwarded.get("date", "")),
            subject=str(forwarded.get("subject", "")),
            preview=str(forwarded.get("preview", "")),
            skipped_attachments=[
                str(n) for n in cast(list[object], forwarded.get("skipped_attachments") or [])
            ],
        )
        if isinstance(forwarded, dict)
        else None,
        signature=html_to_text(str(payload.get("signature") or "")),
        footer=str(payload.get("footer") or ""),
        from_address=str(payload.get("from_address") or ""),
        from_options=[
            EmailSenderOption(
                address=str(entry["address"]),
                connection_id=str(entry["connection_id"]),
                label=str(entry.get("label") or entry["address"]),
            )
            for raw in cast(list[object], payload.get("from_options") or [])
            if isinstance(raw, dict)
            and (entry := cast(dict[str, Any], raw)).get("address")
            and entry.get("connection_id")
        ],
        signal_context=_signal_context_of(payload),
        reply_link=reply_link_of(payload, account),
        signature_removed=bool(payload.get("signature_removed")),
    )


def calendar_change(card: Card) -> CalendarChange:
    payload = card.payload
    return CalendarChange(
        action=payload["action"],
        title=str(payload.get("title", "")),
        start=str(payload.get("start", "")),
        end=str(payload.get("end", "")),
        attendees=[a for a in payload.get("attendees", []) if str(a).lower() != card.account],
        location=str(payload.get("location", "")),
        description=str(payload.get("description", "")),
        response=payload.get("response"),
        conference=payload.get("add_meet") is True and payload["action"] == "create",
        declines=payload.get("declines") is True,
        removed=[str(a) for a in payload.get("removed", [])],
        all_day=payload.get("all_day") is True,
        before=CalendarBefore(**payload["before"])
        if payload["action"] == "update" and isinstance(payload.get("before"), dict)
        else None,
        notes_cut=payload.get("notes_cut") is True,
        zone=str(payload.get("zone") or ""),
        other_zone=payload.get("other_zone") or None,
        day=_day_around(payload),
    )


def _day_around(payload: JsonObject) -> list[CalendarDayEvent]:
    day = payload.get("day")
    if not isinstance(day, dict) or not payload.get("start"):
        return []
    read = cast(JsonObject, day)
    zone = str(payload.get("zone") or "UTC")
    starts = datetime.fromisoformat(str(payload["start"])).astimezone(
        UTC if zone == "UTC" else ZoneInfo(zone)
    )
    if starts.date().isoformat() != read.get("date"):
        return []
    return [CalendarDayEvent(**event) for event in read.get("events", [])]


def api_request(card: Card) -> ApiRequest | None:
    """The exact request a provider-request card sends ("Show the exact request")."""
    payload = card.payload
    provider = card.request_provider
    if provider is None:
        return None
    return ApiRequest(
        app=PROVIDER_NAMES[provider],
        method_id=str(payload["method"]),
        http_method=_http_method(provider, str(payload["method"])),
        url=_with_query(str(payload["url"]), payload.get("query") or {}),
        body=json.dumps(payload["body"], indent=2, ensure_ascii=False)
        if payload.get("body")
        else "",
    )


def browser_send(card: Card) -> BrowserSend:
    payload = card.payload
    return BrowserSend(
        url=str(payload["url"]),
        site=str(payload.get("site") or site_sends.site_name("", str(payload["url"]))),
        title=str(payload["title"]),
        button=str(payload["button"]),
        fields=[
            PageField(
                label=str(each["label"]),
                value=str(each["value"]),
                one_line=each.get("one_line") is True,
            )
            for each in payload["fields"]
        ],
    )


def rule_change(payload: JsonObject) -> RuleChange:
    before = cast(JsonObject | None, payload.get("before"))
    return RuleChange(
        action=payload["action"],
        text=str(payload["text"]),
        kind=payload["kind"],
        before=RuleBefore(text=str(before["text"]), kind=before["kind"]) if before else None,
    )


def _runs_on(payload: JsonObject, *, besides: str | None = None) -> list[ActionArgument]:
    names = cast(dict[str, str], payload.get("names") or {})
    shown: list[ActionArgument] = []
    for name, value in dict(payload["arguments"]).items():
        if besides is not None and str(value) == besides and read_names.names_an_id(name):
            continue
        value = action_cards.named(value, names)
        shown.append(
            ActionArgument(
                name=card_headings.action_words(name).capitalize(),
                value=value if isinstance(value, str) else json.dumps(value, ensure_ascii=False),
            )
        )
    return shown


def app_action(card: Card) -> AppActionSpend:
    payload = card.payload
    estimate, balance = payload.get("estimated_credits"), payload.get("balance")
    return AppActionSpend(
        app=str(payload["app"]),
        action=str(payload["action"]),
        runs_on=_runs_on(payload),
        estimated_credits=None if estimate is None else float(estimate),
        up_to=bool(payload["up_to"]),
        balance=None if balance is None else float(balance),
        warnings=cost_cards.warnings(payload) if card.status == "pending" else [],
        outcome=AppActionOutcome.model_validate(card.outcome) if card.outcome else None,
    )


def app_launch(card: Card) -> AppLaunch:
    payload = card.payload
    campaign, people = payload.get("campaign"), payload.get("people")
    names = cast(dict[str, str], payload.get("names") or {})
    return AppLaunch(
        app=str(payload["app"]),
        action=str(payload["action"]),
        called=str(payload["called"]),
        campaign=None if campaign is None else names.get(str(campaign), str(campaign)),
        people=None if people is None else int(people),
        runs_on=_runs_on(payload, besides=None if campaign is None else str(campaign)),
        outcome=AppLaunchOutcome.model_validate(card.outcome) if card.outcome else None,
    )


def credit_spend(card: Card) -> CreditSpend:
    payload = card.payload
    balance = payload.get("balance")
    return CreditSpend(
        app=str(payload["app"]),
        action=str(payload["action"]),
        prospect_list=str(payload["prospect_list"]),
        count=int(payload["count"]),
        most=int(payload["most"]),
        unit=payload["unit"],
        credits_each=float(payload["credits_each"]),
        estimated_credits=float(payload["estimated_credits"]),
        balance=None if balance is None else float(balance),
        left_out=int(payload.get("left_out", 0)),
        warnings=cost_cards.warnings(payload) if card.status == "pending" else [],
        outcome=SpendOutcome.model_validate(card.outcome) if card.outcome else None,
    )


def campaign_send(card: Card) -> CampaignSend:
    payload = card.payload
    return CampaignSend(
        action=payload["action"],
        workspace=str(payload["workspace"]),
        campaign=str(payload["campaign"]),
        status=str(payload["status"]),
        people=int(payload["people"]),
        adding=launch_cards.adding_emails(payload),
        left_out=list(payload["left_out"]),
        emails=[SequenceEmail.model_validate(email) for email in payload["emails"]],
        cc=list(payload["cc"]),
        bcc=list(payload["bcc"]),
        sending_accounts=list(payload["sending_accounts"]),
        schedule=list(payload["schedule"]),
        daily_limit=payload["daily_limit"],
        stop_on_reply=bool(payload["stop_on_reply"]),
        outcome=str(card.outcome["said"]) if card.outcome else None,
    )


def finance_change(card: Card) -> FinanceChange:
    payload = card.payload
    money = payload.get("money")
    return FinanceChange(
        app=str(payload["app"]),
        action=str(payload["action"]),
        lines=[
            FinanceLine(label=str(label), value=str(value)) for label, value in payload["lines"]
        ],
        money=FinanceMoney.model_validate(money) if money else None,
        warnings=list(payload["warnings"]) if card.status == "pending" else [],
        outcome=str(card.outcome["said"]) if card.outcome else None,
    )


def _wire_provider(name: str) -> PurchaseProvider:
    if name in ("link", "ramp", "vault_card", "shop_pay"):
        return name
    return "link"


_RICH_PURCHASE_FIELDS = (
    "ship_to",
    "return_policy",
    "promo_note",
    "savings_display",
    "gift_note",
    "buy_then_ceiling",
)


def finance_purchase(card: Card) -> FinancePurchase:
    payload = card.payload
    outcome = card.outcome or {}
    shown = purchases.card_words(payload)
    current_provider = _wire_provider(purchases.provider(payload))
    options = [
        PurchaseWalletOption.model_validate(opt)
        for opt in cast(list[object], payload.get("wallet_options") or [])
        if isinstance(opt, dict)
    ]
    rich = {
        field: str(payload[field])
        for field in _RICH_PURCHASE_FIELDS
        if str(payload.get(field) or "")
    }
    expired = bool(payload.get("expired", False))
    extended = (
        current_provider in purchases.VAULT_PROVIDERS
        or any(opt.provider in purchases.VAULT_PROVIDERS for opt in options)
        or len({opt.provider for opt in options}) > 1
        or card.content_revision > 1
        or expired
        or bool(rich)
    )
    return FinancePurchase(
        provider=current_provider,
        app=str(payload["app"]),
        item=str(payload["item"]),
        merchant=str(payload["merchant"]),
        site=str(payload["merchant_url"]),
        amount=FinanceMoney.model_validate(payload["amount"]),
        lines=[
            FinanceLine(
                label=f"{line['quantity']} x {line['name']}",
                value=str(line["unit_amount"]["display"]),
            )
            for line in payload["line_items"]
        ],
        card=shown,
        pay_with=[str(each) for each in payload.get("pay_with") or [shown]],
        status=purchases.status_line(card),
        test=bool(payload.get("test")),
        outcome=str(outcome["said"]) if outcome.get("said") else None,
        confirmation=str(outcome["confirmation"]) if outcome.get("confirmation") else None,
        receipt=PurchaseReceipt.model_validate(paid) if (paid := purchases.receipt(card)) else None,
        wallet_options=options if extended else [],
        expires_at=float(payload.get("expires_at") or 0.0) if extended else 0.0,
        expired=expired,
        price_verified_at=float(payload.get("price_verified_at") or 0.0) if extended else 0.0,
        **rich,
    )


def crm_change(payload: JsonObject) -> CrmChange:
    return CrmChange(
        crm=str(payload["crm"]),
        kind=payload["subject"],
        record=f"{payload['word']} {payload.get('name') or payload['crm_id']}",
        name=str(payload["name"]),
        changes=[
            CrmFieldChange(field=field, label=label, old=old, new=new)
            for field, label, old, new in crm_changes.changes(payload)
        ],
        note=payload.get("note"),
        stages=[str(stage) for stage in payload.get("stages", [])],
    )


def text_draft(card: Card) -> TextDraft:
    payload = card.payload
    replying_to = payload.get("replying_to")
    return TextDraft(
        mac=card.account,
        to=str(payload["conversation"]),
        group=bool(payload["group"]),
        people=list(payload["people"]),
        replying_to=TextReply.model_validate(replying_to) if replying_to else None,
        text=str(payload.get("text") or ""),
        attached=_card_files(card_files.carried(card.kind, payload)),
    )


def note_addition(card: Card) -> NoteAddition:
    payload = card.payload
    return NoteAddition(
        mac=card.account,
        title=str(payload["title"]),
        folder=str(payload["folder"]),
        account=str(payload["account"]),
        shared=payload.get("shared"),
        text=str(payload["text"]),
    )


def slack_message(payload: JsonObject) -> SlackMessage:
    thread = payload.get("thread")
    shared = card_files.carried("slack.send", payload)
    return SlackMessage(
        workspace=str(payload["workspace"]),
        workspace_address=str(payload["workspace_address"]),
        destination=SlackDestination.model_validate(payload["destination"]),
        thread=SlackThread.model_validate(thread) if thread else None,
        text=slack_sends.shown(payload),
        markup=str(payload["text"]),
        warnings=slack_sends.warnings(payload),
        attached=_card_files(shared),
    )


def _http_method(provider: str, method_id: str) -> str:
    method = provider_catalogues.methods(provider).get(method_id)
    return method.http_method if method else ""


def _with_query(url: str, query: dict[str, object]) -> str:
    return f"{url}?{urlencode(query, doseq=True)}" if query else url


def charge(kind: CardKind, payload: JsonObject) -> CardCharge | None:
    charge = spend_approval.charge_of(kind, payload)
    return None if charge is None else charge_shown(kind, payload, charge)


def charge_shown(kind: CardKind, payload: JsonObject, charge: spend_approval.Charge) -> CardCharge:
    """`charge` as the card shows it: with a website Pay button's page total when it differs,
    whether the button cancels, and why its yes would be refused."""
    site = kind == "browser.send"
    return CardCharge(
        **asdict(charge),
        total=site_total(payload) if site else None,
        cancels=site and site_cancels(payload),
        refused=spend_approval.refusal(kind, payload),
    )
