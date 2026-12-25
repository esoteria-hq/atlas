"""Retained routine results, and the user's own conversation about one run."""

import json
import sqlite3
import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any, cast

from atlas import config
from atlas.api import artifacts, card_attention, execution_reads, secure_forms, task_views
from atlas.api.artifacts import text_preview
from atlas.api.card_about import about
from atlas.api.card_views import cards_viewed
from atlas.api.contracts.approvals import ApprovalCard
from atlas.api.contracts.artifacts import ArtifactParams
from atlas.api.contracts.executions import (
    ActiveExecution,
    DismissedExecution,
    ExecutionAnswer,
    ExecutionAskParams,
    ExecutionAskResult,
    ExecutionCard,
    ExecutionDisposition,
    ExecutionGetResult,
    ExecutionListParams,
    ExecutionListResult,
    ExecutionOpenItem,
    ExecutionOrigin,
    ExecutionOriginKind,
    ExecutionParams,
    ExecutionStuck,
    OpenItemTracking,
    ProductivityCategory,
    SetAsideExecution,
    StuckConnect,
    StuckTakeOver,
    StuckTryAgain,
)
from atlas.api.contracts.financial import FinancialView
from atlas.api.contracts.message_files import MessageFileView
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.contracts.stored_sessions import AttachedCard, HistoryMessage
from atlas.api.contracts.tasks import TaskView
from atlas.api.contracts.teammates import PrimaryDeliveryLink
from atlas.api.contracts.worth import Worth, WorthEstimate
from atlas.api.execution_reads import Reads, ViewBatch, Work
from atlas.api.history import history_messages
from atlas.api.routines import Connection
from atlas.api.rpc_errors import RpcError
from atlas.harness.rep_time import on_rep_clock
from atlas.store import (
    briefs,
    campaigns,
    card_dismissals,
    card_estimates,
    card_liveness,
    card_urgency,
    card_worth,
    chat_areas,
    chat_questions,
    closing_word_jobs,
    display_metadata,
    execution_attention,
    execution_cards,
    financial,
    info_card_ids,
    review_sources,
    rolodex_pages,
    routines,
    sessions,
    stuck_cards,
    stuck_needs,
    task_inputs,
    task_states,
    task_todos,
    tasks,
    unread_sources,
    working_day,
)
from atlas.store.approvals import find_cards
from atlas.store.db import transaction
from atlas.store.lifecycles import TASKS
from atlas.work_areas import WorkArea

_MOST_LISTED = 200
_TRACKING: dict[str, OpenItemTracking] = {
    "active": "active",
    "paused": "paused",
    "stopped": "stopped",
}


def _stuck_need(
    database: sqlite3.Connection,
    card: execution_cards.Card,
    stuck: stuck_cards.Stuck,
    reads: Reads,
) -> str:
    watched = (
        reads.connections_by_id.get(card.origin_id)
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


def view(connection: Connection, card: execution_cards.Card) -> ExecutionCard:
    reads = execution_reads.load_reads(connection.database)
    return _views(connection, [(card, execution_reads.work_for(card, reads))], reads)[0]


def _views(
    connection: Connection,
    shown: list[tuple[execution_cards.Card, Work]],
    reads: Reads,
    *,
    listed_params: ExecutionListParams | None = None,
) -> list[ExecutionCard]:
    database = connection.database
    now = connection.accounts.clock().timestamp()
    all_review_ids = [rid for _, work in shown for rid in work.review_ids]
    cards_by_id = {c.id: c for c in find_cards(database, all_review_ids)} if all_review_ids else {}
    reviewed = {
        each.id: each
        for each in cards_viewed(
            database,
            [cards_by_id[rid] for rid in all_review_ids if rid in cards_by_id],
            now=now,
            in_play=reads.in_play,
        )
    }
    money = financial.views(
        database, ["execution:" + card.task_id for card, _ in shown], reads.in_play
    )
    kept_followups = {
        card.task_id: (
            _live_tasks(work.followups)
            if listed_params is not None and listed_params.followups == "live"
            else work.followups
        )
        for card, work in shown
    }
    batch = execution_reads.load_view_batch(database, shown, reads, kept_followups, listed_params)
    return [
        _view(
            connection,
            _CardViewInput(
                card=card,
                work=work,
                reads=reads,
                batch=batch,
                reviews=[reviewed[rid] for rid in work.review_ids if rid in reviewed],
                money=money.get("execution:" + card.task_id),
                shown_followups=kept_followups[card.task_id],
                now=now,
            ),
        )
        for card, work in shown
    ]


@dataclass(frozen=True)
class _CardViewInput:
    card: execution_cards.Card
    work: Work
    reads: Reads
    batch: ViewBatch
    reviews: list[ApprovalCard]
    money: dict[str, Any] | None
    shown_followups: list[tasks.Task]
    now: float


def _card_worth(
    database: sqlite3.Connection, card: execution_cards.Card, work: Work, batch: ViewBatch
) -> tuple[Any, card_estimates.Estimate | None]:
    if card.routine_id and card.routine_id.startswith("brief:"):
        return None, None
    estimate = batch.estimates.get(card.task_id)
    worth = next(
        (
            found
            for rid in work.review_ids
            if (found := batch.review_worths.get(rid)) is not None and found.deal_id is not None
        ),
        None,
    )
    if worth is None and (
        card.task_id in batch.app_items_by_card or card.task_id in batch.brief_meetings
    ):
        worth = card_worth.worth_of_work(database, card.task_id)
    return worth, estimate


def _prepared_files(
    database: sqlite3.Connection, card: execution_cards.Card, family: set[str], reads: Reads
) -> list[str]:
    linked = list(json.loads(card.communication_refs).get("files", []))
    if not linked:
        return []
    owned = {f.id for f in reads.files if f.task_id in family}
    if not all(fid in owned for fid in linked):
        owned |= execution_cards.owned_files(database, card.task_id, linked)
    return [fid for fid in linked if fid in owned]


def _card_urgency(
    card: execution_cards.Card, work: Work, batch: ViewBatch, now: float
) -> card_urgency.Urgency | None:
    if not (work.needs_you or card.task_id in batch.urgent_ids):
        return None
    item_info = batch.items.get(card.open_item_id) if card.open_item_id else None
    zone = config.rep_timezone()
    return execution_reads.urgency_for(
        is_urgent=card.task_id in batch.urgent_ids,
        deadline=item_info[2] if item_info else None,
        now=now,
        today=datetime.fromtimestamp(now, zone).date(),
        zone=zone,
    )


def _batch_task_view(
    database: sqlite3.Connection,
    task: tasks.Task,
    card: execution_cards.Card,
    reads: Reads,
    batch: ViewBatch,
) -> TaskView:
    root = reads.root_of.get(task.id)
    if root is not None:
        dest = reads.followup_parent.get(root) or (root if root == card.task_id else None)
        pcard = (
            (card if card.origin_kind != "routine" else None)
            if dest == card.task_id
            else task_views.private_card(database, task)
        )
    else:
        pcard = task_views.private_card(database, task)
    question = chat_questions.pending(database, task)
    todos = None
    if pcard is None and task.id in batch.todo_tasks:
        page = task_todos.page(database, task.id, limit=8)
        if page.total:
            todos = task_views.todo_page(page)
    return TaskView.model_validate(task).model_copy(
        update={
            "area": batch.areas.get(task.session_id),
            "optional_question_id": question.call_id if question else None,
            "human_control": task_views.human_control(database, task)
            if task.id in batch.takeover_tasks
            else None,
            "held_line": task_views.held_line(task),
            "result": pcard.communication or ""
            if pcard and task.id == pcard.task_id
            else ""
            if pcard
            else task.result,
            "todos": todos,
            "campaigns": [
                task_views.campaign_view(database, c)
                for c in campaigns.list_campaigns(database, task_id=task.id)
            ]
            if task.id in batch.campaign_tasks
            else [],
        }
    )


def _view(connection: Connection, data: _CardViewInput) -> ExecutionCard:
    database = connection.database
    card, work, reads, batch = data.card, data.work, data.reads, data.batch
    task, family, stuck = work.task, work.family, work.stuck
    roots = {
        each.id: top.session_id
        for top in [task, *work.followups]
        for each in reads.by_root.get(top.id, [])
    }
    attention = batch.attentions.get(card.task_id) or execution_attention.Attention(card.task_id)
    worth, estimate = _card_worth(database, card, work, batch)
    shown_task = _batch_task_view(database, task, card, reads, batch)
    chat_session_id, discussion, left_out = _discussion_view(connection, card, batch)
    forms = [
        secure_forms.view(form)
        for _, form in sorted(
            (pair for tid in family for pair in batch.forms_by_task.get(tid, ())),
            key=lambda pair: (pair[1].asked_at, pair[0]),
        )
    ]
    item_info = batch.items.get(card.open_item_id) if card.open_item_id else None
    tracking = _TRACKING.get(item_info[1]) if item_info and item_info[0] == "open" else None
    return ExecutionCard(
        area=shown_task.area,
        **_financial_fields(card, data.money, data.reviews),
        about=batch.abouts[card.task_id],
        worth=Worth(**asdict(worth)) if worth else None,
        estimate=WorthEstimate(**asdict(estimate)) if estimate else None,
        prepared_files=_prepared_files(database, card, family, reads),
        reviews=data.reviews,
        secure_forms=forms,
        disposition=_disposition(database, card.task_id, attention),
        stuck=_stuck_view(database, card, stuck, reads),
        needs_you=work.needs_you,
        status_card=card.task_id in batch.status_ids,
        open_item=ExecutionOpenItem(id=card.open_item_id, tracking=tracking)
        if card.open_item_id
        else None,
        own_work=card.task_id in batch.own_work_ids,
        urgency=_card_urgency(card, work, batch, data.now),
        ends=batch.ends.get(card.task_id) if work.needs_you else None,
        answers=[
            ExecutionAnswer(
                task_id=row[0],
                question_id=row[1],
                questions=json.loads(row[2]),
                answer=row[3],
                answered_at=row[4],
                files=[
                    MessageFileView.model_validate(file)
                    for file in task_inputs.retained(database, row[0], row[1])
                ]
                if (row[0], row[1]) in batch.answer_file_keys
                else [],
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
            artifacts.view(database, f, roots.get(f.task_id))
            for f in reads.files
            if f.task_id in family
        ],
        followups=[_batch_task_view(database, t, card, reads, batch) for t in data.shown_followups],
        followups_left_out=len(work.followups) - len(data.shown_followups),
        chat_session_id=chat_session_id,
        primary_delivery=(
            PrimaryDeliveryLink(
                teammate_id=delivery.teammate_id,
                session_id=delivery.session_id,
                message_id=delivery.message_id,
                delivered_at=delivery.delivered_at,
            )
            if (delivery := batch.primary_deliveries.get(card.task_id)) is not None
            else None
        ),
        discussion=discussion,
        discussion_left_out=left_out,
    )


def _discussion_view(
    connection: Connection, card: execution_cards.Card, batch: ViewBatch
) -> tuple[str | None, list[HistoryMessage], int]:
    sid = card.discussion_session_id
    if not sid:
        return None, [], 0
    if batch.session_sources.get(sid) == "chat":
        return sid, [], 0
    if batch.discussions is not None:
        kept, left_out = batch.discussions.get(sid, ([], 0))
        return None, kept, left_out
    return (
        None,
        history_messages(
            sessions.display_history(connection.database, sid),
            shown_cards=info_card_ids.shown_in(connection.database, sid),
            closing_jobs=closing_word_jobs.in_session(connection.database, sid),
        ),
        0,
    )


async def list_cards(
    connection: card_attention.DeskConnection, params: ExecutionListParams
) -> ExecutionListResult:
    """The cards on Home and Approvals: none set aside or dismissed, and no result the user left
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
    reads = execution_reads.load_reads(connection.database)
    with rolodex_pages.one_read():
        if params.set_aside:
            aside = execution_cards.set_aside_cards(connection.database)[:_MOST_LISTED]
            worked = [(card, execution_reads.work_for(card, reads)) for card in aside]
            return ExecutionListResult(
                cards=_views(connection, worked, reads, listed_params=params)
            )
        shown: list[tuple[execution_cards.Card, Work]] = []
        gone = briefs.off_home(connection.database, now)
        day = working_day.current()
        for card in execution_cards.list_cards(connection.database):
            if len(shown) == _MOST_LISTED:
                break
            if card.task_id in gone:
                continue
            work = execution_reads.work_for(card, reads)
            if not _is_faded(card, work, reads, now=now, day=day):
                shown.append((card, work))
        return ExecutionListResult(cards=_views(connection, shown, reads, listed_params=params))


def _is_faded(
    card: execution_cards.Card,
    work: Work,
    reads: Reads,
    *,
    now: float,
    day: working_day.WorkingDay,
) -> bool:
    if work.needs_you or work.task.status != "completed" or card.discussion_session_id is not None:
        return False
    came = card.shown_at if card.shown_at is not None else card.scheduled_at
    seen_at = reads.seen_at.get(card.task_id)
    ends = (
        came + card_liveness.UNSEEN_CEILING
        if seen_at is None
        else day.end_after(max(came, seen_at))
    )
    if (moment := reads.moments.get(card.task_id)) is not None:
        ends = min(ends, moment)
    return now >= ends


def _live_tasks(followups: list[tasks.Task]) -> list[tasks.Task]:
    return [
        task
        for at, task in enumerate(followups)
        if at == len(followups) - 1 or task.status not in TASKS.group("finished")
    ]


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
        task_states.release_to_ready(connection.database, task.id)
    return ExecutionAskResult(task_id=task.id, session_id=session_id)


@dataclass(frozen=True)
class ChatCardContext:
    """Card evidence attached to a normal chat turn started from a result card."""

    execution_id: str
    model_block: str
    area: WorkArea | None


async def chat_context(connection: Connection, task_id: str | None) -> ChatCardContext | None:
    """Resolve `task_id` into the evidence block sent to the model on a normal chat message."""
    if task_id is None:
        return None
    metadata = execution_cards.find(connection.database, task_id)
    if metadata is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "This card is no longer kept.")
    card = view(connection, metadata)
    source, cut = await _evidence(connection, card)
    run = _the_run(connection, card)
    brief = execution_cards.is_brief(connection.database, card.id)
    guidance = _asking_about_a_brief(run) if brief else _asking_about(card, run)
    header = (
        f"Attached by Atlas, the card the user is asking about: {run}, "
        f"{_STATUS.get(card.task.status, card.task.status)}"
        + (f"; shortened: {', '.join(cut)}" if cut else "")
    )
    return ChatCardContext(
        execution_id=card.id,
        model_block=f"{header}\n{guidance}\n{source}",
        area=card.area,
    )


def _attached_card(database: sqlite3.Connection, task_id: str) -> AttachedCard | None:
    """Compact summary of an execution card attached to a chat message; None if no longer kept."""
    card = execution_cards.find(database, task_id)
    if card is None:
        return None
    task = tasks.find(database, card.task_id)
    summary = card.communication or (
        task.result
        if card.origin_kind == "routine"
        and task is not None
        and task.status == "completed"
        and task.result
        else ""
    )
    return AttachedCard(
        execution_id=card.task_id,
        title=card.title,
        about=about(database, card),
        summary=summary,
        your_move=card.your_move,
    )


def with_card(base: str | None, text: str, card_context: ChatCardContext | None) -> str | None:
    """Append `card_context` to the model text when a result card is attached."""
    if card_context is None:
        return base
    return f"{base or text}\n\n{card_context.model_block}"


def link_chat(
    database: sqlite3.Connection,
    session_id: str,
    message_id: int,
    card_context: ChatCardContext | None,
    session_area: WorkArea | None = None,
) -> None:
    """Attach `card_context` to `message_id` and link the execution card to `session_id`."""
    if card_context is None:
        return
    display_metadata.attach_card(database, message_id, card_context.execution_id)
    with transaction(database):
        database.execute(
            "UPDATE execution_cards SET discussion_session_id = ? WHERE task_id = ?",
            (session_id, card_context.execution_id),
        )
        if session_area is None and card_context.area is not None:
            chat_areas.place(database, session_id, card_context.area)


def with_attached_cards(
    database: sqlite3.Connection,
    shown: list[HistoryMessage],
    messages: list[sessions.DisplayMessage],
) -> list[HistoryMessage]:
    """Hydrate `AttachedCard` on any user message in `shown` that carries an `execution_id`."""
    attached = {
        message.id: card
        for message in messages
        if message.role == "user"
        and message.display_metadata.execution_id
        and (card := _attached_card(database, message.display_metadata.execution_id))
    }
    if not attached:
        return shown
    return [
        entry.model_copy(update={"card": attached[entry.id]})
        if entry.role == "rep" and entry.id in attached
        else entry
        for entry in shown
    ]


_STATUS = {"completed": "finished", "stopped": "stopped", "failed": "failed"}


def _the_run(connection: Connection, card: ExecutionCard) -> str:
    routine = routines.find(connection.database, card.routine_id) if card.routine_id else None
    at = on_rep_clock(datetime.fromtimestamp(card.scheduled_at, UTC), config.rep_timezone())
    return f"{routine.name if routine else card.title}, run at {at}"


def _asking_about(card: ExecutionCard, run: str) -> str:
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


def _stuck_view(
    database: sqlite3.Connection,
    card: execution_cards.Card,
    stuck: stuck_cards.Stuck | None,
    reads: Reads,
) -> ExecutionStuck | None:
    if stuck is None:
        return None
    need = _stuck_need(database, card, stuck, reads)
    by_atlas = bool(stuck.said)
    if stuck.fix == "connect":
        return StuckConnect(
            reason=stuck.reason,
            connector=stuck.connector,
            need=need,
            by_atlas=by_atlas,
        )
    if stuck.fix == "take_over":
        return StuckTakeOver(reason=stuck.reason, need=need, by_atlas=by_atlas)
    return StuckTryAgain(reason=stuck.reason, need=need, by_atlas=by_atlas)


def _disposition(
    database: sqlite3.Connection, task_id: str, attention: execution_attention.Attention
) -> ExecutionDisposition:
    if attention.dismissed:
        dismissal = card_dismissals.find(database, task_id)
        return DismissedExecution(
            withdrawn_reason=dismissal.withdrawn_reason if dismissal else None
        )
    if attention.until_at is not None:
        return SetAsideExecution(until=attention.until_at)
    return ActiveExecution()


def _financial_fields(
    card: execution_cards.Card,
    financial_value: dict[str, Any] | None,
    reviews: list[ApprovalCard],
) -> dict[str, Any]:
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
