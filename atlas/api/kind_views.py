"""How each kind of card reads on the wire, one `KindView` per kind (`view_of`)."""

import json
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal, assert_never, cast

from atlas.api import card_bodies, held_policies, plain_headings, yes_words
from atlas.api.action_views import ActionView, action_view
from atlas.api.auto_review_views import auto_review_block
from atlas.api.contracts.approval_bodies import (
    AppActionCardBody,
    AppLaunchCardBody,
    AutoReviewCardBody,
    BrowserCardBody,
    CalendarCardBody,
    CampaignCardBody,
    CardBody,
    CreditSpendCardBody,
    CrmCardBody,
    EmailCardBody,
    FinanceCardBody,
    MacAppCardBody,
    MacAppUse,
    NoteCardBody,
    OfferCardBody,
    PurchaseCardBody,
    QuoteCardBody,
    RequestCardBody,
    RuleCardBody,
    ScreenControlCardBody,
    SkillCardBody,
    SlackCardBody,
    TextCardBody,
    ToolActionCardBody,
    ToolRequestCardBody,
)
from atlas.api.contracts.approvals import ApprovalCard
from atlas.api.contracts.review_offers import LessonsOffer, SkillSuggestion
from atlas.api.contracts.screen_control import ScreenControlLease
from atlas.api.held_policies import KindPolicy
from atlas.api.plain_headings import Heading, NameOf, no_heading
from atlas.api.quote_views import quote_of
from atlas.api.yes_words import YesKey, YesWord, no_key, says
from atlas.approvals import app_spends, sales_quotes
from atlas.card_kinds import KINDS, CardKind
from atlas.store import atlas_mailboxes
from atlas.store.approvals import Card, JsonObject
from atlas.store.worth import Worth
from atlas.tools.action_cards import APPLY
from atlas.tools.step_words import shown_summary


@dataclass(frozen=True)
class CardContext:
    """What a card's view reads besides the card. `value` is the worth kept for it
    (`card_worth`); `acts_from` the account it names (`card_views._acts_from`); `name_of` its
    people's names; on a Quote card, what its Pay depends on now (`paying`) and, once it bought
    Atlas mailboxes, how many are ready to send (`mailboxes_ready`); `own` the user's connected
    addresses, lowercase, which with the card's own account its send key never counts among who it
    reaches; `paused_by` the user's Ask first rule that paused it, which withholds Always allow;
    `apps` each of the user's connections' app as they know it, by its id, which a held action
    naming its connection only by id is said in (`action_cards.Call.apps`)."""

    value: Worth | None = None
    acts_from: str | None = None
    name_of: NameOf = lambda address: address
    paying: sales_quotes.PayingNow | None = None
    mailboxes_ready: atlas_mailboxes.Readiness | None = None
    own: frozenset[str] = frozenset()
    paused_by: str | None = None
    apps: Mapping[str, str] = field(default_factory=dict[str, str])


# One kind's body from its card, what the view reads besides it, and a tool's write as drawn
# from its call (`KindView.action`).
type Body = Callable[[Card, CardContext, ActionView | None], CardBody]


@dataclass(frozen=True, kw_only=True)
class KindView:
    """How one kind of card reads on the wire. `summary` is its one line (a Sales quote's is its
    plan as it stands); `shows_edits` whether it says it was edited (a Quote card takes no edits:
    its months and Change in words are Atlas pricing it again); `action` draws a tool's write
    from the call stored on it, its heading, yes and no then the write's; `run_by_tools` whether
    the run's tools carry it out (`api/approval_cards`), not approvals."""

    body: Body
    heading: Heading = no_heading
    yes: YesWord = says(APPLY)
    key: YesKey = no_key
    held: KindPolicy = held_policies.OWN
    summary: Callable[[Card], str] = lambda card: card.summary
    shows_edits: bool = True
    action: Callable[[Card, Mapping[str, str]], ActionView] | None = None
    run_by_tools: bool = False


def _of_card(build: Callable[[Card], CardBody]) -> Body:
    return lambda card, _context, _action: build(card)


def _email(card: Card) -> EmailCardBody:
    before = card.proposed_payload
    return EmailCardBody(
        email=card_bodies.email_of(card.payload, card.account),
        email_before=card_bodies.email_of(before, card.account) if before is not None else None,
    )


def _request_body(card: Card) -> RequestCardBody:
    request = card_bodies.api_request(card)
    assert request is not None
    kind = cast(Literal["google.request", "microsoft.request"], card.kind)
    return RequestCardBody(kind=kind, request=request)


def _spend(card: Card) -> CreditSpendCardBody | AppActionCardBody:
    if card.payload["work"] == app_spends.WORK:
        return AppActionCardBody(app_action=card_bodies.app_action(card))
    return CreditSpendCardBody(spend=card_bodies.credit_spend(card))


def _action_said(card: Card) -> str | None:
    if not card.outcome or "answer" not in card.outcome:
        return None
    answer = str(card.outcome["answer"])
    try:
        said: object = json.loads(answer)
    except ValueError:
        return answer
    message = cast(dict[str, Any], said).get("message") if isinstance(said, dict) else None
    return shown_summary(str(message)) if message else None


def _tool_action(
    card: Card, _context: CardContext, action: ActionView | None
) -> ToolActionCardBody | ToolRequestCardBody:
    assert action is not None
    action_result = (
        str(card.outcome["answer"]) if card.outcome and "answer" in card.outcome else None
    )
    action_said = _action_said(card)
    if action.request is not None:
        return ToolRequestCardBody(
            request=action.request, action_result=action_result, action_said=action_said
        )
    assert action.action is not None
    return ToolActionCardBody(
        tool_action=action.action, action_result=action_result, action_said=action_said
    )


def _quote(card: Card, context: CardContext, _action: ActionView | None) -> QuoteCardBody:
    if not context.paying:
        return QuoteCardBody(quote=None)
    return QuoteCardBody(quote=quote_of(card, context.paying, context.mailboxes_ready))


def _auto_review_body(card: Card) -> AutoReviewCardBody:
    block = auto_review_block(card)
    assert block is not None
    return AutoReviewCardBody(auto_review=block)


def _lessons_offer(payload: JsonObject) -> LessonsOffer:
    return LessonsOffer(
        offer=payload["offer"],
        said=str(payload["said"]),
        changes=payload["changes"],
        change=str(payload["change"]),
    )


def _skill_suggestion(payload: JsonObject) -> SkillSuggestion:
    return SkillSuggestion(
        action=payload["action"],
        name=str(payload["name"]),
        description=str(payload["description"]),
        body=str(payload["body"]),
        why=str(payload["why"]),
    )


_EMAIL = KindView(
    body=_of_card(_email),
    heading=plain_headings.email_heading,
    yes=says(yes_words.SEND),
    key=yes_words.email_key,
)
_CALENDAR = KindView(
    body=_of_card(lambda card: CalendarCardBody(calendar=card_bodies.calendar_change(card))),
    heading=plain_headings.calendar_heading,
    yes=yes_words.calendar_yes,
)
_REQUEST = KindView(
    body=_of_card(_request_body),
    heading=plain_headings.request_heading,
    yes=says(yes_words.RUN),
    held=held_policies.REQUEST,
)
_SLACK = KindView(
    body=_of_card(lambda card: SlackCardBody(slack=card_bodies.slack_message(card.payload))),
    heading=plain_headings.slack_heading,
    yes=says(yes_words.SEND),
    key=yes_words.slack_key,
)
_CRM = KindView(
    body=_of_card(lambda card: CrmCardBody(crm=card_bodies.crm_change(card.payload))),
    heading=plain_headings.crm_heading,
    yes=says("Update"),
    held=held_policies.HELD,
)
_NOTE = KindView(
    body=_of_card(lambda card: NoteCardBody(note=card_bodies.note_addition(card))),
    heading=plain_headings.note_heading,
    yes=says("Add to note"),
    held=held_policies.HELD,
)
_TEXT = KindView(
    body=_of_card(lambda card: TextCardBody(text_message=card_bodies.text_draft(card))),
    heading=plain_headings.text_heading,
    yes=says(yes_words.SEND),
    key=yes_words.text_key,
    held=held_policies.TEXT,
)
_SPEND = KindView(
    body=_of_card(_spend), heading=plain_headings.spend_heading, yes=says("Spend credits")
)
_CAMPAIGN = KindView(
    body=_of_card(lambda card: CampaignCardBody(campaign=card_bodies.campaign_send(card))),
    heading=plain_headings.campaign_heading,
    yes=says("Launch"),
    held=held_policies.HELD,
)
_WEBSITE = KindView(
    body=_of_card(lambda card: BrowserCardBody(browser=card_bodies.browser_send(card))),
    yes=yes_words.browser_yes,
)
_LAUNCH = KindView(
    body=_of_card(lambda card: AppLaunchCardBody(app_launch=card_bodies.app_launch(card))),
    yes=says("Launch"),
    held=held_policies.LAUNCH,
)
_MONEY_APP = KindView(
    body=_of_card(lambda card: FinanceCardBody(finance=card_bodies.finance_change(card))),
    yes=yes_words.finance_yes,
)
_PURCHASE = KindView(
    body=_of_card(lambda card: PurchaseCardBody(purchase=card_bodies.finance_purchase(card))),
    heading=plain_headings.purchase_heading,
    yes=says(yes_words.BUY),
    key=yes_words.purchase_key,
)
_ACTION = KindView(
    body=_tool_action, held=held_policies.HELD, action=action_view, run_by_tools=True
)
_QUOTE = KindView(
    body=_quote,
    yes=yes_words.quote_yes,
    summary=lambda card: sales_quotes.summary(card.payload),
    shows_edits=False,
)
_RULE = KindView(
    body=_of_card(lambda card: RuleCardBody(rule=card_bodies.rule_change(card.payload))),
    heading=plain_headings.rule_heading,
    yes=yes_words.rule_yes,
    held=held_policies.OFFER,
)
_AUTO_REVIEW = KindView(
    body=_of_card(_auto_review_body),
    held=held_policies.AUTO_REVIEW,
    run_by_tools=True,
)
_MAC_APP = KindView(
    body=_of_card(lambda card: MacAppCardBody(mac_app=MacAppUse(app=str(card.payload["app"])))),
    held=held_policies.MAC_APP,
)
_SCREEN_CONTROL = KindView(
    body=_of_card(
        lambda card: ScreenControlCardBody(
            screen_control=ScreenControlLease(
                shortcut=str(card.payload.get("shortcut") or "Cmd+Shift+Escape"),
                device_name=str(card.payload.get("device_name") or card.account),
            )
        )
    ),
    held=held_policies.SCREEN_CONTROL,
)
_OFFER = KindView(
    body=_of_card(lambda card: OfferCardBody(offer=_lessons_offer(card.payload))),
    held=held_policies.OFFER,
    yes=yes_words.offer_yes,
)
_SKILL = KindView(
    body=_of_card(lambda card: SkillCardBody(skill=_skill_suggestion(card.payload))),
    held=held_policies.OFFER,
    yes=yes_words.skill_yes,
)


def _record(kind: CardKind) -> KindView:
    match kind:
        case "email.send":
            return _EMAIL
        case "calendar.change":
            return _CALENDAR
        case "google.request" | "microsoft.request":
            return _REQUEST
        case "slack.send":
            return _SLACK
        case "crm.change":
            return _CRM
        case "notes.append":
            return _NOTE
        case "imessage.send":
            return _TEXT
        case "credits.spend":
            return _SPEND
        case "instantly.send":
            return _CAMPAIGN
        case "browser.send":
            return _WEBSITE
        case "app.launch":
            return _LAUNCH
        case "finance.write":
            return _MONEY_APP
        case "finance.buy":
            return _PURCHASE
        case "tool.action":
            return _ACTION
        case "sales.quote":
            return _QUOTE
        case "rule.change":
            return _RULE
        case "auto_review.action":
            return _AUTO_REVIEW
        case "mac_app.use":
            return _MAC_APP
        case "screen_control.lease":
            return _SCREEN_CONTROL
        case "skill.save":
            return _SKILL
        case "lessons.offer":
            return _OFFER
        case _:
            assert_never(kind)


_VIEWS: dict[CardKind, KindView] = {kind: _record(kind) for kind in KINDS}


def view_of(kind: CardKind) -> KindView:
    return _VIEWS[kind]


def plain_heading(card: ApprovalCard, name_of: NameOf = lambda address: address) -> str:
    """What the card does, from its fields, as its kind says it; the people in it by `name_of`.
    Never empty: a kind with no heading of its own says the card's summary."""
    return view_of(card.kind).heading(card, name_of) or card.summary


def yes_word(card: ApprovalCard) -> str:
    """What the card's yes does, from its kind and fields; a tool's write (`APPLY` here) says
    its own word, which `card_views` puts in its place."""
    return view_of(card.kind).yes(card)


def yes_key(card: ApprovalCard, name_of: NameOf, own: Collection[str] = ()) -> str | None:
    """The words on the card's yes key: a send's names who it reaches by first name ("Send to
    Sam", "Send to Sam and 2 others", "Send to #deals"), a Ramp purchase's what it pays ("Buy
    $1,188.00"); None where the yes word alone is the key: a card that isn't a message to people
    or a purchase here, or one that names nobody yet. `own` is the user's own addresses,
    lowercase, never counted among who it reaches."""
    return view_of(card.kind).key(card, name_of, own)
