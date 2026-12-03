"""What became of a card, as the user sees it (`ApprovalCard.outcome`): what the engine decided
from its stored state (`store.card_outcomes`), with what its view knows besides (a rate limit,
Atlas checking whether it went, a paid quote's work still going, a stuck card, Always allow), in
the words its pill and settled line say and its yes word in each form (`yes_forms`). The app
draws these; it never reads them out of `problem`."""

from dataclasses import dataclass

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
# An expired card's line, by how long it waited: a card about the user's Mac waits 10 minutes,
# any other 30 (`chat_approvals`).
_EXPIRED: dict[float, str] = {
    600: "No answer in 10 minutes, so nothing ran",
    1800: "No answer in 30 minutes, so Atlas didn't do this",
}
_RULE_AFTER_SEND = {
    "added": "Added to your Allow rules",
    "not_sent": "Not added to your Allow rules, as it didn't send",
    "not_saved": "Not added: your Allow rules are full",
}
# A card the user chose to send themselves, at each stage of its hand-over: its pill's word and
# the line under its title (Send it myself's own words: "sending"). A Hand back says nothing of
# whether the page went, so the card claims no send: Atlas's check says it in the chat.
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
    """Where the card stands and its words, before its yes forms and reason join them."""

    state: CardOutcomeState
    word: str | None
    why: str | None = None
    detail: str | None = None


def outcome_view(view: ApprovalCard, decided: Outcome) -> CardOutcome:
    """`view`'s outcome: `decided` (`card_outcome`), with what the view knows besides."""
    pressed = _pressed(view)
    # Gone through, the yes the user pressed as the engine names it: a message's Send (a Slack
    # channel's too), a website's own button, an "Add rule?" card's Add rule, an invite's Book or
    # Accept.
    yes = YesForms(
        under_way=under_way(pressed),
        went=went_through(pressed),
        not_went=_failed_word(view, pressed),
    )
    limited = view.rate_limited if view.status == "sending" else None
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
    status = view.status
    if status == "pending":
        return _Line("waiting", None)
    if status == "sending" and view.rate_limited:
        return _Line("working", None, f"{view.rate_limited.provider} is rate limiting.")
    if view.checking:
        return _Line("working", "Checking…", _checking_line(view))
    # The engine's own words for what it is doing (a save to the mailbox's Drafts) never claim a
    # send.
    if status == "sending":
        return _Line("working", "Working…" if view.problem else f"{yes.under_way}…", view.problem)
    if status == "unknown":
        return _Line("cant_tell", "Couldn't confirm", view.problem or CANT_TELL)
    if status == "sent" and view.quote and _quote_going(view.quote):
        return _Line("working", "Getting ready…" if view.quote.receipt else "Working…")
    if status == "failed":
        # A stuck card stays whole, with Try again: no settled line.
        detail = None if view.stuck else _parts(view.problem, _rule_after_send(view))
        return _Line("failed", yes.not_went, view.stopped_on or view.problem, detail)
    if status == "sent":
        return _went(view, yes)
    return _closed(view, decided)


def _went(view: ApprovalCard, yes: YesForms) -> _Line:
    accepted = (
        f"{view.provider_accepted} accepted it · delivery not yet verified"
        if view.provider_accepted
        else None
    )
    app = view.mac_app.app if view.mac_app else None
    held = facts(view.kind).family == "held_action"
    if app and view.always_allowed:
        return _Line("went", "Always allowed", accepted, f"Turn {app} off in Settings")
    if app:
        return _Line("went", "Allowed", accepted, f"{app} for this request")
    if accepted:
        return _Line("went", "Sent", accepted, accepted)
    if held and view.always_allowed:
        return _Line("went", "Always allowed", None, view_of(view.kind).held.always_kept(view))
    if held and facts(view.kind).handed_on:
        return _Line("went", yes.went, None, view.summary)
    if held:
        return _Line("went", "Allowed once" if view.always_allow else "Allowed", None, view.summary)
    if facts(view.kind).messages_someone:
        to = ", ".join(view.email.to) if view.email else ""
        return _Line("went", yes.went, None, _parts(to or view.summary, _rule_after_send(view)))
    return _Line("went", yes.went, None, _after_its_yes(view.summary, view.yes_word))


def _closed(view: ApprovalCard, decided: Outcome) -> _Line:
    """A dismissed card: the user said no, Atlas withdrew it, it was saved to Drafts, or the user
    chose to send it themselves."""
    app = view.mac_app.app if view.mac_app else None
    if app and view.decided_by:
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
    return _Line("withdrawn", "Withdrawn", None, view.problem or view.summary)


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
    """The yes whose forms the outcome says: the one the card shows, but for a held action a
    provider takes on (a launch), whose Allow says its kind's own yes ("Launch"): the model hears
    the provider accepted it (`harness.approval_outcomes`), so the user sees it launch."""
    kind = facts(view.kind)
    return yes_word(view) if kind.family == "held_action" and kind.handed_on else view.yes_word


def _failed_word(view: ApprovalCard, pressed: str) -> str:
    """A yes that failed with nothing gone: a held action "Failed", any other its yes not gone
    through ("Didn't send", "Didn't book", a launch's "Didn't launch")."""
    kind = facts(view.kind)
    held = kind.family == "held_action" and not kind.handed_on
    return "Failed" if held else not_through(pressed)


def _checking_line(view: ApprovalCard) -> str:
    """What Atlas is checking while it looks whether a checked send went."""
    if view.status == "sending":
        return "Atlas is checking whether the last try went through before it tries again."
    return "Atlas is checking whether it went through."


def _quote_going(quote: SalesQuote) -> bool:
    """A paid quote's work still going: no receipt yet, or the mailboxes it bought still getting
    ready."""
    ready = quote.mailboxes_ready
    return not quote.receipt or (ready is not None and ready.ready < ready.of)


def _rule_after_send(view: ApprovalCard) -> str | None:
    """What became of the rule a draft's Send carried, or of the person a text's Always allow
    carried, once the send settled; None while it goes, or when it carried neither."""
    person = view.allowed_recipient_outcome
    if person and person != "on_send":
        return _PERSON_AFTER_SEND[person]
    rule = view.draft_rule_outcome
    return _RULE_AFTER_SEND[rule] if rule and rule != "on_send" else None


def _after_its_yes(summary: str, yes_word: str) -> str:
    """A card's summary beside the pill saying its yes went: without the words of its yes the pill
    already says ("Declined · Contoso review", not "Declined · Decline Contoso review"; "Added
    rule · Ask first: …", not "Added rule · Add rule to Ask first: …")."""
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
    """A settled line's detail: its parts that say something, " · " between them."""
    return " · ".join(part for part in parts if part) or None
