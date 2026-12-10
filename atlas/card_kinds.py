"""The closed list of card kinds (`CardKind`) and each kind's facts, one record per kind
(`facts`): the facts that are one value per kind and that the store, approvals, tools, harness and
API all read. A leaf, so every layer may import it."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal, assert_never, cast, get_args

type CardKind = Literal[
    "email.send",
    "calendar.change",
    "google.request",
    "microsoft.request",
    "slack.send",
    "crm.change",
    "notes.append",
    "imessage.send",
    "credits.spend",
    "instantly.send",
    "browser.send",
    "app.launch",
    "finance.write",
    "finance.buy",
    "tool.action",
    "sales.quote",
    "rule.change",
    "auto_review.action",
    "mac_app.use",
    "screen_control.lease",
    "skill.save",
    "lessons.offer",
]

AUTO_REVIEW_CARD: CardKind = "auto_review.action"

# How a chat card holds the turn (docs/adr/2026-10-30-chat-cards-follow-one-card-workflow.md): a
# draft doesn't; a held action and a payment do; a rule's every press wakes Atlas.
type Family = Literal["draft", "held_action", "payment", "rule", "atlas_own"]


@dataclass(frozen=True, kw_only=True)
class KindFacts:
    family: Family
    trail_origin: str
    # A draft's name as the wake after its Send names it ("email draft").
    draft_name: str | None = None
    # A spoken approve never decides it, only a click: a misheard word must never spend or widen
    # (docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md).
    click_only: bool = False
    # A provider takes its effect and delivers it: done means the provider accepted it.
    handed_on: bool = False
    # Its yes sends someone a message: once it went its card's line names who it reached.
    messages_someone: bool = False
    # The connector on the user's Mac that carries it out ("apple_notes"); its connection_id is
    # the Device's id, its account the Device's name.
    mac_app: str | None = None
    # The provider whose API an exact request card calls.
    request_provider: str | None = None
    # The providers whose connection it acts through, the card's account that connection's (an
    # email goes from a Google or Microsoft mailbox); empty when it acts in an app its body names.
    account_providers: tuple[str, ...] = ()
    # Its yes launches a campaign, which reaches many people.
    launches_campaign: bool = False
    # Its yes carries out an app's own action, such as a post to Buffer: with a message or a
    # campaign, what Marketing's Going out lists.
    publishes: bool = False
    # Its body already says where it acts (a website, a campaign's sending accounts, a money
    # app, a purchase, a provider request, a note or text on the Mac), so the card names no
    # account.
    names_account_in_body: bool = False
    # The connector action whose permission level fences it; None when its payload decides
    # (`action_permissions`), or it has none.
    permission_tool: str | None = None
    # What went out stays on the user's own things (their notes).
    stays_with_the_user: bool = False
    # Written to people by address or number (`card_recipients.recipients`), whom the Rolodex's
    # Left out keeps it from: its yes is refused for someone Left out.
    writes_to_people: bool = False
    # Its yes carries on the work that proposed it (`action_reviews.carries_on_waiting`); every
    # other kind's yes runs its own stored action.
    carries_on: bool = False
    # Its money goes out: it pays, so its tag is never Grow (`payment_tags`).
    money_goes_out: bool = False
    # On the way to the work rather than the work: its going keeps no promise (`promise_states`).
    on_the_way: bool = False
    # It reaches people or spends money, so it is never a Subagent's to carry out in scope
    # (`stacked_sales`).
    kept_from_subagents: bool = False
    # What the user may change before approving it (`approvals.edited`); `files` is the
    # positions of the card's files that stay.
    editable: frozenset[str] = frozenset()
    # The fields its card marks as changed by a revision, in the card's order, by payload names.
    revised_fields: tuple[str, ...] = ()
    # What words can change on it, said to the model (`revising`); None when words change nothing.
    revised_in_words: str | None = None
    # Where its payload keeps the files it sends (`card_files`).
    files_field: str | None = None


def _record(kind: CardKind) -> KindFacts:
    match kind:
        case "email.send" | "calendar.change" | "slack.send" | "imessage.send" | "browser.send":
            return _draft_facts(kind)
        case "google.request" | "microsoft.request":
            return _request_facts(kind)
        case (
            "crm.change"
            | "notes.append"
            | "instantly.send"
            | "app.launch"
            | "tool.action"
            | "auto_review.action"
            | "mac_app.use"
            | "screen_control.lease"
        ):
            return _held_action_facts(kind)
        case "credits.spend" | "finance.write" | "finance.buy":
            return _payment_facts(kind)
        case "sales.quote":
            return KindFacts(
                family="atlas_own",
                trail_origin="sales.quote",
                click_only=True,
                carries_on=True,
                money_goes_out=True,
                on_the_way=True,
                revised_in_words=(
                    "a quote for Atlas's own sales work: who it's for, how many at most for each"
                    " step (0 leaves a step out), for a campaign how many emails each person gets"
                    " over how many days, and for Atlas mailboxes how many and for how many"
                    " months; Atlas prices it"
                ),
            )
        case "rule.change":
            return KindFacts(
                family="rule", trail_origin="rule.change", click_only=True, on_the_way=True
            )
        case "skill.save":
            return KindFacts(family="atlas_own", trail_origin="skill.save")
        case "lessons.offer":
            return KindFacts(family="atlas_own", trail_origin="lessons.offer", click_only=True)
        case _:
            assert_never(kind)


def _draft_facts(
    kind: Literal["email.send", "calendar.change", "slack.send", "imessage.send", "browser.send"],
) -> KindFacts:
    match kind:
        case "email.send":
            return KindFacts(
                family="draft",
                draft_name="email draft",
                trail_origin="email_draft",
                messages_someone=True,
                handed_on=True,
                account_providers=("google", "microsoft"),
                permission_tool="SendEmail",
                writes_to_people=True,
                kept_from_subagents=True,
                editable=frozenset({"to", "cc", "bcc", "subject", "body", "files"}),
                revised_fields=("to", "cc", "bcc", "subject", "body", "attachments"),
                revised_in_words="an email: its subject and body",
                files_field="attachments",
            )
        case "calendar.change":
            return KindFacts(
                family="draft",
                draft_name="calendar",
                trail_origin="calendar",
                account_providers=("google", "microsoft"),
                permission_tool="EditCalendarEvent",
                writes_to_people=True,
                editable=frozenset(
                    {"title", "start", "end", "attendees", "location", "description"}
                ),
                revised_fields=("title", "start", "end", "attendees", "location", "description"),
                revised_in_words=(
                    "a calendar invite: its title, start and end, location and description"
                ),
            )
        case "slack.send":
            return KindFacts(
                family="draft",
                draft_name="Slack message",
                trail_origin="slack",
                messages_someone=True,
                handed_on=True,
                account_providers=("slack",),
                permission_tool="SendSlackMessage",
                editable=frozenset({"text", "files"}),
                revised_fields=("text", "files"),
                revised_in_words="a Slack message",
                files_field="files",
            )
        case "imessage.send":
            return KindFacts(
                family="draft",
                draft_name="text",
                trail_origin="imessage.send",
                messages_someone=True,
                handed_on=True,
                mac_app="imessage",
                names_account_in_body=True,
                permission_tool="SendIMessage",
                writes_to_people=True,
                editable=frozenset({"text", "files"}),
                revised_fields=("text", "files"),
                revised_in_words="a text message",
                files_field="files",
            )
        case "browser.send":
            return KindFacts(
                family="draft",
                draft_name="website",
                trail_origin="browser.send",
                messages_someone=True,
                handed_on=True,
                names_account_in_body=True,
                editable=frozenset({"fields"}),
                revised_in_words="the text fields of a form on a website, by label",
            )
        case _:
            assert_never(kind)


def _request_facts(kind: Literal["google.request", "microsoft.request"]) -> KindFacts:
    match kind:
        case "google.request":
            return KindFacts(
                family="held_action",
                trail_origin="google.request",
                request_provider="google",
                account_providers=("google",),
                names_account_in_body=True,
                permission_tool="RunGoogleMethod",
            )
        case "microsoft.request":
            return KindFacts(
                family="held_action",
                trail_origin="microsoft.request",
                request_provider="microsoft",
                account_providers=("microsoft",),
                names_account_in_body=True,
                permission_tool="RunMicrosoftMethod",
            )
        case _:
            assert_never(kind)


def _held_action_facts(
    kind: Literal[
        "crm.change",
        "notes.append",
        "instantly.send",
        "app.launch",
        "tool.action",
        "auto_review.action",
        "mac_app.use",
        "screen_control.lease",
    ],
) -> KindFacts:
    match kind:
        case "crm.change":
            return KindFacts(
                family="held_action",
                trail_origin="crm",
                permission_tool="EditCrmRecord",
                editable=frozenset(
                    {
                        "stage",
                        "amount",
                        "close_date",
                        "next_step",
                        "title",
                        "phone",
                        "company",
                        "note",
                    }
                ),
                revised_in_words=(
                    "a change to a CRM record: each field's new value, and the note it adds"
                ),
            )
        case "notes.append":
            return KindFacts(
                family="held_action",
                trail_origin="notes.append",
                mac_app="apple_notes",
                names_account_in_body=True,
                permission_tool="MacWriteNotes",
                stays_with_the_user=True,
                editable=frozenset({"text"}),
                revised_fields=("text",),
                revised_in_words="words to add to a note in Apple Notes",
            )
        case "instantly.send":
            return KindFacts(
                family="held_action",
                trail_origin="instantly",
                handed_on=True,
                launches_campaign=True,
                names_account_in_body=True,
                permission_tool="LaunchInstantlyCampaign",
                kept_from_subagents=True,
            )
        case "app.launch":
            return KindFacts(
                family="held_action",
                trail_origin="app.launch",
                handed_on=True,
                launches_campaign=True,
                kept_from_subagents=True,
            )
        case "tool.action":
            return KindFacts(family="held_action", trail_origin="tool.action", publishes=True)
        case "auto_review.action":
            return KindFacts(family="held_action", trail_origin="auto_review.action")
        case "mac_app.use":
            return KindFacts(
                family="held_action",
                trail_origin="mac_app.use",
                carries_on=True,
                on_the_way=True,
            )
        case "screen_control.lease":
            return KindFacts(
                family="held_action",
                trail_origin="screen_control.lease",
                click_only=True,
                carries_on=True,
                on_the_way=True,
            )
        case _:
            assert_never(kind)


def _payment_facts(kind: Literal["credits.spend", "finance.write", "finance.buy"]) -> KindFacts:
    match kind:
        case "credits.spend":
            return KindFacts(
                family="payment",
                trail_origin="spend",
                click_only=True,
                money_goes_out=True,
                on_the_way=True,
                kept_from_subagents=True,
                editable=frozenset({"count"}),
                revised_in_words="a credits spend: how many on the prospect list it covers",
            )
        case "finance.write":
            return KindFacts(
                family="payment",
                trail_origin="spend",
                click_only=True,
                names_account_in_body=True,
                permission_tool="ProposeFinanceChange",
            )
        case "finance.buy":
            return KindFacts(
                family="payment",
                trail_origin="spend",
                click_only=True,
                names_account_in_body=True,
                permission_tool="RequestCardPurchase",
                money_goes_out=True,
            )
        case _:
            assert_never(kind)


KINDS = cast(tuple[CardKind, ...], get_args(CardKind.__value__))
_FACTS: dict[CardKind, KindFacts] = {kind: _record(kind) for kind in KINDS}


def facts(kind: CardKind) -> KindFacts:
    return _FACTS[kind]


def kinds_where(test: Callable[[KindFacts], object]) -> frozenset[CardKind]:
    """The kinds whose facts pass `test`, such as `lambda facts: facts.click_only`."""
    return frozenset(kind for kind, each in _FACTS.items() if test(each))


def in_family(*families: Family) -> frozenset[CardKind]:
    return kinds_where(lambda each: each.family in families)


def request_kind(provider: str) -> CardKind:
    """The exact request card of `provider`'s API; KeyError for a provider with none."""
    found: list[CardKind] = [
        kind for kind, each in _FACTS.items() if each.request_provider == provider
    ]
    if not found:
        raise KeyError(provider)
    return found[0]
