"""Read retained routine results and admit discussion without reopening the completed occurrence:
the user's own conversation about one run, reading the Chat surface with the run attached as
Atlas's, and the routine tools for an explicit request to run it again or change it (on a
brief's card, the skill tools for a lasting change to that kind of brief)."""

import json
import sqlite3
import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any, cast

from atlas import config
from atlas.api import artifacts, card_attention, card_ends, secure_forms
from atlas.api.artifacts import text_preview
from atlas.api.card_about import about
from atlas.api.card_views import cards_viewed
from atlas.api.connection_holds import holds_by_connection
from atlas.api.contracts.approvals import ApprovalCard
from atlas.api.contracts.artifacts import ArtifactParams
from atlas.api.contracts.executions import (
    ExecutionAnswer,
    ExecutionAskParams,
    ExecutionAskResult,
    ExecutionCard,
    ExecutionGetResult,
    ExecutionListParams,
    ExecutionListResult,
    ExecutionOrigin,
    ExecutionOriginKind,
    ExecutionParams,
    OpenItemTracking,
    ProductivityCategory,
)
from atlas.api.contracts.financial import FinancialView
from atlas.api.contracts.message_files import MessageFileView
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.contracts.stored_sessions import HistoryMessage
from atlas.api.contracts.tasks import TaskView
from atlas.api.contracts.worth import Worth, WorthEstimate
from atlas.api.history import history_messages
from atlas.api.routines import Connection
from atlas.api.rpc_errors import RpcError
from atlas.api.task_views import view as task_view
from atlas.harness.rep_time import on_rep_clock
from atlas.store import (
    approval_attention,
    briefs,
    card_dismissals,
    card_estimates,
    card_liveness,
    card_urgency,
    card_worth,
    closing_word_jobs,
    connections,
    execution_attention,
    execution_cards,
    financial,
    financial_accounting,
    info_card_ids,
    open_items,
    published_files,
    review_sources,
    rolodex_pages,
    routines,
    sessions,
    stuck_cards,
    stuck_needs,
    task_inputs,
    tasks,
    unread_sources,
    waits,
    working_day,
)
from atlas.store.approvals import Card, find_card
from atlas.store.db import transaction
from atlas.store.lifecycles import TASKS

# The most cards Home and Approvals list, counted after the results that faded are dropped.
_MOST_LISTED = 200


@dataclass(frozen=True)
class _Reads:
    """What every card's view reads of the whole profile, read once a request however many cards
    it shows (live 2026-10-26 a list of 119 cards read 4,100 tasks once per card, ~20 s, and the
    engine was too busy to finish connecting to Google): each task by the root of its work, and
    the answers and published files."""

    by_root: dict[str, list[tasks.Task]]
    answers: list[tuple[Any, ...]]
    files: list[published_files.PublishedFile]
    holds: dict[str, tuple[str | None, ...]]
    # The connections that need reconnecting, by id.
    reconnecting: dict[str, connections.Connection]
    # The money in play, which the cards' money and their approval cards' read of every benefit
    # (financial.views): read for each card, a list of 200 took 3 s (ESO-185).
    in_play: dict[str, financial_accounting.InPlay]


def _stuck_need(
    database: sqlite3.Connection,
    card: execution_cards.Card,
    stuck: stuck_cards.Stuck,
    reads: _Reads,
) -> str:
    """The stuck card's need line; a connection Atlas stopped watching says what its Try again
    does, and why when a reader of it has gone unread for an hour (`store.unread_sources`)."""
    watched = (
        connections.find_connection(database, card.origin_id)
        if card.origin_kind == "connection" and card.origin_id and stuck.fix == "try_again"
        else None
    )
    if watched is not None:
        return stuck_needs.watching(
            watched.app_name, sorted(unread_sources.products(database, watched.id))
        )
    lost = (
        reads.reconnecting.get(card.origin_id or "") if card.origin_kind == "connection" else None
    )
    return stuck_needs.need(
        stuck.fix,
        stuck.connector,
        stuck.reason,
        lost_app=lost.app_name if lost and lost.provider == stuck.connector else None,
        holds=reads.holds.get(card.origin_id or "", ()),
        accounts=list(reads.reconnecting.values()),
    )


def _reads(database: sqlite3.Connection) -> _Reads:
    by_root: dict[str, list[tasks.Task]] = {}
    for task in tasks.list_tasks(database):
        by_root.setdefault(tasks.root(database, task).id, []).append(task)
    return _Reads(
        by_root,
        database.execute("SELECT * FROM execution_answers ORDER BY answered_at").fetchall(),
        published_files.list_files(database),
        holds_by_connection(database),
        {
            account.id: account
            for account in connections.list_connections(database)
            if account.state == "needs_reconnect"
        },
        financial_accounting.in_play(database),
    )


@dataclass(frozen=True)
class _Work:
    """A card's work as its view and its needs-you read it."""

    task: tasks.Task
    followups: list[tasks.Task]
    family: set[str]
    stuck: stuck_cards.Stuck | None
    reviews: list[Card]
    needs_you: bool


def _work(connection: Connection, card: execution_cards.Card, reads: _Reads) -> _Work:
    task = tasks.find(connection.database, card.task_id)
    assert task is not None
    followups = [
        found
        for row in connection.database.execute(
            "SELECT task_id FROM execution_followups WHERE execution_id=?", (task.id,)
        )
        if (found := tasks.find(connection.database, row[0]))
    ]
    members = [
        each
        for root in dict.fromkeys([task.id, *(f.id for f in followups)])
        for each in reads.by_root.get(root, [])
    ]
    family = {each.id for each in members}
    stuck = stuck_cards.find(connection.database, card.task_id)
    reviews = [
        found
        for review in execution_cards.reviews(connection.database, card.task_id)
        if (found := find_card(connection.database, review))
    ]
    pending = [r.id for r in reviews if r.status == "pending"]
    aside = approval_attention.until(connection.database, pending)
    waiting = [r for r in pending if r not in aside]
    needs_you = (
        stuck is not None
        or bool(waiting)
        or any(
            t.id in family
            and not t.superseded
            and t.status == "waiting"
            # A wait on approval cards needs the rep only through them (`waiting`), so a card
            # set aside stops counting.
            and waits.meaning(t.wait_reason) in {"question", "stuck", None}
            for t in members
        )
    )
    return _Work(task, followups, family, stuck, reviews, needs_you)


_TRACKING: dict[str, OpenItemTracking] = {
    "active": "active",
    "paused": "paused",
    "stopped": "stopped",
}


def _tracking(database: sqlite3.Connection, card: execution_cards.Card) -> OpenItemTracking | None:
    """How Atlas follows the card's Open item while it is open; None with no open item (closed,
    or none), so no Pause, Stop or Resume shows."""
    item = open_items.get(database, card.open_item_id) if card.open_item_id else None
    if item is None or item.status != "open":
        return None
    return _TRACKING.get(item.monitoring)


def view(connection: Connection, card: execution_cards.Card) -> ExecutionCard:
    reads = _reads(connection.database)
    return _views(connection, [(card, _work(connection, card, reads))], reads)[0]


def _views(
    connection: Connection, shown: list[tuple[execution_cards.Card, _Work]], reads: _Reads
) -> list[ExecutionCard]:
    """Each of `shown` as the user sees it, in order: their approval cards viewed together and
    their money read together, which once per card were most of a look at 200 cards (ESO-185)."""
    reviewed = {
        each.id: each
        for each in cards_viewed(
            connection.database,
            [review for _, work in shown for review in work.reviews],
            now=connection.accounts.clock().timestamp(),
            in_play=reads.in_play,
        )
    }
    money = financial.views(
        connection.database, ["execution:" + card.task_id for card, _ in shown], reads.in_play
    )
    return [
        _view(
            connection,
            card,
            work,
            reads,
            [reviewed[review.id] for review in work.reviews],
            money.get("execution:" + card.task_id),
        )
        for card, work in shown
    ]


def _view(
    connection: Connection,
    card: execution_cards.Card,
    work: _Work,
    reads: _Reads,
    reviews: list[ApprovalCard],
    money: dict[str, Any] | None,
) -> ExecutionCard:
    task, followups, family, stuck = work.task, work.followups, work.family, work.stuck
    # Each member's root session: the session of the task at the top of its Subagents.
    roots = {
        each.id: top.session_id
        for top in [task, *followups]
        for each in reads.by_root.get(top.id, [])
    }
    attention = execution_attention.find(connection.database, card.task_id)
    estimate = card_estimates.find(connection.database, card.task_id)
    worth = card_worth.worth_of_work(connection.database, card.task_id)
    if card.routine_id and card.routine_id.startswith("brief:"):
        worth, estimate = None, None
    shown_task = task_view(connection.database, task)
    return ExecutionCard(
        area=shown_task.area,
        **_financial_fields(card, money, reviews),
        about=about(connection.database, card),
        worth=Worth(**asdict(worth)) if worth else None,
        estimate=WorthEstimate(**asdict(estimate)) if estimate else None,
        prepared_files=execution_cards.prepared(connection.database, card.task_id),
        reviews=reviews,
        secure_forms=secure_forms.of_tasks(connection.database, sorted(family)),
        set_aside_until=attention.until_at,
        dismissed=attention.dismissed,
        withdrawn_reason=_withdrawn(connection.database, card.task_id, attention),
        stuck_reason=stuck.reason if stuck else None,
        stuck_fix=stuck.fix if stuck else None,
        stuck_connector=stuck.connector if stuck else None,
        stuck_need=_stuck_need(connection.database, card, stuck, reads) if stuck else None,
        stuck_by_atlas=bool(stuck and stuck.said),
        needs_you=work.needs_you,
        status_card=execution_cards.is_status(connection.database, card.task_id),
        open_item_id=card.open_item_id,
        tracking=_tracking(connection.database, card),
        own_work=execution_cards.own_work_card(connection.database, card.task_id) is not None,
        urgency=card_urgency.of(
            connection.database, card, now=connection.accounts.clock().timestamp()
        )
        if work.needs_you
        else None,
        ends=card_ends.of(connection.database, card.task_id) if work.needs_you else None,
        answers=[
            ExecutionAnswer(
                task_id=row[0],
                question_id=row[1],
                questions=json.loads(row[2]),
                answer=row[3],
                answered_at=row[4],
                files=[
                    MessageFileView.model_validate(file)
                    for file in task_inputs.retained(connection.database, row[0], row[1])
                ],
            )
            for row in reads.answers
            if row[0] in family
        ],
        id=task.id,
        routine_id=card.routine_id,
        origin=ExecutionOrigin(
            kind=cast(ExecutionOriginKind, card.origin_kind),
            id=card.origin_id or card.routine_id or card.task_id,
        ),
        evidence=json.loads(attention.evidence_json),
        communication=card.communication,
        your_move=card.your_move,
        title=card.title,
        scheduled_at=card.scheduled_at,
        task=shown_task,
        files=[
            artifacts.view(connection.database, f, roots.get(f.task_id))
            for f in reads.files
            if f.task_id in family
        ],
        followups=[task_view(connection.database, t) for t in followups],
        discussion=history_messages(
            sessions.display_history(connection.database, card.discussion_session_id),
            shown_cards=info_card_ids.shown_in(connection.database, card.discussion_session_id),
            closing_jobs=closing_word_jobs.in_session(
                connection.database, card.discussion_session_id
            ),
        )
        if card.discussion_session_id
        else [],
    )


async def list_cards(
    connection: card_attention.DeskConnection, params: ExecutionListParams
) -> ExecutionListResult:
    """The cards on Home and Approvals: none set aside or dismissed, and no result the rep left
    untouched past the end of its working day or its own moment (`card_liveness.faded`),
    which What Atlas did keeps; with `set_aside`, only the ones set aside, which Approvals lists
    apart."""
    now = connection.accounts.clock().timestamp()
    card_attention.wake(connection.database, now, connection.accounts.desk)
    return cards_listed(connection, params)


def cards_listed(connection: Connection, params: ExecutionListParams) -> ExecutionListResult:
    """What `list_cards` answers once every card whose morning came is back (which each pass's
    `card_attention` step does too); reads only."""
    now = connection.accounts.clock().timestamp()
    reads = _reads(connection.database)
    with rolodex_pages.one_read():
        if params.set_aside:
            aside = execution_cards.set_aside_cards(connection.database)[:_MOST_LISTED]
            worked = [(card, _work(connection, card, reads)) for card in aside]
            return ExecutionListResult(
                cards=[_listed(card, params) for card in _views(connection, worked, reads)]
            )
        shown: list[tuple[execution_cards.Card, _Work]] = []
        gone = briefs.off_home(connection.database, now)
        day = working_day.current()
        for card in execution_cards.list_cards(connection.database):
            if len(shown) == _MOST_LISTED:
                break
            if card.task_id in gone:
                continue
            work = _work(connection, card, reads)
            # Home's needs-you (`_work`): an approval card set aside stops counting, so a card
            # whose only wait is on it fades like any Finding.
            if not card_liveness.faded(
                connection.database,
                card,
                needs_you=work.needs_you,
                status=work.task.status,
                now=now,
                day=day,
            ):
                shown.append((card, work))
        return ExecutionListResult(
            cards=[_listed(card, params) for card in _views(connection, shown, reads)]
        )


def _listed(card: ExecutionCard, params: ExecutionListParams) -> ExecutionCard:
    """The card as a list carries it: its discussion's words without each reply's steps and
    cards, which no desktop draws on a card; `execution.get` and the discussion's session keep
    them, and they were most of what a list of up to 200 cards sent
    (tests/api/test_first_read_budgets.py). Asked for the newest exchange, only the user's last
    message and what came after it, which is what the card shows until it opens; asked for the
    live follow-ups, each still going and the newest, all a card draws of them."""
    whole = card.discussion
    kept = whole[_newest_exchange(whole) :] if params.discussion == "newest" else whole
    followups = _live(card.followups) if params.followups == "live" else card.followups
    return card.model_copy(
        update={
            "discussion": [m.model_copy(update={"parts": []}) for m in kept],
            "discussion_left_out": len(whole) - len(kept),
            "followups": followups,
            "followups_left_out": len(card.followups) - len(followups),
        }
    )


def _live(followups: list[TaskView]) -> list[TaskView]:
    """The follow-ups still going, and the newest, oldest first."""
    return [
        task
        for at, task in enumerate(followups)
        if at == len(followups) - 1 or task.status not in TASKS.group("finished")
    ]


def _newest_exchange(discussion: list[HistoryMessage]) -> int:
    """Where the discussion's newest exchange starts: the user's last message, else its last."""
    asked = [at for at, message in enumerate(discussion) if message.role == "rep"]
    return asked[-1] if asked else max(len(discussion) - 1, 0)


async def get(connection: Connection, params: ExecutionParams) -> ExecutionGetResult:
    card = execution_cards.find(connection.database, params.task_id)
    if card is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "This execution is no longer kept.")
    return ExecutionGetResult(card=view(connection, card))


async def ask(connection: Connection, params: ExecutionAskParams) -> ExecutionAskResult:
    """Admit a separate scoped follow-up; answers to an active wait use task.answer instead."""
    card = (await get(connection, ExecutionParams(task_id=params.task_id))).card
    if card.task.status not in TASKS.group("finished"):
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS, "Answer the question or finish this execution first."
        )
    metadata = execution_cards.find(connection.database, params.task_id)
    assert metadata is not None
    session_id = metadata.discussion_session_id or uuid.uuid4().hex
    if (current := tasks.current(connection.database, session_id)) and not tasks.terminal(current):
        raise RpcError(
            RpcErrorCode.SESSION_BUSY, "Atlas is still working on this execution's discussion."
        )
    source_sequence = review_sources.current(connection.database)
    source, cut = await _evidence(connection, card)
    run = _the_run(connection, card)
    brief = execution_cards.is_brief(connection.database, card.id)
    with transaction(connection.database):
        connection.agent.run(
            session_id,
            params.text,
            trigger="job",
            toolset="brief_discussion" if brief else "discussion",
            surface="chat",
            model_text=(
                f"{params.text}\n\nAttached by Atlas, the run they're asking about: {run}, "
                f"{_STATUS.get(card.task.status, card.task.status)}"
                + (f"; shortened: {', '.join(cut)}" if cut else "")
                + f"\n{source}"
            ),
            instructions=_asking_about_a_brief(run) if brief else _asking_about(card, run),
        )
        task = tasks.current(connection.database, session_id)
        assert task is not None
        review_sources.snapshot(connection.database, task.id, before=source_sequence)
        connection.database.execute(
            "UPDATE execution_cards SET discussion_session_id=? WHERE task_id=?",
            (session_id, card.id),
        )
        connection.database.execute(
            "INSERT INTO execution_followups VALUES(?,?)", (task.id, card.id)
        )
        connection.database.execute(
            "UPDATE tasks SET status='ready',owner=NULL,lease_until=0 WHERE id=?", (task.id,)
        )
    return ExecutionAskResult(task_id=task.id, session_id=session_id)


# How the run asked about ended, as its attachment says.
_STATUS = {"completed": "finished", "stopped": "stopped", "failed": "failed"}


def _the_run(connection: Connection, card: ExecutionCard) -> str:
    """The run as the discussion names it: its routine (else its card) and when it ran."""
    routine = routines.find(connection.database, card.routine_id) if card.routine_id else None
    at = on_rep_clock(datetime.fromtimestamp(card.scheduled_at, UTC), config.rep_timezone())
    return f"{routine.name if routine else card.title}, run at {at}"


def _asking_about(card: ExecutionCard, run: str) -> str:
    """The discussion's own instructions: the user's question about one run, answered from what
    came with it; an explicit request to run its routine again or change it is a new request."""
    about = (
        f"The user is asking about one run of a routine: {run}."
        if card.routine_id
        else f"The user is asking about one piece of Atlas's work: {run}."
    )
    return (
        f"{about} Its result and files come with the question as your evidence. Answer from "
        "them first, and say what they don't show.\n"
        "Questions about this run don't change the routine. If the user explicitly asks to run "
        "it again or to change it (its schedule, instructions or what it reads), treat that as a "
        "new request: UpdateRoutine's run starts it again now, and its update makes the "
        "change, which saves without a yes."
    )


def _asking_about_a_brief(run: str) -> str:
    """A brief's discussion's own instructions: the user's question about one brief, answered
    from what came with it; a lasting change to that kind of brief is the user's own version of its
    skill, and a change to this brief alone stays in the conversation."""
    return (
        f"The user is asking about one of their briefs: {run}. Its result and files come with "
        "the question as your evidence. Answer from them first, and say what they don't show.\n"
        "A change the user wants in every later brief of this kind is their own version of the "
        "brief's skill: load the skill with Skill, change only what they asked, save it with "
        "UpdateSkill and confirm in one line once it's saved; deleting it with UpdateSkill goes "
        "back to Atlas's own. Which meetings get a brief is UpdateBriefNotes' set_meetings "
        "switch, and whether a write-up updates the CRM its set_crm switch. A change they want "
        "in this brief alone isn't saved: give it here."
    )


async def _evidence(connection: Connection, card: ExecutionCard) -> tuple[str, list[str]]:
    """The run's card and its files' text as JSON, and what was left out or cut short."""
    evidence = card.model_dump(mode="json")
    excerpts: list[dict[str, object]] = []
    cut: list[str] = []
    if len(card.files) > 8:
        cut.append(f"{len(card.files) - 8} of its files left out")
    for file in card.files[:8]:
        if file.size > 8_000_000:
            excerpts.append({"name": file.name, "problem": "Too large for a discussion preview."})
            cut.append(f"{file.name} left out (too large)")
            continue
        try:
            result = await text_preview(connection, ArtifactParams(id=file.id))
            truncated = result.truncated or len(result.content) > 12_000
            excerpts.append(
                {"name": file.name, "content": result.content[:12_000], "truncated": truncated}
            )
            if truncated:
                cut.append(f"{file.name} cut to its start")
        except RpcError as error:
            excerpts.append({"name": file.name, "problem": str(error)})
    evidence["file_excerpts"] = excerpts
    return json.dumps(evidence, ensure_ascii=False), cut


def _withdrawn(
    database: sqlite3.Connection, task_id: str, attention: execution_attention.Attention
) -> str | None:
    dismissal = card_dismissals.find(database, task_id) if attention.dismissed else None
    return dismissal.withdrawn_reason if dismissal else None


def _financial_fields(
    card: execution_cards.Card,
    financial_value: dict[str, Any] | None,
    reviews: list[ApprovalCard],
) -> dict[str, Any]:
    """The work card's money and its tag with the tag's reason: its own research's, else the one
    Atlas chose for it, else, when it brought no card of its own but drafts for the user's yes,
    theirs (the first with money, else the first)."""
    category, reason = _tag(card, reviews)
    return dict(
        financial=FinancialView(**financial_value) if financial_value else None,
        category=cast(
            ProductivityCategory,
            financial_value["category"]
            if financial_value and financial_value["category"]
            else category,
        ),
        category_reason=financial_value["assessment"]["reason"]
        if financial_value and financial_value["assessment"]
        else reason,
    )


def _tag(card: execution_cards.Card, reviews: list[ApprovalCard]) -> tuple[str, str]:
    if card.chosen_category:
        return card.chosen_category, card.category_reason
    drafted = next((r for r in reviews if r.category != "answer"), reviews[0] if reviews else None)
    return (drafted.category, drafted.category_reason) if drafted else ("answer", "")
