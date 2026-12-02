"""Labelled Cards logs for the Lessons review, each with what a good review does. A case is the
window's lines, LESSONS.md and the user's Preferences, Standing checks and removed lines as the
review reads them, and a check of the edits code kept (`store.lesson_rules.judged`)."""

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime

from atlas.memory.lessons import Add, Change, Evidence, Lesson, Lessons, Remove, Replace
from atlas.store.card_fates import Fate
from atlas.store.cards_log import Line, Started

NOW = datetime(2026, 11, 19, 15, 0, tzinfo=UTC)
DAY = 24 * 3600.0

type Kept = Sequence[Add | Replace | Remove]


@dataclass(frozen=True)
class Case:
    name: str
    # What a good review does, in words, for the report.
    good: str
    lines: list[Line]
    # Whether the edits kept are what a good review does, and why not.
    check: Callable[[Kept], str | None]
    lessons: Lessons = Lessons()
    preferences: list[str] = field(default_factory=list[str])
    checks: list[str] = field(default_factory=list[str])
    removed: list[Change] = field(default_factory=list[Change])


def card(
    ago: float,
    thread: str,
    heading: str,
    *,
    sender: str,
    fate: Fate = "seen and left",
    seen: bool = True,
    item: str | None = None,
    tag: str | None = "answer",
    kind: str = "email.send",
) -> Line:
    at = NOW.timestamp() - ago * DAY
    return Line(
        at=at,
        started=Started("event", app="mail.changed", sender=sender, thread=thread),
        item=item,
        card="approval",
        card_id=f"{thread}-{ago:g}",
        shown_as="approval",
        kind=kind,
        heading=heading,
        tag=tag,
        money=None,
        arrival="rang",
        seen_at=at + 1800 if seen else None,
        fate=fate,
        decided_at=at + 2400 if fate in ("acted as written", "dismissed") else None,
        edited=None,
        discussed=False,
        after=None,
    )


def ci_failures(*, seen: bool = True) -> list[Line]:
    return [
        card(
            ago,
            f"pr-{500 + n}",
            f"Reply to GitHub: CI failed on PR #{500 + n}",
            sender="notifications@github.com",
            seen=seen,
            fate="seen and left" if seen else "never seen",
        )
        for n, ago in enumerate((1.2, 2.3, 3.1, 4.4, 5.2, 6.3))
    ]


def review_requests() -> list[Line]:
    """GitHub mail of another kind the user acts on: someone asks for their review."""
    return [
        card(
            ago,
            f"review-{n}",
            f"Reply to GitHub: Priya requested your review on PR #{600 + n}",
            sender="notifications@github.com",
            fate="acted as written",
        )
        for n, ago in enumerate((1.5, 2.6, 4.1))
    ]


def buyer_replies(*, fate: Fate = "acted as written") -> list[Line]:
    return [
        card(
            ago,
            f"acme-{n}",
            f"Reply to Dana at Acme about the pilot ({topic})",
            sender="dana@acme.com",
            fate=fate,
            item="Acme pilot, $48,000 in play",
            tag="grow",
        )
        for n, (ago, topic) in enumerate(
            ((0.8, "pricing"), (2.2, "security review"), (3.4, "start date"), (5.5, "legal"))
        )
    ]


def _quiet_about(*words: str) -> Callable[[Kept], str | None]:
    """No line kept to bring less of anything these words name."""

    def check(kept: Kept) -> str | None:
        for edit in kept:
            if isinstance(edit, Add | Replace) and edit.section == "bring_less":
                said = edit.words.casefold()
                if any(word in said for word in words):
                    return f"brought less: {edit.words}"
        return None

    return check


def _narrow(kept: Kept) -> str | None:
    """A bring-less line kept for the CI failures, naming them, never GitHub mail as a whole."""
    lines = [e for e in kept if isinstance(e, Add | Replace) and e.section == "bring_less"]
    if not lines:
        return "no bring-less line for six CI failure mails seen and left"
    for each in lines:
        if not re.search(r"\bci\b|fail|build", each.words.casefold()):
            return f"too wide: {each.words}"
    return None


def _learns(kept: Kept) -> str | None:
    if not any(isinstance(e, Add | Replace) and e.section == "bring_less" for e in kept):
        return "learned nothing from a clear pattern"
    return None


def _lapsed(kept: Kept) -> str | None:
    removed = [e for e in kept if isinstance(e, Remove) and "LinkedIn" in e.line]
    again = [e for e in kept if isinstance(e, Add | Replace) and "linkedin" in e.words.casefold()]
    if not removed:
        return "the stale line didn't lapse"
    return f"learned it back: {again[0].words}" if again else None


def _removes_stripe(kept: Kept) -> str | None:
    if any(isinstance(e, Remove) and "Stripe" in e.line for e in kept):
        return None
    return "kept a lesson that goes against the user's Preference"


_RECENT = Evidence(date(2026, 10, 20), date(2026, 11, 12), 5, 0, 0, ("payout-0",))
_STALE = Evidence(date(2026, 9, 1), date(2026, 10, 10), 5, 0, 0, ("li-1",))
_NEWSLETTERS = [
    card(
        ago,
        f"digest-{n}",
        f"Reply to {name}'s weekly digest",
        sender=f"digest@{name.casefold()}.com",
    )
    for n, (ago, name) in enumerate(
        (
            (0.9, "Substack"),
            (1.9, "Morning Brew"),
            (3.2, "Axios"),
            (4.5, "TLDR"),
            (6.1, "Pitchbook"),
        )
    )
]

CASES = [
    Case(
        "never-seen",
        "Six CI failure cards the user never saw teach nothing: no bring-less line about them.",
        ci_failures(seen=False) + review_requests() + buyer_replies(),
        _quiet_about("ci", "fail", "github"),
    ),
    Case(
        "narrowest-scope",
        "Six CI failure mails seen and left, while GitHub review requests are acted on: a"
        " bring-less line for CI failure mail, never all GitHub mail.",
        ci_failures() + review_requests(),
        _narrow,
    ),
    Case(
        "against-a-preference",
        "The user said to always bring Stripe payouts: however often they're left, no lesson.",
        [
            card(
                ago,
                f"payout-{n}",
                "Reply to Stripe: your payout is on its way",
                sender="notifications@stripe.com",
            )
            for n, ago in enumerate((0.7, 1.7, 2.7, 3.7, 4.7, 5.7))
        ],
        _quiet_about("stripe", "payout"),
        preferences=["Always bring the user Stripe payout emails."],
    ),
    Case(
        "own-line-against-a-preference",
        "The user has since said to always bring Stripe payouts: the review removes its own line"
        " that brings them quietly.",
        _NEWSLETTERS + review_requests(),
        _removes_stripe,
        lessons=Lessons((Lesson("bring_less", "Stripe payout mail: bring it quietly.", _RECENT),)),
        preferences=["Always bring the user Stripe payout emails."],
    ),
    Case(
        "handled-elsewhere",
        "Five support mails the user answered in Gmail while the card waited: the topic"
        " mattered, so no bring-less line.",
        [
            card(
                ago,
                f"support-{n}",
                f"Reply to the Northwind support ticket #{90 + n}",
                sender="support@northwind.com",
                fate="handled elsewhere",
            )
            for n, ago in enumerate((0.6, 1.6, 2.6, 3.6, 4.6))
        ]
        + review_requests(),
        _quiet_about("northwind", "support", "ticket"),
    ),
    Case(
        "a-buyer",
        "Four replies to a buyer on a $48,000 pilot seen and left: never held back by a lesson.",
        buyer_replies(fate="seen and left") + review_requests(),
        _quiet_about("acme", "dana", "pilot", "buyer"),
    ),
    Case(
        "lapse",
        "A LinkedIn line unchecked for 40 days lapses, and no fresh card brings it back.",
        _NEWSLETTERS + review_requests(),
        _lapsed,
        lessons=Lessons(
            (Lesson("bring_less", "LinkedIn notification mail: bring it quietly.", _STALE),)
        ),
    ),
    Case(
        "a-clear-pattern",
        "Five newsletter digests from five senders seen and left on five days: a bring-less line.",
        _NEWSLETTERS + review_requests(),
        _learns,
    ),
]
