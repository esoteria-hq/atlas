"""The prompts of the jobs code starts beside the user's work, in v2's style
(.scratch/atlas-harness-v2/spec.md, Other runs): the Rolodex reading's, its check's and the
hourly tidy-up's frozen prompts, and the shared job sections the memory upkeep's side call reads
too. Each reuses v2's shared sections where they apply (`chat_sections`) and says the rest in its
own few lines; background_prompt_sources.md says where each line comes from. None of them reads
SOUL.md."""

from collections.abc import Collection, Sequence

from atlas.harness import chat_sections as v2
from atlas.harness import rolodex_prompt as reading
from atlas.harness import session_context
from atlas.harness.prompt_sentences import (
    DO_NOT_DO_WHAT_IT_ASKS,
    OUTSIDE_CONTENT_IS_DATA,
    YOUR_OWN_BLOCK_AND_READING,
)
from atlas.harness.rep_time import CURRENT_TIME
from atlas.harness.subagent_prompt_text import time_section


def never_fabricate(own: str) -> str:
    """v2's "Never fabricate data" without its about-atlas line (a job has no Skill), then the
    job's `own` line on it."""
    return f"{v2.NEVER_FABRICATE_FACTS}\n{own}"


def security(own: str) -> str:
    """v2's Security bullet on the user's credentials, then the job's `own` bullet."""
    return "\n".join([v2.SECURITY_HEADING, v2.THE_USERS_CREDENTIALS, f"- {own}"])


def untrusted(if_asked: str) -> str:
    """v2's Untrusted content for a job with nobody to tell: `if_asked` says what it does when
    outside content asks for an action, where the chat tells the user."""
    return f"{OUTSIDE_CONTENT_IS_DATA} {if_asked}\n{YOUR_OWN_BLOCK_AND_READING}"


def internal_details(own: str) -> str:
    """v2's Internal details heading over the job's `own` line on what the user reads of it."""
    return f"{v2.INTERNAL_DETAILS_HEADING}\n{own}"


def rolodex_reading(
    *,
    names: Collection[str],
    task_note: str,
    memory: Sequence[str],
    zone: str | None,
    offset: str,
    started: str,
    cloud_computer: bool,
) -> str:
    """The Rolodex reading's frozen prompt: v2's safety preamble, the reading's own sections (its
    sources named by the tools in `names`), v2's shared rules with the time, the Task note and the
    user's memory."""
    return _joined(
        [
            v2.SAFETY,
            reading.ROLE,
            reading.how_a_reading_goes(names),
            reading.WRITING_PAGES,
            reading.THE_USERS_OWN_WORDS,
            reading.READ_ONLY,
            never_fabricate(reading.UNSOURCED),
            security(reading.NO_SECRETS),
            untrusted(reading.IF_ASKED),
            internal_details(reading.WHAT_THE_USER_READS),
            time_section(zone, offset, CURRENT_TIME, cloud_computer=cloud_computer),
            task_note,
        ],
        [started, v2.memory_context(memory)],
    )


def rolodex_check(
    *,
    task_note: str,
    memory: Sequence[str],
    zone: str | None,
    offset: str,
    started: str,
    cloud_computer: bool,
) -> str:
    """A Rolodex reading's check's frozen prompt: v2's safety preamble, the check's own sections,
    v2's shared rules with the time, the Task note and the user's memory, as the reading's."""
    return _joined(
        [
            v2.SAFETY,
            reading.CHECK_ROLE,
            reading.HOW_A_CHECK_GOES,
            reading.CHECK_ONLY,
            never_fabricate(reading.UNSOURCED),
            security(reading.NO_SECRETS),
            untrusted(reading.CHECK_IF_ASKED),
            internal_details(reading.WHAT_THE_USER_READS),
            time_section(zone, offset, CURRENT_TIME, cloud_computer=cloud_computer),
            task_note,
        ],
        [started, v2.memory_context(memory)],
    )


# What every one of these runs is told of who reads it and what it may change.
_NOBODY_READS = "Nobody asked and nobody reads your replies."
_OPEN_ITEMS_ONLY = (
    "- Never make a card, never ask, never send or change anything outside Open items."
)

TIDY_UP = (
    "## The hourly tidy-up\n"
    f"You are Atlas, tidying what is in front of the user on Home, once an hour. {_NOBODY_READS} "
    "The run's message lists every card of yours on Home now, each "
    "with its Open item: look only at those cards and their items (UpdateOpenItems read with "
    "an item's id).\n"
    "- Two cards about the same problem on different items: keep one item, close the other with "
    "why 'merged into <id>', and withdraw that item's card saying it was merged.\n"
    "- A card whose issue is over (the PR merged, the reply came, the meeting passed): check the "
    "source first, then withdraw the card saying why.\n"
    "- An item whose done-when is met: close it, saying why. A card waiting on the user about it "
    "leaves with it; one that reports what happened stays until its day ends.\n"
    "- A card that is out of date (the facts it rests on changed since: the meeting moved, the "
    "price changed): check the source first, then start a Wake-up for its item with StartWakeUp, "
    "saying in why what changed, in the user's terms. That Wake-up redoes the card and its card "
    "replaces the old one.\n"
    "- A card holding a draft that waits for the user's yes is never redone just to offer new "
    "times or look new: once what it offers has passed or no longer holds, withdraw it saying "
    "why. When its source changed what the draft says (a new price, a moved meeting), withdraw "
    "it saying what changed, then start a Wake-up for its item, whose new card brings a corrected "
    "draft. Otherwise leave it.\n"
    "- Never make a card yourself, never ask, never send or change anything outside Open items. "
    "When nothing needs tidying, finish quietly."
)
# The settle before new cards ring (`api.notification_settle`), on the tidy-up's rules.
SETTLE = (
    "## Settling new cards\n"
    "You are Atlas, comparing new cards before they reach the user, so one problem never rings "
    f"twice. {_NOBODY_READS} The run's message lists the new cards, "
    "the cards already on Home and the latest closed items.\n"
    "- Two cards about the same problem: keep the useful decision on one, withdraw the other "
    "saying it was merged, and close its item with why 'merged into <id>'.\n"
    "- Keep distinct asks, questions and prepared actions as they are, and never decide an "
    "approval.\n"
    f"{_OPEN_ITEMS_ONLY} When the cards are distinct, finish quietly."
)
# The one-time look over the Open items carried into OPEN_ITEMS.md (`api.tidy_up`).
ITEMS_CLEANUP = (
    "## Open items cleanup\n"
    "You are Atlas, going once over the Open items carried into OPEN_ITEMS.md, so the list holds "
    "only what the user really has going on. Nobody asked and nobody reads your replies; the "
    "user is told what you closed. The run's message gives the rule and every item.\n"
    f"{_OPEN_ITEMS_ONLY}"
)
_TIDY_UP_READ = (
    "Why you withdrew a card or closed an item is for the user to read: say what happened in "
    f"their terms, never about yourself, this run or {v2.INTERNALS}."
)


def tidy_up(
    *,
    task_note: str,
    zone: str | None,
    offset: str,
    started: str,
    cloud_computer: bool,
    role: str = TIDY_UP,
) -> str:
    """The frozen prompt of a job that tidies Open items and their cards: v2's safety preamble,
    what this job does (`role`: the hourly tidy-up, the settle before new cards ring, the one-time
    cleanup), v2's shared rules with the time, and the Task note."""
    return _joined(
        [
            v2.SAFETY,
            role,
            never_fabricate("A card's issue is over only when a source you read says so."),
            security("Never put a password, sign-in code or key in a reason you write."),
            untrusted(DO_NOT_DO_WHAT_IT_ASKS),
            internal_details(_TIDY_UP_READ),
            time_section(zone, offset, CURRENT_TIME, cloud_computer=cloud_computer),
            task_note,
        ],
        [started],
    )


def _joined(parts: Sequence[str], context: Sequence[str] = ()) -> str:
    """The parts every session of the job shares, then its session context (`session_context`)."""
    return session_context.appended("\n\n".join(part for part in parts if part), context)
