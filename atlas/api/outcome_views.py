"""What became of a card, as the user sees it (`ApprovalCard.outcome`)."""

from dataclasses import dataclass

from atlas.api.contracts.approval_bodies import EmailCardBody, MacAppCardBody, QuoteCardBody
from atlas.api.contracts.approval_lifecycle import (
    DismissedLifecycle,
    FailedLifecycle,
    PendingLifecycle,
    SendingLifecycle,
    SentLifecycle,
    UnknownLifecycle,
)
from atlas.api.contracts.approval_quotes import SalesQuote
from atlas.api.contracts.approvals import ApprovalCard
from atlas.api.contracts.card_outcome import (
    CardOutcome,
    CardOutcomeReason,
    CardOutcomeState,
    OutcomeCancelled,
    OutcomeExpired,
    OutcomeRateLimited,
    OutcomeSavedToDrafts,
    OutcomeSavingToDrafts,
    YesForms,
)
from atlas.api.kind_views import view_of, yes_word
from atlas.api.yes_forms import not_through, under_way, went_through
from atlas.card_kinds import facts
from atlas.store.card_outcomes import (
    Cancelled,
    Expired,
    Outcome,
    Reason,
    SavedToDrafts,
    SavingToDrafts,
    SentYourself,
)

CANT_TELL = "Check whether it went through before trying again."
_EXPIRED: dict[float, str] = {
    600: "No answer in 10 minutes, so nothing ran",
    1800: "No answer in 30 minutes, so Atlas didn't do this",
}
_RULE_AFTER_SEND = {
    "added": "Added to your Allow rules",
    "not_sent": "Not added to your Allow rules, as it didn't send",
    "not_saved": "Not added: your Allow rules are full",
}
_SENT_YOURSELF = {
    "holding": ("You're sending it", "Press Hand back on the Screen when you're done."),
    "done": ("Handed back", "Atlas checks whether it went and tells you here."),
    "skipped": ("Skipped", "You skipped it, so it may not have gone."),
    "closed": ("Screen closed", "You closed the Screen without handing back."),
    "unknown": ("Left to you", None),
}
_PERSON_AFTER_SEND = {
    "added": "Added to your allowed recipients",
    "not_sent": "Not added to your allowed recipients, as it didn't send",
}


@dataclass(frozen=True)
class _Line:
    state: CardOutcomeState
    word: str | None
    why: str | None = None
    detail: str | None = None


def outcome_view(view: ApprovalCard, decided: Outcome) -> CardOutcome:
    """`view`'s outcome: `decided` (`card_outcome`), with what the view knows besides."""
    pressed = _pressed(view)
    yes = YesForms(
        under_way=under_way(pressed),
        went=went_through(pressed),
        not_went=_failed_word(view, pressed),
    )
    limited = view.lifecycle.rate_limited if isinstance(view.lifecycle, SendingLifecycle) else None
    line = _line(view, decided, yes)
    reason = (
        OutcomeRateLimited(
            kind="rate_limited", provider=limited.provider, retry_at=limited.retry_at
        )
        if limited
        else _reason(decided.reason)
    )
    return CardOutcome(
        state=line.state, word=line.word, why=line.why, detail=line.detail, yes=yes, reason=reason
    )


def _line(view: ApprovalCard, decided: Outcome, yes: YesForms) -> _Line:
    match view.lifecycle:
        case PendingLifecycle():
            return _Line("waiting", None)
        case SendingLifecycle(rate_limited=limited) if limited is not None:
            return _Line("working", None, f"{limited.provider} is rate limiting.")
        case SendingLifecycle(checking=True):
            return _Line("working", "Checking…", _checking_line(view))
        case SendingLifecycle(problem=problem):
            return _Line("working", "Working…" if problem else f"{yes.under_way}…", problem)
        case UnknownLifecycle(checking=True):
            return _Line("working", "Checking…", _checking_line(view))
        case UnknownLifecycle(problem=problem):
            return _Line("cant_tell", "Couldn't confirm", problem or CANT_TELL)
        case SentLifecycle() as sent:
            return _sent_line(view, sent, yes)
        case FailedLifecycle(stuck=stuck, problem=problem, stopped_on=stopped_on):
            detail = None if stuck else _parts(problem, _rule_after_send(view))
            return _Line("failed", yes.not_went, stopped_on or problem, detail)
        case DismissedLifecycle() as dismissed:
            return _closed(view, dismissed, decided)


def _sent_line(view: ApprovalCard, sent: SentLifecycle, yes: YesForms) -> _Line:
    if isinstance(view.body, QuoteCardBody) and view.body.quote and _quote_going(view.body.quote):
        return _Line("working", "Getting ready…" if view.body.quote.receipt else "Working…")
    return _went(view, sent, yes)


def _went(view: ApprovalCard, sent: SentLifecycle, yes: YesForms) -> _Line:
    accepted = (
        f"{sent.provider_accepted} accepted it · delivery not yet verified"
        if sent.provider_accepted
        else None
    )
    app = view.body.mac_app.app if isinstance(view.body, MacAppCardBody) else None
    held = facts(view.kind).family == "held_action"
    if app and sent.always_allowed:
        return _Line("went", "Always allowed", accepted, f"Turn {app} off in Settings")
    if app:
        return _Line("went", "Allowed", accepted, f"{app} for this request")
    if accepted:
        return _Line("went", "Sent", accepted, accepted)
    if held and sent.always_allowed:
        return _Line("went", "Always allowed", None, view_of(view.kind).held.always_kept(view))
    if held and facts(view.kind).handed_on:
        return _Line("went", yes.went, None, view.summary)
    if held:
        return _Line("went", "Allowed once" if view.always_allow else "Allowed", None, view.summary)
    if facts(view.kind).messages_someone:
        to = ", ".join(view.body.email.to) if isinstance(view.body, EmailCardBody) else ""
        return _Line("went", yes.went, None, _parts(to or view.summary, _rule_after_send(view)))
    return _Line("went", yes.went, None, _after_its_yes(view.summary, view.yes_word))


def _closed(view: ApprovalCard, dismissed: DismissedLifecycle, decided: Outcome) -> _Line:
    app = view.body.mac_app.app if isinstance(view.body, MacAppCardBody) else None
    if app and dismissed.decided_by:
        return _Line("denied", "Not allowed", None, f"Atlas won't use {app}")
    match decided.reason:
        case SentYourself(stage=stage):
            word, why = _SENT_YOURSELF[stage]
            return _Line(decided.state, word, why, view.summary)
        case Expired(waited=waited):
            return _Line("expired", "Expired", None, _expired_line(waited))
        case Cancelled():
            return _Line("cancelled", "Cancelled by your new message", None, view.summary)
        case SavedToDrafts(mailbox=mailbox):
            return _Line("saved", "Saved", None, f"In your {mailbox} Drafts.")
        case SavingToDrafts() | None:
            pass
    if decided.state == "denied":
        return _Line("denied", "Denied", None, "Atlas won't do this")
    if decided.state == "dismissed":
        return _Line("dismissed", "Dismissed", None, view.summary)
    return _Line("withdrawn", "Withdrawn", None, dismissed.problem or view.summary)


def _reason(reason: Reason | None) -> CardOutcomeReason | None:
    match reason:
        case Expired(waited=waited):
            return OutcomeExpired(kind="expired", waited=waited)
        case Cancelled():
            return OutcomeCancelled(kind="new_message")
        case SavingToDrafts():
            return OutcomeSavingToDrafts(kind="saving_to_drafts")
        case SavedToDrafts(mailbox=mailbox):
            return OutcomeSavedToDrafts(kind="saved_to_drafts", mailbox=mailbox)
        case SentYourself() | None:
            return None


def _expired_line(waited: float | None) -> str:
    if waited in _EXPIRED:
        return _EXPIRED[waited]
    return "No answer in time, so Atlas didn't do this"


def _pressed(view: ApprovalCard) -> str:
    kind = facts(view.kind)
    return yes_word(view) if kind.family == "held_action" and kind.handed_on else view.yes_word


def _failed_word(view: ApprovalCard, pressed: str) -> str:
    kind = facts(view.kind)
    held = kind.family == "held_action" and not kind.handed_on
    return "Failed" if held else not_through(pressed)


def _checking_line(view: ApprovalCard) -> str:
    if view.status == "sending":
        return "Atlas is checking whether the last try went through before it tries again."
    return "Atlas is checking whether it went through."


def _quote_going(quote: SalesQuote) -> bool:
    ready = quote.mailboxes_ready
    return not quote.receipt or (ready is not None and ready.ready < ready.of)


def _rule_after_send(view: ApprovalCard) -> str | None:
    person = view.allowed_recipient_outcome
    if person and person != "on_send":
        return _PERSON_AFTER_SEND[person]
    rule = view.draft_rule_outcome
    return _RULE_AFTER_SEND[rule] if rule and rule != "on_send" else None


def _after_its_yes(summary: str, yes_word: str) -> str:
    words = summary.split(" ")
    said = 0
    for each in yes_word.split(" "):
        if said < len(words) - 1 and words[said].casefold() == each.casefold():
            said += 1
        else:
            break
    if said and words[said] == "to" and said < len(words) - 1:
        said += 1
    return " ".join(words[said:])


def _parts(*parts: str | None) -> str | None:
    return " · ".join(part for part in parts if part) or None
