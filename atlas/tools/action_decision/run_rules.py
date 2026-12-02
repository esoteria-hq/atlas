"""Who a card is for, by the run that proposed it, as every step of the action decision reads it. A
Round's work brings no card, its Subagents' included (`brings_no_card`): what needs the user's
approval is left to a Wake-up the Round starts for its Open item (`ROUND`; a Round's Subagent
reports it, `ROUND_SUBAGENT`). A Subagent drafts and Atlas sends (`drafts_only`): its card never
waits for the user as its own, and its exact draft goes back to it to report (`withheld`), all but a
computerUse Subagent's website send, which it sends as its parent would (`sends_its_own`)."""

import json

from atlas.store.approvals import Card
from atlas.store.run_kind import Run

# What a Round's call or card that needs the user's approval is told: the work goes to a Wake-up
# the Round starts for the Open item, in the words the Round's own prompt uses for it.
ROUND = (
    "Nothing was done: this needs the user's approval, and a round brings no card. Note what's "
    "needed on its Open item and start a Wake-up for it with StartWakeUp; the Wake-up asks the "
    "user."
)

# What a Round's Subagent is told of the same: it keeps no Open items, so it reports what's
# needed, and the Round notes it on the item.
ROUND_SUBAGENT = (
    "Nothing was done: this needs the user's approval, and a round brings no card. Bring back "
    "what's needed and why in your report; the round notes it on its Open item and starts a "
    "Wake-up for it, which asks the user."
)

_DRAFT_BACK = (
    "Nothing was sent or changed: a subagent doesn't send, spend or ask the user for approval. "
    "Bring back this exact draft in your report; Atlas puts it on a card for the user."
)


def brings_no_card(run: Run) -> bool:
    """Whether the run is work of a kind that brings the user no card, a Round's: the Round's own
    run, or a Subagent it started at any depth (a job by its trigger, but the Round's work), read
    from its root's kind (docs/adr/2026-10-19-atlas-does-rounds-not-routines.md)."""
    return not run.root_kind.brings_cards


def left_to_check(run: Run) -> str:
    """What a call or card of a Round's work that needs the user's approval is told."""
    return ROUND_SUBAGENT if run.subagent else ROUND


def sends_its_own(card: Card, run: Run) -> bool:
    """Whether `card` is a computerUse Subagent's website send, which goes as its parent's would:
    Grok Bot's computerUse presses a send the user explicitly asked for."""
    return card.kind == "browser.send" and run.subagent_type == "computerUse"


def drafts_only(card: Card, run: Run) -> bool:
    """Whether `card` is a Subagent's that Atlas sends, not the Subagent: every one but a
    computerUse Subagent's website send."""
    return run.subagent and not sends_its_own(card, run)


def withheld(card: Card) -> str:
    """What a Subagent is told of its card withdrawn before the user saw it: its exact draft, to
    bring back in its report
    (docs/adr/2026-10-14-subagents-report-to-the-agent-that-assigned-them.md)."""
    return json.dumps(
        {
            "not_run": True,
            "draft": {"kind": card.kind, "account": card.account, "payload": card.payload},
            "message": _DRAFT_BACK,
        },
        ensure_ascii=False,
    )
