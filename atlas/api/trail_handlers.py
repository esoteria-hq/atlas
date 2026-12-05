"""What Atlas did over /ws (ws.HANDLERS takes them from TRAIL_ANSWERS): trail.list merges the
store's records (`store.trail_kept`) with what the memory
log says Atlas learned,
newest first, and pages them (Home reads its Results with `unseen_results`); trail.shown hears
which Results Home drew, which starts their money research (`financial.results_shown`); trail.read
marks rows seen (`store.trail_seen`); card.seen keeps when each card first came on screen
(`store.card_seen`); trail.undo is a record's Undo, which only a skill the skill review saved
itself has (`approvals.skill_suggestions.undo`).

Each read merges the whole Trail and pages it here: every source is bounded (the Rolodex's readings
and the pages they updated are summed per day), and the counts are the whole Trail's anyway."""

from __future__ import annotations

import sqlite3
import time
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, tzinfo
from typing import TYPE_CHECKING, Any

from atlas import config
from atlas.api import card_attention
from atlas.api.card_views import cards_viewed
from atlas.api.contracts.financial import FinancialView
from atlas.api.contracts.registry_trail import (
    CARD_SEEN,
    TRAIL_BRING_BACK,
    TRAIL_DISMISS_REASON,
    TRAIL_DISMISSED,
    TRAIL_LIST,
    TRAIL_READ,
    TRAIL_SHOWN,
    TRAIL_UNDO,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.contracts.trail import (
    CardSeenParams,
    CardSeenResult,
    TrailBy,
    TrailCounts,
    TrailLink,
    TrailListParams,
    TrailListResult,
    TrailMonthBy,
    TrailOpens,
    TrailReadParams,
    TrailReadResult,
    TrailRecord,
    TrailRun,
    TrailSent,
    TrailShownParams,
    TrailShownResult,
    TrailStore,
    TrailToday,
    TrailUndoParams,
    TrailUndoResult,
)
from atlas.api.contracts.worth import Worth
from atlas.api.memory_origin import Origins, wrote
from atlas.api.method_answers import answered_by
from atlas.api.rpc_errors import RpcError
from atlas.approvals import skill_suggestions
from atlas.memory import lessons, log
from atlas.memory.addressing import as_you
from atlas.store import (
    card_seen,
    chat_areas,
    financial,
    how_much_moved,
    lessons_review,
    month_worth,
    trail_cards,
    trail_kept,
    trail_seen,
)
from atlas.store.approvals import find_card
from atlas.store.trail import By, Entry, Link
from atlas.tools.step_words import shown_summary
from atlas.work_areas import WorkArea

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def list_trail(connection: RpcConnection, params: TrailListParams) -> TrailListResult:
    return trail_answers(connection.database, [params])[0]


@dataclass(frozen=True)
class _Merged:
    """The whole Trail, newest first, as one read merged it."""

    entries: list[Entry]
    unreadable: list[TrailStore]
    seen: set[str]
    now: float
    counts: TrailCounts
    today: TrailToday
    month: list[TrailMonthBy]


def trail_answers(
    database: sqlite3.Connection,
    asked: Sequence[TrailListParams],
    *,
    every_page_of: Sequence[TrailListParams] = (),
) -> list[TrailListResult]:
    """Each of `asked` as trail.list answers it, then every page of each of `every_page_of` in
    turn (each page's `next` asked as the next one's `before`, as a reader of them all asks),
    from one merge of the Trail. Marks nothing seen or shown."""
    now = time.time()  # noqa: TID251 - written before the clock rule
    zone = config.rep_timezone() or UTC
    entries, unreadable = _everything(database, zone)
    today = datetime.fromtimestamp(now, zone).date()

    def is_today(entry: Entry) -> bool:
        return datetime.fromtimestamp(entry.at, zone).date() == today

    entries.sort(key=lambda e: (e.live is not None, e.at, e.id), reverse=True)
    counts = {kind: sum(e.kind == kind for e in entries) for kind in ("made", "did", "learned")}
    month = month_worth.month_of(None, now=now, zone=zone)
    month_by = Counter(e.by for e in entries if e.out and month.start <= e.at < month.end)
    merged = _Merged(
        entries,
        unreadable,
        trail_seen.seen_ids(database),
        now,
        TrailCounts(made=counts["made"], did=counts["did"], learned=counts["learned"]),
        TrailToday(
            did=sum(e.kind == "did" and is_today(e) for e in entries),
            made=sum(e.kind == "made" and e.live is None and is_today(e) for e in entries),
        ),
        [TrailMonthBy(by=_by(by), count=count) for by, count in month_by.items()],
    )
    answers = [_answer(database, params, merged) for params in asked]
    for params in every_page_of:
        answers.append(_answer(database, params, merged))
        while (before := answers[-1].next) is not None:
            answers.append(_answer(database, params.model_copy(update={"before": before}), merged))
    return answers


def _answer(
    database: sqlite3.Connection, params: TrailListParams, merged: _Merged
) -> TrailListResult:
    seen, now = merged.seen, merged.now
    shown = [
        e
        for e in merged.entries
        if _narrowed(e, params)
        and (not params.unseen_results or (e.went_without_card and not _seen(e, seen, now)))
    ]
    if params.before is not None:
        after = _cursor(params.before)
        shown = [e for e in shown if e.live is None and (e.at, e.id) < after]
    page = shown[: params.limit]
    more = len(shown) > params.limit
    opens = _opens(database, page, now)
    figures = financial.views(database, [key for e in page if (key := _financial_key(e))])
    areas = chat_areas.areas(database, (e.session_id for e in page if e.session_id))
    return TrailListResult(
        records=[
            _record(
                e,
                seen=_seen(e, seen, now),
                opens=opens.get(e.id),
                financial_value=figures.get(_financial_key(e) or ""),
                area=e.area or areas.get(e.session_id or ""),
            )
            for e in page
        ],
        next=f"{page[-1].at!r}|{page[-1].id}" if more else None,
        counts=merged.counts,
        today=merged.today,
        month=merged.month,
        unreadable=merged.unreadable,
    )


async def read_trail(connection: RpcConnection, params: TrailReadParams) -> TrailReadResult:
    trail_seen.mark_seen(connection.database, params.ids, now=time.time())  # noqa: TID251 - written before the clock rule
    return TrailReadResult()


async def shown_results(connection: RpcConnection, params: TrailShownParams) -> TrailShownResult:
    """Home drew these Results: a card's money research starts now, not when Home read it, since
    Home reads ahead and draws only six until the user asks for the rest
    (docs/adr/2026-11-01-the-money-label-runs-only-on-shown-cards.md, amended)."""
    financial.results_shown(
        connection.database,
        [
            record.removeprefix(trail_cards.CARD)
            for record in params.ids
            if record.startswith(trail_cards.CARD)
        ],
        time.time(),  # noqa: TID251 - written before the clock rule
    )
    return TrailShownResult()


async def undo_record(connection: RpcConnection, params: TrailUndoParams) -> TrailUndoResult:
    """The user's Undo on a record: only theirs, as the model has no tool for it."""
    card = None
    if params.id.startswith(trail_cards.CARD):
        card = find_card(connection.database, params.id.removeprefix(trail_cards.CARD))
    if card is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "That record isn't on What Atlas did.")
    try:
        undone = skill_suggestions.undo(
            connection.database, card, now=connection.accounts.clock().timestamp()
        )
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    return TrailUndoResult(undone=undone.undone, said=undone.said)


async def cards_seen(connection: RpcConnection, params: CardSeenParams) -> CardSeenResult:
    card_seen.mark(
        connection.database,
        [(each.card_id, each.card) for each in params.cards],
        now=connection.accounts.clock().timestamp(),
    )
    return CardSeenResult()


def _everything(database: sqlite3.Connection, zone: tzinfo) -> tuple[list[Entry], list[TrailStore]]:
    learned = _memory_learned(database)
    reviewed = _lessons_learned()
    return [*trail_kept.kept(database, zone), *(learned or []), *(reviewed or [])], (
        [] if learned is not None and reviewed is not None else ["learned"]
    )


def _lessons_learned() -> list[Entry] | None:
    """Each Lessons review's line, from LESSONS.md's log (`store.lessons_review.learned`); None
    when the log can't be read."""
    try:
        return lessons_review.learned(lessons.history())
    except lessons.LessonsRefused:
        return None


def _memory_learned(database: sqlite3.Connection) -> list[Entry] | None:
    """Each line written to the rep's memory (USER.md, MEMORY.md), shown and from where as What
    Atlas knows says (`addressing.as_you`, `memory_origin`), and each Preference that moved to the
    level (`store.how_much_moved`); None when the memory log can't be read."""
    changes = log.read()
    if changes is None:
        return None
    origins = Origins(database)
    entries: list[Entry] = how_much_moved.learned(changes)
    for change in changes:
        if not wrote(change):
            continue
        entries.append(
            Entry(
                id=f"memory:{change.id}",
                kind="learned",
                at=change.at,
                text=as_you(change.text),
                detail=origins.of(change).words(),
                origin="memory",
                link=Link("memory", tab="learned"),
            )
        )
    return entries


def _narrowed(entry: Entry, params: TrailListParams) -> bool:
    if params.kind is not None and entry.kind != params.kind:
        return False
    words = (params.words or "").strip().casefold()
    if not words:
        return True
    said = [entry.text, entry.detail or ""]
    if entry.sent:
        said += [*entry.sent.to, entry.sent.subject or "", entry.sent.body]
    if entry.by and entry.by.name:
        said.append(entry.by.name)
    return words in " ".join(said).casefold()


def _cursor(before: str) -> tuple[float, str]:
    """A page's `next` as (at, id); one that doesn't parse reads from the start."""
    at, _, entry_id = before.partition("|")
    try:
        return float(at), entry_id
    except ValueError:
        return float("inf"), ""


def _seen(entry: Entry, seen: set[str], now: float) -> bool:
    return entry.live is not None or entry.id in seen or entry.at < now - trail_seen.SEEN_AFTER


def _opens(database: sqlite3.Connection, page: list[Entry], now: float) -> dict[str, TrailOpens]:
    """Where each card on `page` that went shows in its app, by its record's id: its card has
    left Home, so its receipt is where the rep opens it."""
    opens: dict[str, TrailOpens] = {}
    for entry in page:
        if not entry.id.startswith(trail_cards.CARD):
            continue
        card = find_card(database, entry.id.removeprefix(trail_cards.CARD))
        if card is None or card.status != "sent" or not card.result_link:
            continue
        try:
            [view] = cards_viewed(database, [card], now=now)
        except ValueError:
            # A card kept in an older shape no longer reads as a card: its record stays, unopened.
            continue
        if view.link and view.link.startswith("https://") and view.link_app:
            opens[entry.id] = TrailOpens(url=view.link, app=view.link_app)
    return opens


def _financial_key(entry: Entry) -> str | None:
    """The financial record of the card behind `entry`, if a card is behind it whose worth shows."""
    if not entry.worth_shown:
        return None
    prefix, _, identifier = entry.id.partition(":")
    if prefix == "card":
        return "approval:" + identifier
    return "execution:" + identifier if prefix in {"result", "run", "answer"} else None


def _detail(entry: Entry) -> str | None:
    """The row's detail; a card's says why it didn't go as its card does: its problem was written
    for the model ("The user's Mac isn't reachable"), so it is said to the user, and a problem
    with no words for the user (a Rolodex refusal telling the model what to fix) only that it
    didn't go and nothing changed."""
    if not entry.detail or not entry.id.startswith(trail_cards.CARD):
        return entry.detail
    failed = f"{trail_cards.DIDNT_GO}: "
    if not entry.detail.startswith(failed):
        return shown_summary(entry.detail) or entry.detail
    told = shown_summary(entry.detail.removeprefix(failed))
    return failed + told if told else f"{trail_cards.DIDNT_GO}, and nothing changed."


def _record(
    entry: Entry,
    *,
    seen: bool,
    opens: TrailOpens | None,
    financial_value: dict[str, Any] | None,
    area: WorkArea | None,
) -> TrailRecord:
    worth = entry.worth
    return TrailRecord(
        financial=FinancialView(**financial_value) if financial_value else None,
        id=entry.id,
        kind=entry.kind,
        at=entry.at,
        text=entry.text,
        detail=_detail(entry),
        origin=entry.origin,
        live=entry.live,
        link=_link(entry.link),
        out=entry.out,
        by=_by(entry.by),
        value=None
        if worth is None
        else Worth(
            deal_id=worth.deal_id,
            amount_cents=worth.amount_cents,
            currency=worth.currency,
            book=worth.book,
            basis=worth.basis,
            how=worth.how,
            source=worth.source,
            by=worth.by,
        ),
        answer=entry.answer,
        sent=None
        if entry.sent is None
        else TrailSent(to=list(entry.sent.to), subject=entry.sent.subject, body=entry.sent.body),
        run=None if entry.run is None else TrailRun(status=entry.run.status, count=entry.run.count),
        seen=seen,
        opens=opens,
        went_without_card=entry.went_without_card,
        done_for_you=entry.done,
        changed=list(entry.changed),
        covers=entry.covers,
        yes_word=entry.yes,
        undo=entry.undo,
        area=area,
    )


def _link(link: Link | None) -> TrailLink | None:
    return None if link is None else TrailLink(to=link.to, id=link.id, tab=link.tab)


def _by(by: By | None) -> TrailBy | None:
    return None if by is None else TrailBy(kind=by.kind, name=by.name)


TRAIL_ANSWERS = (
    answered_by(TRAIL_LIST, list_trail),
    answered_by(TRAIL_READ, read_trail),
    answered_by(TRAIL_SHOWN, shown_results),
    answered_by(TRAIL_DISMISSED, card_attention.dismissed),
    answered_by(TRAIL_BRING_BACK, card_attention.bring_back),
    answered_by(CARD_SEEN, cards_seen),
    answered_by(TRAIL_DISMISS_REASON, card_attention.dismiss_reason),
    answered_by(TRAIL_UNDO, undo_record),
)
