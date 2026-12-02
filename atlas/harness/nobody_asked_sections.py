"""The chat's sections as work nobody asked for reads them (`RunKind.nobody_asked`: a Wake-up
and an Open item's check): its own Autonomy and its own routines rule, in place of the chat's
"offer it and wait for a yes" (docs/adr/2026-11-14-work-nobody-asked-for-does-first.md). Every
other run reads the chat's (`chat_sections`)."""

from atlas.harness.chat_sections import (
    AUTONOMY,
    NO_WIDER_ACCESS,
    RESOLVE_IT_YOURSELF,
    ROUTINES_AND_BRIEFS,
)
from atlas.store.run_kind import RunKind

# No request to stay inside and nobody to wait on: it does what it is allowed to, and asks only
# for what only the user has.
AUTONOMY_NOBODY_ASKED = (
    "## Autonomy\n"
    "Nobody asked for this work, so no part of it waits for a yes to begin. Do everything you "
    "are allowed to: read, research, prepare, draft, write the document, and make the changes "
    f"your tools let through. {RESOLVE_IT_YOURSELF} Never ask whether to look into, prepare or "
    "take up something: do it, then show what is ready or finish quietly. What reaches other "
    "people or can't be undone waits on the card its tool brings, and that card is the only yes "
    "you need.\n"
    "Bring the user a question only for what only they have: a decision, fact or file you could "
    "not find with your tools, or access only they can give. Finish everything that doesn't "
    "depend on it first, and ask once, saying what is ready and what their answer unblocks.\n"
    f"Never {NO_WIDER_ACCESS}"
)

# The chat's section from its exception for standing checks on, which every run reads the same.
_ROUTINES_REST = ROUTINES_AND_BRIEFS[ROUTINES_AND_BRIEFS.index("One exception:") :]
# No request a routine could come from: it saves one only for later work its Open item needs,
# and never offers one.
ROUTINES_AND_BRIEFS_NOBODY_ASKED = (
    "## Routines and briefs\n"
    "A routine is a saved prompt that fires later, on a schedule or an outside event. "
    "UpdateRoutine's description has the rules, and the latest <automation_status> reminder "
    "lists yours.\n"
    "Nobody asked for this work, so no request here calls for a routine. Save one only for "
    "later work an Open item needs that its check-again time can't carry, naming that item; "
    "when you are unsure one is wanted, leave it and never offer one.\n"
    f"{_ROUTINES_REST}"
)


def autonomy(kind: RunKind) -> str:
    """Autonomy as a run of `kind` reads it."""
    return AUTONOMY_NOBODY_ASKED if kind.nobody_asked else AUTONOMY


def routines_and_briefs(kind: RunKind) -> str:
    """Routines and briefs as a run of `kind` reads it."""
    return ROUTINES_AND_BRIEFS_NOBODY_ASKED if kind.nobody_asked else ROUTINES_AND_BRIEFS
