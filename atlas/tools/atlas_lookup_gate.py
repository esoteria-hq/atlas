"""What Atlas's own lookup tools share (`atlas_search`, `atlas_lookups`): the gate every one passes
before asking anything (Atlas's lookups switched on, and an accepted Sales quote of the task's
still covering the step: `sales_quotes.covering`), asking Blitz one call at a time inside that
quote (`asked`), charging it (`charged`), and reading a search a page at a time until it has found
enough, the quote's line is used or a call is refused. Each call first claims its room on the
quote's line, so the task's Subagents asking at once together never pass it; once the line has no
room, nothing more is asked and the model is told to propose a new quote for the rest. A refused
call is never charged. One whose answer was lost (timed out, cut off, failing on Blitz's side) is
recorded uncharged, which Esoteria absorbs, and asked once more; a second loss stops it. After the
rep's Stop nothing more is asked. A page past the quote's maximum is neither charged nor kept.

Esoteria's one Blitz key serves every Profile, so each call keeps to this Profile's Blitz share
(`approvals.blitz_share`): it waits its turn within the share's requests a second, every run's in
the process counted together (`Blitz.sent`), and claims no more than the share's records left this
month, stopping once they're used. Blitz busy (its 429) is waited on as long as it asks, the rep
told on the step, and asked again, charging nothing; its record allowance used up (its 402)
pauses Atlas's lookups for an hour, every quote's, and nothing more is asked or charged."""

import asyncio
import math
from collections.abc import Awaitable, Callable
from contextlib import nullcontext
from dataclasses import dataclass, field
from functools import partial

from atlas import config
from atlas.approvals import blitz_share, sales_quotes
from atlas.approvals.sales_quotes import Asking, Covering, covering
from atlas.integrations.blitz import PROVIDER, Blitz, BlitzError, lookups_configured, rate_limit
from atlas.integrations.blitz_search import PAGE, Page
from atlas.integrations.errors import BUSY
from atlas.integrations.providers import Providers
from atlas.store.atlas_balance import NotCovered
from atlas.tools.registry import ToolContext


class LookupNotAsked(Exception):
    """A caller's last dispatch check refused the lookup before contacting the supplier."""


UNAVAILABLE = "Atlas's own lookups aren't switched on for this user."
PAST_THE_QUOTE = (
    "The Sales quote covers no more of this, so nothing more was looked up: propose a new quote"
    " for the rest."
)
STOPPED = "The user pressed Stop, so nothing more was looked up."
# Blitz as the rep hears of it, on a step that waits on it.
_PARTNER = "Atlas's data partner"
# How many times Atlas waits on Blitz busy before giving up, and the longest it waits each time.
_BUSY_TRIES = 3
_LONGEST_WAIT = 120.0


def gate(
    context: ToolContext, step: str, *, doing: str, things: str
) -> tuple[Blitz, Covering] | str:
    """Atlas's lookups and the accepted quote covering `step` in this task, with room left; why
    not, for the model, in words about `doing` ("finding companies") and its `things`
    ("companies")."""
    lookups = context.blitz
    if not isinstance(lookups, Blitz) or not lookups_configured():
        return UNAVAILABLE
    quote = covering(context.database, context.task, step) if context.task else None
    if quote is None:
        return (
            f"No accepted Sales quote covers {doing} in this task. Propose one with"
            " ProposeSalesQuote;"
            " the lookups start once the user presses Pay and start."
        )
    if not quote.room:
        return (
            f"The Sales quote covered {quote.most:,} {things} and they're used: propose a new"
            " quote for the rest."
        )
    return lookups, quote


async def asked[T](
    context: ToolContext, quote: Covering, most: int, ask: Callable[[int], Awaitable[T]]
) -> tuple[Asking, T] | str:
    """Blitz's answer to `ask(how many)`, for up to `most` of the room `quote`'s line has left,
    with the claim to charge it to (`charged`); why nothing was asked or charged, for the model:
    PAST_THE_QUOTE when the line has no room, STOPPED after the rep's Stop, the Profile's Blitz
    share used up, or Blitz's refusal. An answer that was lost is recorded uncharged and asked
    for once more; Blitz busy (its 429) is waited on as long as it asks, up to `_BUSY_TRIES`
    times, and asked again."""
    lost = busy = 0
    while True:
        answer = await _once(context, quote, most, ask)
        if not isinstance(answer, BlitzError):
            return answer
        if answer.unknown and not lost:
            # It may have counted on Blitz's side, so it is never charged; asking again is a
            # read that changes nothing but Esoteria's cost.
            lost += 1
            continue
        if answer.wait is None:
            return str(answer)
        if answer.wait > _LONGEST_WAIT:
            return (
                "Atlas's data partner is busy and asked Atlas to wait about"
                f" {math.ceil(answer.wait / 60)} minutes, so nothing more was looked up or"
                " charged. Try again then."
            )
        if busy == _BUSY_TRIES:
            return (
                "Atlas's data partner is still busy after Atlas waited and asked again, so"
                " nothing more was looked up or charged. Try again in a few minutes."
            )
        busy += 1
        if not await _backed_off(context, answer.wait):
            return STOPPED


async def _once[T](
    context: ToolContext, quote: Covering, most: int, ask: Callable[[int], Awaitable[T]]
) -> tuple[Asking, T] | BlitzError | str:
    share, lookups = config.blitz_share(), context.blitz
    if share is None or not isinstance(lookups, Blitz):
        return UNAVAILABLE
    if context.stopped is not None and context.stopped.is_set():
        return STOPPED
    database, now = context.database, context.clock().timestamp()
    if until := blitz_share.paused_until(database, now):
        return blitz_share.refused(database, quote.quote_id, until, now)
    left = blitz_share.left_to_ask(database, share, now)
    if not left:
        return (
            "The user's share of Atlas's lookups is used up for this month, so nothing more was"
            f" looked up or charged; it starts again on {blitz_share.starts_again(now)}."
        )
    claim = sales_quotes.ask(database, quote, min(most, left), at=now)
    if claim is None:
        return PAST_THE_QUOTE
    dispatched = False
    try:
        if not await _turn(context, lookups, share):
            sales_quotes.uncharged(database, claim)
            return STOPPED
        dispatched = True
        return claim, await ask(claim.most)
    except BlitzError as error:
        sales_quotes.uncharged(
            database, claim, unknown=error.unknown, supplier_records=error.records
        )
        if error.used_up:
            blitz_share.pause(database, quote.quote_id, context.clock().timestamp())
        return error
    except LookupNotAsked:
        sales_quotes.uncharged(database, claim)
        raise
    except BaseException:
        sales_quotes.uncharged(database, claim, unknown=dispatched)
        raise


async def free_asked[T](context: ToolContext, ask: Callable[[], Awaitable[T]]) -> T | str:
    """A free utility shares the Profile's request rate and Stop fence, but needs no quote.

    Refusals are returned without changing the data allowance or charging the balance.
    """
    share, lookups = config.blitz_share(), context.blitz
    if share is None or not isinstance(lookups, Blitz) or not lookups_configured():
        return UNAVAILABLE
    if context.stopped is not None and context.stopped.is_set():
        return STOPPED
    if not await _turn(context, lookups, share):
        return STOPPED
    try:
        return await ask()
    except BlitzError as error:
        return str(error)


async def _turn(context: ToolContext, lookups: Blitz, share: config.BlitzShare) -> bool:
    """Wait until the Profile's Blitz share of the rate lets one more request go, counting every
    run's in this process (`Blitz.sent`), and count it as sent; False when the rep pressed Stop
    meanwhile."""
    limit = rate_limit(share)
    while True:
        if context.stopped is not None and context.stopped.is_set():
            return False
        now = context.clock().timestamp()
        wait = lookups.sent.wait_before((limit,), "", now)
        if wait <= 0:
            lookups.sent.note("", now, limit.seconds)
            return True
        if not await _waited(context, wait):
            return False


async def _backed_off(context: ToolContext, seconds: float) -> bool:
    """Wait `seconds` as busy Blitz asked, the rep told on the step while it lasts; False when
    they pressed Stop meanwhile."""
    told = context.waiting(_PARTNER, BUSY, seconds) if context.waiting else nullcontext()
    with told:
        return await _waited(context, seconds)


async def _waited(context: ToolContext, seconds: float) -> bool:
    """Wait `seconds` (through `Providers.wait`, which tests record), or until the rep presses
    Stop; whether it waited them all."""
    providers = context.providers
    wait = providers.wait if isinstance(providers, Providers) else asyncio.sleep
    stopped = context.stopped
    if stopped is None:
        await wait(seconds)
        return True
    waiting = asyncio.ensure_future(wait(seconds))
    stopping = asyncio.ensure_future(stopped.wait())
    try:
        await asyncio.wait({waiting, stopping}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        waiting.cancel()
        stopping.cancel()
    return not stopped.is_set()


def charged(
    context: ToolContext, claim: Asking, *, found: int, records: int, reference: str | None
) -> int:
    """Charge one answered call inside its quote: the records Blitz counted at the line's price,
    tallied with what it found. The amount; raises NotCovered past the quote's maximum or once it
    has settled, charging nothing."""
    return sales_quotes.charge(
        context.database,
        claim,
        found=found,
        records=records,
        provider=PROVIDER,
        reference=reference,
        at=context.clock().timestamp(),
    )


@dataclass
class Searched[T]:
    """What a search found so far, what it charged, and why it stopped early, if it did."""

    found: list[T] = field(default_factory=list[T])
    charged: int = 0
    stopped: str | None = None


def rest_needs_a_quote[T](
    searched: Searched[T], quote: Covering, asked_for: int, things: str
) -> None:
    """Once a search has found all the room `quote`'s line had, though the model asked for
    `asked_for`, say so in `searched.stopped`: the rest needs a new quote."""
    if not searched.stopped and asked_for > quote.room and len(searched.found) >= quote.room:
        searched.stopped = (
            f"The Sales quote covered {quote.most:,} {things}, so it found no more: propose a new"
            " quote for the rest."
        )


async def search_pages[T](
    context: ToolContext,
    quote: Covering,
    ask: Callable[[str | None, int], Awaitable[Page[T]]],
    searched: Searched[T],
    *,
    until: int,
) -> None:
    """Ask `ask(after, most)` for page after page (from the first), each charged as it comes
    and added to `searched`, until it holds `until` found, a page is the last, or a call is
    refused or past the quote (saying so in `searched.stopped`)."""
    after: str | None = None
    while not searched.stopped and len(searched.found) < until:
        most = min(PAGE, until - len(searched.found))
        passed = await asked(context, quote, most, partial(ask, after))
        if isinstance(passed, str):
            searched.stopped = passed
            return
        claim, page = passed
        try:
            searched.charged += charged(
                context,
                claim,
                found=len(page.found),
                records=page.records,
                reference=page.request_id,
            )
        except NotCovered:
            searched.stopped = PAST_THE_QUOTE
            return
        searched.found.extend(page.found)
        after = page.next
        if after is None or not page.found:
            return
