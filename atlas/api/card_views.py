"""An approval card as the user sees it on the wire (`ApprovalCard`): its kind's own parts built
from its stored payload as its kind reads them (`kind_views`; a Quote card's with the Atlas
balance, price list and time now, and whether its Atlas mailboxes are ready: `quote_views`), the
heading Atlas wrote (or one from its fields), its title and keys as its kind reads them
(`held_actions.policy`), the account it names when that isn't the obvious one, its people as the
Rolodex knows them, its worth, what became of it (`outcome_views`) and its card group
(`card_groups`)."""

import sqlite3
from dataclasses import asdict
from typing import Any, cast

from atlas.api import card_about, card_bodies, card_ends, card_groups, expired_cards, held_actions
from atlas.api.action_views import ActionView
from atlas.api.auto_review_views import auto_review_title
from atlas.api.card_connections import connection_of
from atlas.api.card_scope import scope
from atlas.api.contracts.approvals import (
    ApprovalCard,
    CardRateLimited,
    FailedBefore,
    SpokenConfirm,
)
from atlas.api.contracts.financial import FinancialView
from atlas.api.contracts.worth import ProductivityCategory
from atlas.api.contracts.worth import Worth as WireWorth
from atlas.api.draft_mode import draft_fields, paused_by_rule
from atlas.api.held_policies import computer_of
from atlas.api.kind_views import CardContext, view_of, yes_key, yes_word
from atlas.api.outcome_views import outcome_view
from atlas.api.plain_headings import NameOf
from atlas.api.row_titles import TitleInput, cut, words
from atlas.api.spoken_questions import question
from atlas.api.stopped_on import sentence as stopped_sentence
from atlas.approvals import approvals, sales_quotes
from atlas.authority import AuthorityChanged
from atlas.card_kinds import facts
from atlas.store import (
    action_reviews,
    approval_attention,
    atlas_mailboxes,
    card_estimates,
    card_outcomes,
    card_redrafts,
    card_worth,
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
from atlas.tools.routines import UPDATE_ROUTINE
from atlas.tools.step_words import shown_summary


def _to_the_rep(problem: str | None) -> str | None:
    """A card's problem said to the rep: a provider's sentence written for the model ("The rep
    isn't in that Slack channel") as "You aren't in that Slack channel"."""
    if not problem:
        return problem
    return shown_summary(problem) or problem


# A card seen with nothing besides it.
_ALONE = CardContext()


def card_view(card: Card, context: CardContext = _ALONE) -> ApprovalCard:
    """The card as the user sees it in `context`: its kind's own parts, then its title and keys
    as its kind reads them (`kind_views`, `held_actions.policy`)."""
    reads = view_of(card.kind)
    action = reads.action(card, context.apps) if reads.action else None
    view = _parts(card, context, action)
    kind = reads.held
    # Atlas's heading speaks of the card as Atlas proposed it: once the user changes it, by edits
    # or in words, the card says what it does now from its fields.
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
    """The card with its kind's own parts (`kind_views`), before its title and keys."""
    reads = view_of(card.kind)
    parts = reads.body(card, context, action)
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
        edited=card.edited and reads.shows_edits,
        problem=_to_the_rep(card.problem),
        link=card.result_link,
        email=parts.get("email"),
        calendar=parts.get("calendar"),
        request=parts.get("request"),
        slack=parts.get("slack"),
        crm=parts.get("crm"),
        note=parts.get("note"),
        text_message=parts.get("text_message"),
        spend=parts.get("spend"),
        app_action=parts.get("app_action"),
        campaign=parts.get("campaign"),
        app_launch=parts.get("app_launch"),
        browser=parts.get("browser"),
        finance=parts.get("finance"),
        purchase=parts.get("purchase"),
        quote=parts.get("quote"),
        rule=parts.get("rule"),
        skill=parts.get("skill"),
        offer=parts.get("offer"),
        auto_review=parts.get("auto_review"),
        mac_app=parts.get("mac_app"),
        value=None if context.value is None else WireWorth(**asdict(context.value)),
        proposed_at=card.created_at,
        decided_at=card.decided_at,
        decided_by=card.decided_by,
        click_only=approvals.click_only(card.kind, card.payload),
        charge=card_bodies.charge(card.kind, card.payload),
        yes_word="",
        result_id=card.result_id,
        provider_accepted=card.outcome.get("provider_accepted")
        if card.status == "sent" and card.outcome
        else None,
        email_before=parts.get("email_before"),
        action_result=parts.get("action_result"),
        action_said=parts.get("action_said"),
        tool_action=parts.get("tool_action"),
    )


def cards_viewed(
    database: sqlite3.Connection,
    cards: list[Card],
    *,
    now: float,
    in_play: dict[str, financial_accounting.InPlay] | None = None,
) -> list[ApprovalCard]:
    """`cards` as the rep sees them `now`, each with the worth kept for it and the account it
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
    """Each connection's app as the user knows it, by its id (`CardContext.apps`)."""
    return {connection.id: connection.app_name for connection in connected}


def _title_input(card: Card, view: ApprovalCard) -> TitleInput:
    message = (
        view.slack.text
        if view.slack
        else view.email.body
        if view.email
        else view.text_message.text
        if view.text_message
        else None
    )
    return TitleInput(
        card.id,
        view.row_title,
        view.summary,
        view.email.subject if view.email else None,
        message,
        card.created_at,
    )


def _cards_viewed(
    database: sqlite3.Connection,
    cards: list[Card],
    connected: list[Connection],
    *,
    now: float,
    in_play: dict[str, financial_accounting.InPlay] | None,
) -> list[ApprovalCard]:
    worths = card_worth.worth_of_cards(database, [card.id for card in cards])
    aside = approval_attention.until(database, [card.id for card in cards])
    stuck = failed_cards.stuck(database, [card.id for card in cards if card.status == "failed"])
    checking = checked_tries.checking(
        database,
        [card.id for card in cards if card.status in APPROVALS.group("sending_or_unknown")],
    )
    apps = _apps(connected)
    # The user's own addresses, which a send's key never counts among who it reaches.
    own = frozenset(c.address.lower() for c in connected if not c.atlas_supplied)
    named = _names(cards)
    quoting = any(card.kind == "sales.quote" for card in cards)
    paying = sales_quotes.paying_now(database, now) if quoting else None
    ready = atlas_mailboxes.readiness(database) if quoting else {}
    figures = financial.views(database, ["approval:" + card.id for card in cards], in_play)
    in_chats = sessions.in_chats(database, sorted({card.session_id for card in cards}))
    areas = sessions.areas(database, (card.session_id for card in cards))
    redrafted = card_redrafts.redrafted_from(
        database, [card.id for card in cards if card.status == "pending"]
    )
    withdrawn = card_outcomes.endings(database, cards)
    returned = returned_cards.marks(database, [c.id for c in cards if c.status == "pending"])
    spoken_counts = spoken_approvals.counts(database) if cards else {}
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
                paying=paying,
                mailboxes_ready=ready.get(card.id),
                own=own,
                paused_by=paused_by_rule(database, card),
                apps=apps,
            ),
        )
        reads = view_of(card.kind)
        action = reads.action(card, apps) if reads.action else None
        heading = (action.heading if action else "") or reads.heading(view, named)
        stopped = stopped_sentence(card.kind, card.status, connection_of(card, connected), heading)
        shown = view.model_copy(
            update={
                "stopped_on": stopped,
                "failed_before": FailedBefore(at=mark[0], connection_id=mark[1])
                if (mark := returned.get(card.id))
                else None,
                "financial": FinancialView(**financial_value) if financial_value else None,
                "execution_id": execution_id,
                "own_work": _own_work(database, card),
                "ends": card_ends.of(database, execution_id)
                if execution_id and card.status == "pending"
                else None,
                "place": "chat" if card.session_id in in_chats else "approvals",
                "area": areas.get(card.session_id),
                "always_allowed": held_actions.always_allowed(database, card),
                "allow_next_time": expired_cards.allow_next_time(database, card),
                "review_problem": review_problem(database, card, now),
                "category": financial_value["category"]
                if financial_value and financial_value["category"]
                else category,
                "category_reason": financial_value["assessment"]["reason"]
                if financial_value and financial_value["assessment"]
                else reason,
                "about": card_about.about(database, owner) if owner else None,
                "set_aside_until": aside.get(card.id)
                if card.status == "pending" or card.id in stuck
                else None,
                "stuck": card.id in stuck,
                "changed_in_revision": _changed_in_revision(card, redrafted.get(card.id))
                if card.status == "pending"
                else [],
                "checking": card.id in checking,
                "spoken_confirm": SpokenConfirm(question=question(view))
                if not view.click_only and spoken_counts.get(card.kind, 0) < 3
                else None,
                # Not yet a reason to look themselves: Atlas is looking.
                "problem": None if card.id in checking else view.problem,
                "link_app": _link_app(card, view, connected) if view.link else None,
                "group": card_groups.group_of(database, card),
                **draft_fields(database, card),
                **_routine_title(database, card),
            }
        )
        decided = card_outcome(card, withdrawn.get(card.id))
        viewed.append(shown.model_copy(update={"outcome": outcome_view(shown, decided)}))
    return viewed


def _changed_in_revision(card: Card, redrafted_from: JsonObject | None) -> list[str]:
    """The fields `card` changed from its version before: the one its last change in words
    replaced, else the waiting card Atlas's newer draft replaced (`redrafted_from`)."""
    before = card.revised_from or redrafted_from
    if before is None:
        return []
    return [
        name
        for name in facts(card.kind).revised_fields
        if card.payload.get(name) != before.get(name)
    ]


def _routine_title(database: sqlite3.Connection, card: Card) -> dict[str, object]:
    """An Auto Review card for setting a saved routine going titled with the routine's name."""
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
    """Atlas's Grow, Save or Answer for its own work's card once it chose one, else the book of
    the deal the card reaches, else an Answer (a card the rep made in chat with no deal)."""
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
    """A card's worth, its research's figure and its tag with the tag's reason. A payment's only
    figure is the loss paying it avoids, which its research finds."""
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
    """A payment's research and tag as `payment_tags.tag` allows them, whichever chose the tag:
    its research's figure, else Atlas's own estimate beside its category (a finding kept before
    research was held to the rule reads so too)."""
    if financial_value and financial_value["category"]:
        figure = financial_value["amount_cents"] is not None and bool(financial_value["currency"])
        shown = payment_tags.tag(financial_value["category"], figure=figure)
        return {**financial_value, "category": shown}, shown
    estimated = owner is not None and card_estimates.find(database, owner.task_id) is not None
    return financial_value, payment_tags.tag(category, figure=estimated)


def _names(cards: list[Card]) -> NameOf:
    """How the user knows someone by their address: the name on their Rolodex page, else the
    address. The cards' recipients are read at once; any other address (a sender replied to)
    when asked."""
    reached = [each for card in cards for each in recipients(card.kind, card.payload, card.account)]
    found = {address: address for address in reached} | rolodex_people.names_of(reached)

    def name_of(address: str) -> str:
        if address not in found:
            found[address] = rolodex_people.name_of(address) or address
        return found[address]

    return name_of


def _acts_from(card: Card, connected: list[Connection]) -> str | None:
    """The account the card acts in, when the rep has more than one it could act in; None when
    it's the only one, or its body names it."""
    if facts(card.kind).names_account_in_body:
        return None
    own = next((c for c in connected if c.id == card.connection_id), None)
    if own is None:
        return None
    # An email could go from any of the user's Google or Microsoft mailboxes.
    providers = facts(card.kind).account_providers
    alike = set(providers) if own.provider in providers else {own.provider}
    return card.account if sum(c.provider in alike for c in connected) > 1 else None


# The app a sent card's link opens in, by the provider of the account it went from.
_OPENS_IN: dict[tuple[str, str], str] = {
    ("email.send", "google"): "Gmail",
    ("email.send", "microsoft"): "Outlook",
    ("calendar.change", "google"): "Google Calendar",
    ("calendar.change", "microsoft"): "Outlook",
}


def _link_app(card: Card, view: ApprovalCard, connected: list[Connection]) -> str | None:
    """The app the card's link opens in, for its Open in… key; None when the card doesn't say."""
    if card.kind == "slack.send":
        return "Slack"
    if view.crm is not None:
        return view.crm.crm
    if view.tool_action is not None:
        return view.tool_action.app
    own = next((c for c in connected if c.id == card.connection_id), None)
    return _OPENS_IN.get((card.kind, own.provider)) if own else None


def card_viewed(database: sqlite3.Connection, card: Card, *, now: float) -> ApprovalCard:
    [viewed] = cards_viewed(database, [card], now=now)
    return viewed


def waiting_out(view: ApprovalCard, card: Card, limited: CardRateLimited) -> ApprovalCard:
    """`card`'s `view` while its send waits out the provider's rate limit (`limited`)."""
    shown = view.model_copy(update={"rate_limited": limited})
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
