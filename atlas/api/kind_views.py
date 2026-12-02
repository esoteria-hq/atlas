"""How each kind of card reads on the wire, one `KindView` per kind (`view_of`): the parts of
`ApprovalCard` its stored payload fills (`card_bodies`), its heading from its own fields when Atlas
gave none (`plain_headings`), its yes word and the words on its yes key (`yes_words`), how it reads
as a held action and what its Always allow does (`held_policies`, which `held_actions` reads), and
whether the run's tools carry it out. A kind with no entry fails type checking
(.scratch/card-kinds/spec.md, Decisions 1); the facts every layer reads are `atlas.card_kinds`'s.
`card_views` puts the parts on the card."""

import json
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field
from typing import Any, TypedDict, assert_never, cast

from atlas.api import card_bodies, held_policies, plain_headings, yes_words
from atlas.api.action_views import ActionView, action_view
from atlas.api.auto_review_views import auto_review_block
from atlas.api.contracts.approval_email import EmailDraft
from atlas.api.contracts.approval_money import (
    AppActionSpend,
    AppLaunch,
    CampaignSend,
    CreditSpend,
    FinanceChange,
    FinancePurchase,
)
from atlas.api.contracts.approval_quotes import SalesQuote
from atlas.api.contracts.approvals import (
    ApiRequest,
    ApprovalCard,
    AutoReviewBlock,
    BrowserSend,
    CalendarChange,
    CrmChange,
    MacAppUse,
    NoteAddition,
    RuleChange,
    SlackMessage,
    TextDraft,
    ToolAction,
)
from atlas.api.contracts.review_offers import LessonsOffer, SkillSuggestion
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


class Parts(TypedDict, total=False):
    """The parts of `ApprovalCard` one kind's card fills from its stored payload; every other is
    None."""

    email: EmailDraft
    email_before: EmailDraft
    calendar: CalendarChange
    request: ApiRequest | None
    slack: SlackMessage
    crm: CrmChange
    note: NoteAddition
    text_message: TextDraft
    spend: CreditSpend
    app_action: AppActionSpend
    campaign: CampaignSend
    app_launch: AppLaunch
    browser: BrowserSend
    finance: FinanceChange
    purchase: FinancePurchase
    quote: SalesQuote
    rule: RuleChange
    skill: SkillSuggestion
    offer: LessonsOffer
    auto_review: AutoReviewBlock | None
    mac_app: MacAppUse
    tool_action: ToolAction | None
    action_result: str
    action_said: str | None


# One kind's parts from its card, what the view reads besides it, and a tool's write as drawn
# from its call (`KindView.action`).
type Body = Callable[[Card, CardContext, ActionView | None], Parts]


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


def _of_card(build: Callable[[Card], Parts]) -> Body:
    """A body built from the card alone."""
    return lambda card, _context, _action: build(card)


def _email(card: Card) -> Parts:
    before = card.proposed_payload
    parts = Parts(email=card_bodies.email_of(card.payload, card.account))
    if before is not None:
        parts["email_before"] = card_bodies.email_of(before, card.account)
    return parts


def _spend(card: Card) -> Parts:
    # A cost card that runs an app action, rather than spending on a prospect list.
    if card.payload["work"] == app_spends.WORK:
        return Parts(app_action=card_bodies.app_action(card))
    return Parts(spend=card_bodies.credit_spend(card))


def _action_said(card: Card) -> str | None:
    """What a tool action's write said it did: its message, never its raw output."""
    if not card.outcome or "answer" not in card.outcome:
        return None
    answer = str(card.outcome["answer"])
    try:
        said: object = json.loads(answer)
    except ValueError:
        return answer
    message = cast(dict[str, Any], said).get("message") if isinstance(said, dict) else None
    return shown_summary(str(message)) if message else None


def _tool_action(card: Card, _context: CardContext, action: ActionView | None) -> Parts:
    assert action is not None
    parts = Parts(request=action.request, tool_action=action.action, action_said=_action_said(card))
    if card.outcome and "answer" in card.outcome:
        parts["action_result"] = str(card.outcome["answer"])
    return parts


def _quote(card: Card, context: CardContext, _action: ActionView | None) -> Parts:
    if not context.paying:
        return Parts()
    return Parts(quote=quote_of(card, context.paying, context.mailboxes_ready))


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
    body=_of_card(lambda card: Parts(calendar=card_bodies.calendar_change(card))),
    heading=plain_headings.calendar_heading,
    yes=yes_words.calendar_yes,
)
_REQUEST = KindView(
    body=_of_card(lambda card: Parts(request=card_bodies.api_request(card))),
    heading=plain_headings.request_heading,
    yes=says(yes_words.RUN),
    held=held_policies.REQUEST,
)
_SLACK = KindView(
    body=_of_card(lambda card: Parts(slack=card_bodies.slack_message(card.payload))),
    heading=plain_headings.slack_heading,
    yes=says(yes_words.SEND),
    key=yes_words.slack_key,
)
_CRM = KindView(
    body=_of_card(lambda card: Parts(crm=card_bodies.crm_change(card.payload))),
    heading=plain_headings.crm_heading,
    yes=says("Update"),
    held=held_policies.HELD,
)
_NOTE = KindView(
    body=_of_card(lambda card: Parts(note=card_bodies.note_addition(card))),
    heading=plain_headings.note_heading,
    yes=says("Add to note"),
    held=held_policies.HELD,
)
_TEXT = KindView(
    body=_of_card(lambda card: Parts(text_message=card_bodies.text_draft(card))),
    heading=plain_headings.text_heading,
    yes=says(yes_words.SEND),
    key=yes_words.text_key,
    held=held_policies.TEXT,
)
_SPEND = KindView(
    body=_of_card(_spend), heading=plain_headings.spend_heading, yes=says("Spend credits")
)
_CAMPAIGN = KindView(
    body=_of_card(lambda card: Parts(campaign=card_bodies.campaign_send(card))),
    heading=plain_headings.campaign_heading,
    yes=says("Launch"),
    held=held_policies.HELD,
)
_WEBSITE = KindView(
    body=_of_card(lambda card: Parts(browser=card_bodies.browser_send(card))),
    yes=yes_words.browser_yes,
)
_LAUNCH = KindView(
    body=_of_card(lambda card: Parts(app_launch=card_bodies.app_launch(card))),
    yes=says("Launch"),
    held=held_policies.LAUNCH,
)
_MONEY_APP = KindView(
    body=_of_card(lambda card: Parts(finance=card_bodies.finance_change(card))),
    yes=yes_words.finance_yes,
)
_PURCHASE = KindView(
    body=_of_card(lambda card: Parts(purchase=card_bodies.finance_purchase(card))),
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
    body=_of_card(lambda card: Parts(rule=card_bodies.rule_change(card.payload))),
    heading=plain_headings.rule_heading,
    yes=yes_words.rule_yes,
    held=held_policies.OFFER,
)
_AUTO_REVIEW = KindView(
    body=_of_card(lambda card: Parts(auto_review=auto_review_block(card))),
    held=held_policies.AUTO_REVIEW,
    run_by_tools=True,
)
_MAC_APP = KindView(
    body=_of_card(lambda card: Parts(mac_app=MacAppUse(app=str(card.payload["app"])))),
    held=held_policies.MAC_APP,
)
_OFFER = KindView(
    body=_of_card(lambda card: Parts(offer=_lessons_offer(card.payload))),
    held=held_policies.OFFER,
    yes=yes_words.offer_yes,
)
_SKILL = KindView(
    body=_of_card(lambda card: Parts(skill=_skill_suggestion(card.payload))),
    held=held_policies.OFFER,
    yes=yes_words.skill_yes,
)


def _record(kind: CardKind) -> KindView:
    """Each kind's entry; a kind with no case fails type checking at `assert_never`."""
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
