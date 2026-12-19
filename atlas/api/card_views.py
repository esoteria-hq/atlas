"""An approval card as the user sees it on the wire (`ApprovalCard`)."""

import sqlite3
from dataclasses import asdict, dataclass
from typing import Any, cast

from atlas.api import card_about, card_bodies, card_ends, card_groups, expired_cards, held_actions
from atlas.api.action_views import ActionView
from atlas.api.auto_review_views import auto_review_title
from atlas.api.card_connections import connection_of
from atlas.api.card_scope import scope
from atlas.api.contracts.approval_bodies import (
    CardBody,
    CrmCardBody,
    EmailCardBody,
    SlackCardBody,
    TextCardBody,
    ToolActionCardBody,
)
from atlas.api.contracts.approval_lifecycle import (
    CardLifecycle,
    CardRateLimited,
    DismissedLifecycle,
    FailedBefore,
    FailedLifecycle,
    PendingLifecycle,
    SendingLifecycle,
    SentLifecycle,
    UnknownLifecycle,
)
from atlas.api.contracts.approvals import (
    ApprovalCard,
    SpokenConfirm,
)
from atlas.api.contracts.financial import FinancialView
from atlas.api.contracts.worth import ProductivityCategory
from atlas.api.contracts.worth import Worth as WireWorth
from atlas.api.draft_mode import draft_fields, pause_source, paused_by_rule
from atlas.api.held_policies import computer_of
from atlas.api.kind_views import CardContext, view_of, yes_key, yes_word
from atlas.api.outcome_views import outcome_view
from atlas.api.plain_headings import NameOf
from atlas.api.row_titles import TitleInput, cut, words
from atlas.api.spoken_questions import question
from atlas.api.stopped_on import sentence as stopped_sentence
from atlas.approvals import approvals, email_draft_saves
from atlas.authority import AuthorityChanged
from atlas.card_kinds import facts
from atlas.store import (
    action_reviews,
    approval_attention,
    card_estimates,
    card_outcomes,
    card_redrafts,
    card_urgency,
    card_worth,
    chat_areas,
    checked_tries,
    execution_cards,
    failed_cards,
    financial,
    financial_accounting,
    payment_tags,
    returned_cards,
    rolodex_people,
    routines,
    sessions,
    spoken_approvals,
)
from atlas.store.approvals import Card, JsonObject
from atlas.store.card_outcomes import card_outcome
from atlas.store.card_recipients import recipients
from atlas.store.connections import Connection, list_connections
from atlas.store.lifecycles import APPROVALS
from atlas.store.worth import Worth
from atlas.tool_names import current_name
from atlas.tools.action_decision import floor
from atlas.tools.routines import UPDATE_ROUTINE
from atlas.tools.step_words import shown_summary
from atlas.work_areas import WorkArea


def _to_the_rep(problem: str | None) -> str | None:
    if not problem:
        return problem
    return shown_summary(problem) or problem


_ALONE = CardContext()


def card_view(card: Card, context: CardContext = _ALONE) -> ApprovalCard:
    """The card as the user sees it in `context`: its kind's own parts, then its title and keys
    as its kind reads them (`kind_views`, `held_actions.policy`)."""
    reads = view_of(card.kind)
    action = reads.action(card, context.apps) if reads.action else None
    view = _parts(card, context, action)
    kind = reads.held
    written = card.heading if not card.edited else None
    own_plain = (action.heading if action else "") or reads.heading(view, context.name_of)
    plain = own_plain or view.summary
    always = held_actions.offers_always(card, context.paused_by)
    own_yes = action.yes if action else yes_word(view)
    own_no = action.no if action else view.no_word
    return view.model_copy(
        update={
            "heading": kind.title(card, view, action.heading if action else plain)
            if kind.title
            else written or plain,
            "row_title": cut(own_plain or written or view.summary),
            "yes_word": held_actions.yes_word(card, always) or own_yes,
            "no_word": kind.no or own_no,
            "always_allow": always,
            "never_allow": computer_of(card) is not None,
            "paused_by_rule": context.paused_by,
            "risk": kind.risk(card),
            "yes_key": None
            if action
            else yes_key(view, context.name_of, {card.account.lower(), *context.own}),
        }
    )


def _parts(card: Card, context: CardContext, action: ActionView | None) -> ApprovalCard:
    reads = view_of(card.kind)
    return ApprovalCard(
        id=card.id,
        session_id=card.session_id,
        content_revision=card.content_revision,
        state_revision=card.state_revision,
        kind=card.kind,
        account=card.account,
        summary=reads.summary(card),
        acts_from=context.acts_from,
        status=card.status,
        lifecycle=_card_lifecycle(card),
        edited=card.edited and reads.shows_edits,
        body=reads.body(card, context, action),
        value=None if context.value is None else WireWorth(**asdict(context.value)),
        proposed_at=card.created_at,
        click_only=approvals.click_only(card.kind, card.payload),
        typed_yes_ok=(
            not approvals.click_only(card.kind, card.payload)
            and not floor.keeps_its_card(card.kind, card.payload)
        ),
        charge=card_bodies.charge(card.kind, card.payload),
        yes_word="",
    )


def _card_lifecycle(card: Card) -> CardLifecycle:
    problem = _to_the_rep(card.problem)
    match card.status:
        case "pending":
            return PendingLifecycle(problem=problem)
        case "sending":
            return SendingLifecycle(
                decided_at=card.decided_at, decided_by=card.decided_by, problem=problem
            )
        case "sent":
            return SentLifecycle(
                decided_at=card.decided_at,
                decided_by=card.decided_by,
                link=card.result_link,
                result_id=card.result_id,
                provider_accepted=card.outcome.get("provider_accepted") if card.outcome else None,
                problem=problem,
            )
        case "failed":
            return FailedLifecycle(
                decided_at=card.decided_at, decided_by=card.decided_by, problem=problem
            )
        case "unknown":
            return UnknownLifecycle(
                decided_at=card.decided_at, decided_by=card.decided_by, problem=problem
            )
        case "dismissed":
            return DismissedLifecycle(
                decided_at=card.decided_at, decided_by=card.decided_by, problem=problem
            )


def cards_viewed(
    database: sqlite3.Connection,
    cards: list[Card],
    *,
    now: float,
    in_play: dict[str, financial_accounting.InPlay] | None = None,
) -> list[ApprovalCard]:
    """`cards` as the user sees them `now`, each with the worth kept for it and the account it
    names. `in_play`: the money in play (`financial_accounting.in_play`), when the reader already
    has it."""
    if not cards:
        return []
    current = scope(database, cards)
    named = _names(list(current.cards))
    connected = list_connections(database)
    apps = _apps(connected)
    titles = words(
        [
            _title_input(card, card_view(card, CardContext(name_of=named, apps=apps)))
            for card in current.cards
        ],
        current.needs_you,
    )
    return [
        view.model_copy(
            update={
                "row_title": titles[view.id].title,
                "row_detail": titles[view.id].detail,
            }
        )
        for view in _cards_viewed(database, cards, connected, now=now, in_play=in_play)
    ]


def _apps(connected: list[Connection]) -> dict[str, str]:
    return {connection.id: connection.app_name for connection in connected}


def _title_input(card: Card, view: ApprovalCard) -> TitleInput:
    body = view.body
    message = (
        body.slack.text
        if isinstance(body, SlackCardBody)
        else body.email.body
        if isinstance(body, EmailCardBody)
        else body.text_message.text
        if isinstance(body, TextCardBody)
        else None
    )
    return TitleInput(
        card.id,
        view.row_title,
        view.summary,
        body.email.subject if isinstance(body, EmailCardBody) else None,
        message,
        card.created_at,
    )


@dataclass(frozen=True)
class _BatchLifecycle:
    database: sqlite3.Connection
    connected: list[Connection]
    aside: dict[str, float]
    stuck: set[str]
    checking: set[str]
    returned: dict[str, tuple[float, str]]


def _lifecycle_for(
    batch: _BatchLifecycle,
    card: Card,
    view: ApprovalCard,
    heading: str | None,
) -> CardLifecycle:
    checking = card.id in batch.checking
    problem = None if checking else _to_the_rep(card.problem)
    match card.status:
        case "pending":
            mark = batch.returned.get(card.id)
            return PendingLifecycle(
                set_aside_until=batch.aside.get(card.id),
                failed_before=FailedBefore(at=mark[0], connection_id=mark[1]) if mark else None,
                problem=problem,
            )
        case "sending":
            return SendingLifecycle(
                decided_at=card.decided_at,
                decided_by=card.decided_by,
                checking=checking,
                problem=problem,
                always_allowed=held_actions.always_allowed(batch.database, card),
            )
        case "sent":
            link_app = _link_app(card, view, batch.connected) if card.result_link else None
            return SentLifecycle(
                decided_at=card.decided_at,
                decided_by=card.decided_by,
                link=card.result_link,
                link_app=link_app,
                result_id=card.result_id,
                provider_accepted=card.outcome.get("provider_accepted") if card.outcome else None,
                problem=problem,
                always_allowed=held_actions.always_allowed(batch.database, card),
            )
        case "failed":
            is_stuck = card.id in batch.stuck
            return FailedLifecycle(
                decided_at=card.decided_at,
                decided_by=card.decided_by,
                problem=problem,
                stopped_on=stopped_sentence(
                    card.kind, card.status, connection_of(card, batch.connected), heading
                ),
                stuck=is_stuck,
                set_aside_until=batch.aside.get(card.id) if is_stuck else None,
            )
        case "unknown":
            return UnknownLifecycle(
                decided_at=card.decided_at,
                decided_by=card.decided_by,
                checking=checking,
                problem=problem,
            )
        case "dismissed":
            return DismissedLifecycle(
                decided_at=card.decided_at,
                decided_by=card.decided_by,
                problem=problem,
                allow_next_time=expired_cards.allow_next_time(batch.database, card),
            )


def _session_meta(
    database: sqlite3.Connection, cards: list[Card]
) -> tuple[set[str], dict[str, sessions.Source], dict[str, WorkArea]]:
    session_ids = sorted({card.session_id for card in cards})
    return (
        sessions.in_chats(database, session_ids),
        sessions.sources(database, session_ids),
        chat_areas.areas(database, [c.session_id for c in cards if c.area is None]),
    )


def _pending_meta(
    database: sqlite3.Connection, cards: list[Card]
) -> tuple[dict[str, dict[str, Any]], dict[str, tuple[float, str]]]:
    pending = [c.id for c in cards if c.status == "pending"]
    return card_redrafts.redrafted_from(database, pending), returned_cards.marks(database, pending)


def _cards_viewed(
    database: sqlite3.Connection,
    cards: list[Card],
    connected: list[Connection],
    *,
    now: float,
    in_play: dict[str, financial_accounting.InPlay] | None,
) -> list[ApprovalCard]:
    card_ids = [card.id for card in cards]
    worths = card_worth.worth_of_cards(database, card_ids)
    aside = approval_attention.until(database, card_ids)
    stuck = failed_cards.stuck(database, [c.id for c in cards if c.status == "failed"])
    sending = APPROVALS.group("sending_or_unknown")
    checking = checked_tries.checking(database, [c.id for c in cards if c.status in sending])
    apps = _apps(connected)
    own = frozenset(c.address.lower() for c in connected)
    named = _names(cards)
    figures = financial.views(database, ["approval:" + cid for cid in card_ids], in_play)
    in_chats, session_sources, session_areas = _session_meta(database, cards)
    redrafted, returned = _pending_meta(database, cards)
    withdrawn = card_outcomes.endings(database, cards)
    spoken_counts = spoken_approvals.counts(database) if cards else {}
    batch = _BatchLifecycle(database, connected, aside, stuck, checking, returned)
    viewed: list[ApprovalCard] = []
    for card in cards:
        execution_id = _execution_id(database, card)
        owner = execution_cards.find(database, execution_id) if execution_id else None
        worth, financial_value, category, reason = _money(
            database, card, owner, worths.get(card.id), figures.get("approval:" + card.id)
        )
        view = card_view(
            card,
            CardContext(
                value=worth,
                acts_from=_acts_from(card, connected),
                name_of=named,
                own=own,
                paused_by=paused_by_rule(database, card),
                apps=apps,
            ),
        )
        reads = view_of(card.kind)
        action = reads.action(card, apps) if reads.action else None
        heading = (action.heading if action else "") or reads.heading(view, named)
        lifecycle = _lifecycle_for(batch, card, view, heading)
        shown = view.model_copy(
            update={
                "lifecycle": lifecycle,
                "financial": FinancialView(**financial_value) if financial_value else None,
                "execution_id": execution_id,
                "own_work": _own_work(database, card),
                "ends": card_ends.of(database, execution_id)
                if execution_id and card.status == "pending"
                else None,
                "urgency": _card_urgency(database, owner, card, stuck, now),
                "place": "approvals"
                if card.payload.get("place_in_approvals")
                else ("chat" if card.session_id in in_chats else "approvals"),
                "area": (resolved_area := card.area or session_areas.get(card.session_id)),
                "review_problem": review_problem(database, card, now),
                "category": financial_value["category"]
                if financial_value and financial_value["category"]
                else ("save" if card.payload.get("category") == "save" else category),
                "category_reason": financial_value["assessment"]["reason"]
                if financial_value and financial_value["assessment"]
                else reason,
                "about": card_about.about(database, owner) if owner else None,
                "changed_in_revision": _changed_in_revision(card, redrafted.get(card.id))
                if card.status == "pending"
                else [],
                "spoken_confirm": SpokenConfirm(question=question(view))
                if not view.click_only and spoken_counts.get(card.kind, 0) < 3
                else None,
                "body": _body_with_mailbox(view, card, connected),
                "group": card_groups.group_of(
                    database, card, area=resolved_area, source=session_sources.get(card.session_id)
                ),
                **draft_fields(database, card),
                "pause_source": pause_source(database, card),
                **_routine_title(database, card),
            }
        )
        decided = card_outcome(card, withdrawn.get(card.id))
        viewed.append(shown.model_copy(update={"outcome": outcome_view(shown, decided)}))
    return viewed


def _card_urgency(
    database: sqlite3.Connection,
    owner: execution_cards.Card | None,
    card: Card,
    stuck: set[str],
    now: float,
) -> card_urgency.Urgency | None:
    if owner is None or (card.status != "pending" and card.id not in stuck):
        return None
    return card_urgency.of(database, owner, now=now)


def _changed_in_revision(card: Card, redrafted_from: JsonObject | None) -> list[str]:
    before = card.revised_from or redrafted_from
    if before is None:
        return []
    return [
        name
        for name in facts(card.kind).revised_fields
        if card.payload.get(name) != before.get(name)
    ]


def _routine_title(database: sqlite3.Connection, card: Card) -> dict[str, object]:
    tool = current_name(str(card.payload.get("tool")))
    if card.kind != "auto_review.action" or tool not in {UPDATE_ROUTINE, "routine_manage"}:
        return {}
    arguments = cast(dict[str, Any], card.payload.get("arguments") or {})
    routine_id = arguments.get("id") if tool == UPDATE_ROUTINE else arguments.get("routine_id")
    routine = routines.find(database, routine_id) if isinstance(routine_id, str) else None
    return {"heading": auto_review_title(card, routine.name if routine else None)}


def _execution_id(database: sqlite3.Connection, card: Card) -> str | None:
    task = action_reviews.task_for(database, card.id)
    return execution_cards.owning_card(database, task.id) if task else None


def _own_work(database: sqlite3.Connection, card: Card) -> bool:
    task = action_reviews.task_for(database, card.id)
    return task is not None and execution_cards.own_work_card(database, task.id) is not None


def _category(
    owner: execution_cards.Card | None, worth: Worth | None
) -> tuple[ProductivityCategory, str]:
    if owner and owner.chosen_category:
        return cast(ProductivityCategory, owner.chosen_category), owner.category_reason
    if worth is not None:
        return worth.book, worth.how
    return "answer", ""


def _money(
    database: sqlite3.Connection,
    card: Card,
    owner: execution_cards.Card | None,
    worth: Worth | None,
    financial_value: dict[str, Any] | None,
) -> tuple[Worth | None, dict[str, Any] | None, ProductivityCategory, str]:
    if not payment_tags.pays(card.kind, card.payload):
        return worth, financial_value, *_category(owner, worth)
    category, reason = _category(owner, None)
    financial_value, category = _as_payment(database, financial_value, category, owner)
    return None, financial_value, category, reason


def _as_payment(
    database: sqlite3.Connection,
    financial_value: dict[str, Any] | None,
    category: ProductivityCategory,
    owner: execution_cards.Card | None,
) -> tuple[dict[str, Any] | None, ProductivityCategory]:
    if financial_value and financial_value["category"]:
        figure = financial_value["amount_cents"] is not None and bool(financial_value["currency"])
        shown = payment_tags.tag(financial_value["category"], figure=figure)
        return {**financial_value, "category": shown}, shown
    estimated = owner is not None and card_estimates.find(database, owner.task_id) is not None
    return financial_value, payment_tags.tag(category, figure=estimated)


def _names(cards: list[Card]) -> NameOf:
    reached = [each for card in cards for each in recipients(card.kind, card.payload, card.account)]
    found = {address: address for address in reached} | rolodex_people.names_of(reached)

    def name_of(address: str) -> str:
        if address not in found:
            found[address] = rolodex_people.name_of(address) or address
        return found[address]

    return name_of


def _acts_from(card: Card, connected: list[Connection]) -> str | None:
    if facts(card.kind).names_account_in_body:
        return None
    own = next((c for c in connected if c.id == card.connection_id), None)
    if own is None:
        return None
    providers = facts(card.kind).account_providers
    alike = set(providers) if own.provider in providers else {own.provider}
    return card.account if sum(c.provider in alike for c in connected) > 1 else None


_OPENS_IN: dict[tuple[str, str], str] = {
    ("calendar.change", "google"): "Google Calendar",
    ("calendar.change", "microsoft"): "Outlook",
}


def _mailbox(card: Card, connected: list[Connection]) -> str | None:
    own = next((c for c in connected if c.id == card.connection_id), None)
    return email_draft_saves.mailbox_name(own.provider) if own else None


def _body_with_mailbox(view: ApprovalCard, card: Card, connected: list[Connection]) -> CardBody:
    if not isinstance(view.body, EmailCardBody):
        return view.body
    mailbox = _mailbox(card, connected)
    reply_link = view.body.email.reply_link or card_bodies.reply_link_of(
        card.payload, card.account, mailbox=mailbox
    )
    return view.body.model_copy(
        update={
            "email": view.body.email.model_copy(
                update={"mailbox": mailbox, "reply_link": reply_link}
            )
        }
    )


def _link_app(card: Card, view: ApprovalCard, connected: list[Connection]) -> str | None:
    if card.kind == "slack.send":
        return "Slack"
    if isinstance(view.body, CrmCardBody):
        return view.body.crm.crm
    if isinstance(view.body, ToolActionCardBody):
        return view.body.tool_action.app
    if card.kind == "email.send":
        return _mailbox(card, connected)
    own = next((c for c in connected if c.id == card.connection_id), None)
    return _OPENS_IN.get((card.kind, own.provider)) if own else None


def card_viewed(database: sqlite3.Connection, card: Card, *, now: float) -> ApprovalCard:
    [viewed] = cards_viewed(database, [card], now=now)
    return viewed


def waiting_out(view: ApprovalCard, card: Card, limited: CardRateLimited) -> ApprovalCard:
    """`card`'s `view` while its send waits out the provider's rate limit (`limited`)."""
    lifecycle = (
        view.lifecycle.model_copy(update={"rate_limited": limited})
        if isinstance(view.lifecycle, SendingLifecycle)
        else view.lifecycle
    )
    shown = view.model_copy(update={"lifecycle": lifecycle})
    return shown.model_copy(update={"outcome": outcome_view(shown, card_outcome(card))})


def review_problem(database: sqlite3.Connection, card: Card, now: float) -> str | None:
    """Retaining a draft does not renew changed task/source authority or promise it can send."""
    if card.status not in APPROVALS.group("pending_or_failed"):
        return None
    try:
        action_reviews.check(database, card.id, now=now)
    except AuthorityChanged as error:
        return f"{error} Your draft is kept here."
    return None


def action_headings(cards: list[Card]) -> dict[str, str | None]:
    """Uncut plain action phrases, with people's names resolved once for the batch."""
    named = _names(cards)
    headings: dict[str, str | None] = {}
    for card in cards:
        reads = view_of(card.kind)
        action = reads.action(card, {}) if reads.action else None
        view = card_view(card, CardContext(name_of=named))
        headings[card.id] = (action.heading if action else "") or reads.heading(view, named)
    return headings
