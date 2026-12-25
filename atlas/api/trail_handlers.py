"""What Atlas did over /ws: trail.list, trail.shown, trail.read, card.seen and trail.undo."""

from __future__ import annotations

import sqlite3
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from atlas import config
from atlas.api import card_attention
from atlas.api.card_views import sent_link_app
from atlas.api.contracts.financial import FinancialView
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
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.approvals import skill_suggestions
from atlas.memory import lessons, log
from atlas.memory.addressing import as_you
from atlas.memory.log import MemoryChange
from atlas.store import (
    card_seen,
    chat_areas,
    financial,
    financial_accounting,
    how_much_moved,
    lessons_review,
    month_worth,
    trail_cards,
    trail_kept,
    trail_seen,
)
from atlas.store.approvals import find_card, find_cards
from atlas.store.connections import Connection, list_connections
from atlas.store.trail import By, Entry, Link, Placed
from atlas.tools.step_words import shown_summary
from atlas.work_areas import WorkArea

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

_MEMORY = "memory:"


async def list_trail(connection: RpcConnection, params: TrailListParams) -> TrailListResult:
    return trail_answers(connection.database, [params], now=connection.now())[0]


@dataclass(frozen=True)
class _Merged:
    # Newest first. The older cards, the runs and the memory lines are only placed.
    entries: list[Entry | Placed]
    memory: dict[str, MemoryChange]
    origins: Origins
    unreadable: list[TrailStore]
    seen: set[str]
    now: float
    counts: TrailCounts
    today: TrailToday
    month: list[TrailMonthBy]
    in_play: dict[str, financial_accounting.InPlay]
    connected: list[Connection]
    apps: dict[str, str]


def trail_answers(
    database: sqlite3.Connection,
    asked: Sequence[TrailListParams],
    *,
    now: float,
    every_page_of: Sequence[TrailListParams] = (),
) -> list[TrailListResult]:
    """Each of `asked` as trail.list answers it, then every page of each of `every_page_of` in
    turn (each page's `next` asked as the next one's `before`, as a reader of them all asks),
    from one merge of the Trail at `now`. Marks nothing seen or shown."""
    zone = config.rep_timezone() or UTC
    month = month_worth.month_of(None, now=now, zone=zone)
    # The month's line and Home's results read their cards' words.
    since = min(month.start, now - trail_seen.SEEN_AFTER)
    # A search reads every record's words.
    kept, placed = (
        (trail_kept.kept(database, zone), [])
        if any(each.words for each in [*asked, *every_page_of])
        else trail_kept.kept_since(database, zone, since)
    )
    changes, reviewed = log.read(), _lessons_learned()
    memory = {_MEMORY + change.id: change for change in changes or [] if wrote(change)}
    worded = [*kept, *how_much_moved.learned(changes or []), *(reviewed or [])]
    entries: list[Entry | Placed] = [
        *worded,
        *placed,
        *(Placed(change.at, each, "learned") for each, change in memory.items()),
    ]
    today = datetime.fromtimestamp(now, zone).date()

    def is_today(entry: Entry | Placed) -> bool:
        return datetime.fromtimestamp(entry.at, zone).date() == today

    entries.sort(key=lambda e: (e.live is not None, e.at, e.id), reverse=True)
    counts = {kind: sum(e.kind == kind for e in entries) for kind in ("made", "did", "learned")}
    month_by = Counter(
        e.by for e in entries if isinstance(e, Entry) and e.out and month.start <= e.at < month.end
    )
    connected = list_connections(database)
    merged = _Merged(
        entries,
        memory,
        Origins(database),
        [] if changes is not None and reviewed is not None else ["learned"],
        trail_seen.seen_ids(database),
        now,
        TrailCounts(made=counts["made"], did=counts["did"], learned=counts["learned"]),
        TrailToday(
            did=sum(e.kind == "did" and is_today(e) for e in entries),
            made=sum(e.kind == "made" and e.live is None and is_today(e) for e in entries),
        ),
        [TrailMonthBy(by=_by(by), count=count) for by, count in month_by.items()],
        financial_accounting.in_play(database),
        connected,
        {connection.id: connection.app_name for connection in connected},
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
    shown = _shown(database, params, merged)
    page = shown[: params.limit]
    more = len(shown) > params.limit
    opens = _opens(database, page, merged.connected, merged.apps)
    figures = financial.views(
        database, [key for e in page if (key := _financial_key(e))], merged.in_play
    )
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


def _shown(database: sqlite3.Connection, params: TrailListParams, merged: _Merged) -> list[Entry]:
    """The records `params` asks for, newest first, to at least one past its page where there is
    one, wording older ones only when the newest don't fill the page."""
    left: Sequence[Entry | Placed] = [
        e for e in merged.entries if params.kind is None or e.kind == params.kind
    ]
    if params.unseen_results:
        left = [
            e
            for e in left
            # One only placed went longer ago than anything still counts as unseen.
            if isinstance(e, Entry)
            and e.went_without_card
            and not _seen(e, merged.seen, merged.now)
        ]
    if params.before is not None:
        after = _cursor(params.before)
        left = [e for e in left if e.live is None and (e.at, e.id) < after]
    newest, older = left[: params.limit + 1], left[params.limit + 1 :]
    shown = [e for e in _worded(database, newest, merged) if _narrowed(e, params)]
    if len(shown) <= params.limit:
        shown += [e for e in _worded(database, older, merged) if _narrowed(e, params)]
    return shown


def _worded(
    database: sqlite3.Connection, some: Sequence[Entry | Placed], merged: _Merged
) -> list[Entry]:
    """`some`, in order, each in its words; one gone since it was placed is left out."""
    placed = {each.id for each in some if isinstance(each, Placed)}
    # Two routines can each hold a row for one old run, so an id can have more than one record.
    found: dict[str, list[Entry]] = {
        each: [_learned(merged.memory[each], merged.origins)]
        for each in placed & merged.memory.keys()
    }
    for entry in trail_kept.worded(database, placed):
        found.setdefault(entry.id, []).append(entry)
    return [
        each if isinstance(each, Entry) else found[each.id].pop(0)
        for each in some
        if isinstance(each, Entry) or found.get(each.id)
    ]


async def read_trail(connection: RpcConnection, params: TrailReadParams) -> TrailReadResult:
    trail_seen.mark_seen(connection.database, params.ids, now=connection.now())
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
        connection.now(),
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
        undone = skill_suggestions.undo(connection.database, card, now=connection.now())
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    return TrailUndoResult(undone=undone.undone, said=undone.said)


async def cards_seen(connection: RpcConnection, params: CardSeenParams) -> CardSeenResult:
    card_seen.mark(
        connection.database,
        [(each.card_id, each.card) for each in params.cards],
        now=connection.now(),
    )
    return CardSeenResult()


def _lessons_learned() -> list[Entry] | None:
    try:
        return lessons_review.learned(lessons.history())
    except lessons.LessonsRefused:
        return None


def _learned(change: MemoryChange, origins: Origins) -> Entry:
    return Entry(
        id=_MEMORY + change.id,
        kind="learned",
        at=change.at,
        text=as_you(change.text),
        detail=origins.of(change).words(),
        origin="memory",
        link=Link("memory", tab="learned"),
    )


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
    at, _, entry_id = before.partition("|")
    try:
        return float(at), entry_id
    except ValueError:
        return float("inf"), ""


def _seen(entry: Entry, seen: set[str], now: float) -> bool:
    return entry.live is not None or entry.id in seen or entry.at < now - trail_seen.SEEN_AFTER


def _opens(
    database: sqlite3.Connection,
    page: list[Entry],
    connected: list[Connection],
    apps: dict[str, str],
) -> dict[str, TrailOpens]:
    card_entries = [
        (entry.id, entry.id.removeprefix(trail_cards.CARD))
        for entry in page
        if entry.id.startswith(trail_cards.CARD)
    ]
    if not card_entries:
        return {}
    by_id = {card.id: card for card in find_cards(database, [cid for _, cid in card_entries])}
    opens: dict[str, TrailOpens] = {}
    for entry_id, card_id in card_entries:
        card = by_id.get(card_id)
        if (
            card is None
            or card.status != "sent"
            or not card.result_link
            or not card.result_link.startswith("https://")
        ):
            continue
        try:
            link_app = sent_link_app(card, connected, apps)
        except ValueError:
            continue
        if link_app:
            opens[entry_id] = TrailOpens(url=card.result_link, app=link_app)
    return opens


def _financial_key(entry: Entry) -> str | None:
    if not entry.worth_shown:
        return None
    prefix, _, identifier = entry.id.partition(":")
    if prefix == "card":
        return "approval:" + identifier
    return "execution:" + identifier if prefix in {"result", "run", "answer"} else None


def _detail(entry: Entry) -> str | None:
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
    rpc(
        "trail.list",
        list_trail,
        (
            "Everything Atlas did, made and learned, newest first, a page at a time: decided"
            " cards, answers, routine runs, briefs, published files, memory and Rolodex"
            " learning and inbox reads, with the Trail's counts and today's."
        ),
    ),
    rpc("trail.read", read_trail, "Marks Trail rows seen, so What Atlas did stops raising them."),
    rpc(
        "trail.shown",
        shown_results,
        (
            "Says which Results Home's Today's output drew, which starts the money research of"
            " each one behind a card, once; reading them (trail.list) starts nothing."
        ),
    ),
    rpc(
        "trail.dismissed",
        card_attention.dismissed,
        (
            "The cards the user dismissed, newest first, each of which trail.bring_back can"
            " bring back."
        ),
    ),
    rpc(
        "trail.bring_back",
        card_attention.bring_back,
        (
            "Bring a dismissed Atlas card back to Home (with the approval cards its Dismiss"
            " took), or a dismissed approval card back to waiting for the user's yes."
        ),
    ),
    rpc(
        "card.seen",
        cards_seen,
        (
            "Says which cards were on screen in a focused window on Needs you or Home, or"
            " opened from their notice; the engine keeps the first time each was seen, for the"
            " Cards log."
        ),
    ),
    rpc(
        "trail.dismiss_reason",
        card_attention.dismiss_reason,
        (
            "Keeps the user's reason on their Dismiss of a card of Atlas's own work (Not"
            " useful, Already handled, Wrong time, Stop bringing these); Stop bringing these is"
            " also a Preference."
        ),
    ),
    rpc(
        "trail.undo",
        undo_record,
        (
            "Undo what a record did, at the user's press: a skill the skill review saved itself"
            " is taken away, or an update put back as it was, only while it is still as Atlas"
            " saved it; otherwise nothing changes and the answer says so. Undoing it again"
            " changes nothing."
        ),
    ),
)
