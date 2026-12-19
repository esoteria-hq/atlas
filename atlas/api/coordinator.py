"""Wake the Coordinator, a step of each pass: one run for the reports waiting.

See docs/adr/2026-10-31-background-work-reports-to-a-coordinator.md and
docs/adr/2026-11-05-jevs-wake-starts-a-wake-up-directly.md."""

import sqlite3
import uuid
from datetime import UTC, datetime

from atlas import config
from atlas.api.contracts.teammates import TeammateChangedPayload
from atlas.api.live_sessions import LiveSessions
from atlas.harness.agent import Agent
from atlas.proactive import scheduler
from atlas.store import (
    approvals,
    attention_budget,
    card_dismissals,
    connect_cards,
    connections,
    coordinator_reports,
    emergency_stop,
    execution_cards,
    notifications,
    question_steps,
    routine_stuck,
    routines,
    run_outcomes,
    task_states,
    tasks,
)
from atlas.store.card_outcomes import THE_USERS_NO, card_outcome
from atlas.store.db import transaction
from atlas.store.question_steps import questions_asked
from atlas.tools.coordinator import confirm_stuck, write_answer

_FIXES = {
    "connect": "reconnect {connector}",
    "take_over": "take over the screen and sign in",
    "try_again": "try again",
    "answer": "answer its question, {question!r}",
}
_RESULT_CHARS = 2000
_PAUSED = "The Coordinator paused, and nobody sees its runs to carry one on."


class Coordinator:
    def __init__(
        self,
        agent: Agent,
        database: sqlite3.Connection,
        sessions: LiveSessions | None = None,
    ):
        self._agent, self._database, self._sessions = agent, database, sessions

    def _has_work(self) -> bool:
        database = self._database
        return bool(
            coordinator_reports.paused(database)
            or coordinator_reports.ended(database)
            or routine_stuck.waiting_on_a_connection(database)
            or routine_stuck.to_run(database)
            or coordinator_reports.waiting_reports(database)
        )

    def tick(self, now: float) -> None:
        database = self._database
        if emergency_stop.is_active(database) or not self._has_work():
            return
        cleared_teammates: set[str] = set()
        with transaction(database):
            for coordinator_id in coordinator_reports.paused(database):
                tasks.fail(database, coordinator_id, _PAUSED, now=now)
            for coordinator_id, status in coordinator_reports.ended(database):
                if status == "completed":
                    for task_id in coordinator_reports.undecided(database, coordinator_id):
                        if coordinator_reports.answer_of(database, task_id) is not None:
                            write_answer(database, task_id, None, now)
                            continue
                        if coordinator_reports.blocker(database, task_id) is not None:
                            confirm_stuck(database, task_id, now)
                            continue
                        coordinator_reports.decide(database, task_id, "show", "", now)
                        notifications.shown(database, task_id, now)
                        run_outcomes.redecided(database, task_id, now=now)
                else:
                    coordinator_reports.give_back(database, coordinator_id)
            cleared_teammates = self._run_fixed(now)
            self._admit_waiting_reports(now)
        if cleared_teammates and self._sessions is not None:
            self._sessions.invalidate_pages("routines")
            for teammate_id in sorted(cleared_teammates):
                self._sessions.tell_every_client(TeammateChangedPayload(teammate_id=teammate_id))

    def _admit_waiting_reports(self, now: float) -> None:
        database = self._database
        if coordinator_reports.working(database):
            return
        reports = coordinator_reports.waiting_reports(database)
        if (
            not reports
            or coordinator_reports.failed_lately(database, now)
            or tasks.queued_count(database) >= config.execution_policy().queued_tasks
        ):
            return
        task = self._agent.admit(
            uuid.uuid4().hex,
            "Background work to decide",
            trigger="job",
            toolset="coordinator",
            model_text=opening(database, reports, now=now),
            surface="coordinator",
        )
        coordinator_reports.claim(database, task.id, reports)
        task_states.release_to_ready(database, task.id)

    def _run_fixed(self, now: float) -> set[str]:
        database = self._database
        cleared_teammates: set[str] = set()
        for routine_id, connector, since in routine_stuck.waiting_on_a_connection(database):
            if connect_cards.connected_since(
                database, connector, since
            ) or connections.all_connected(database, connector):
                routine_stuck.fixed(database, routine_id, now)
                routine = routines.find(database, routine_id)
                if routine is not None and routine.teammate_id is not None:
                    cleared_teammates.add(routine.teammate_id)
        for routine_id in routine_stuck.to_run(database):
            routine = routines.find(database, routine_id)
            admitted = (
                scheduler.enqueue(
                    self._agent, database, routine, now, occurrence=f"fixed:{routine_id}:{now}"
                )
                if routine is not None
                else None
            )
            if admitted is None or admitted.status != "saturated":
                routine_stuck.ran(database, routine_id)
        return cleared_teammates


def opening(
    database: sqlite3.Connection, reports: list[coordinator_reports.Report], *, now: float
) -> str:
    parts = [
        f"{len(reports)} report{'s' if len(reports) != 1 else ''} from the user's background work "
        "wait for your decision."
    ]
    budget_note = attention_budget.format_for_prompt(
        database,
        now=now,
        zone=config.rep_timezone(),
        policy=attention_budget.policy_from_config(),
    )
    if budget_note:
        parts.append(budget_note)
    for each in reports:
        card = execution_cards.find(database, each.task_id)
        routine = routines.find(database, card.routine_id) if card and card.routine_id else None
        task = tasks.find(database, each.task_id)
        lines = [f"## Report {each.number}: {each.status}"]
        if blocker := coordinator_reports.blocker(database, each.task_id):
            app = connections.lost_apps(database, blocker.connector) if blocker.connector else ""
            fix = _FIXES[blocker.fix].format(
                connector=app or "the app", question=blocker.question or ""
            )
            lines.append(f"Stuck because: {blocker.reason} The fix the user can make: {fix}.")
        if asked := coordinator_reports.answer_of(database, each.task_id):
            lines.append(f"The routine asked the user: {asked[0]}\nThey answered: {asked[1]}")
        if card is not None and card.origin_kind == "check":
            lines.append(f"Atlas's own check of an Open item, {routine.name if routine else ''!r}")
        elif routine is not None:
            lines.append(f"From the routine {routine.name!r}: {routine.instruction}")
        if card is not None:
            lines.append(f"Card heading: {card.title}")
            if card.communication:
                lines.append(f"What happened: {card.communication}")
            if card.your_move:
                lines.append(f"Next move: {card.your_move}")
        if task is not None and task.result and not (card and card.communication):
            lines.append(f"What the run said: {task.result[:_RESULT_CHARS]}")
        if task is not None and task.status == "waiting" and task.wait_reason == "answer":
            lines.extend(f"Waiting for the user's answer: {q}" for q in _asked(database, task.id))
        for card_id in execution_cards.reviews(database, each.task_id):
            draft = approvals.find_card(database, card_id)
            if draft is not None and draft.status == "pending":
                lines.append(f"Waiting for the user's yes: {draft.summary}")
        if card is not None and (before := _earlier_cards(database, card)):
            lines.append(_EARLIER_HEADING[bool(card.open_item_id)])
            lines.extend(before)
        parts.append("\n".join(lines))
    return "\n\n".join(parts)


_EARLIER_HEADING = {
    False: "What became of this routine's last cards, newest first:",
    True: "What became of this Open item's last cards, newest first:",
}


def _earlier_cards(database: sqlite3.Connection, card: execution_cards.Card) -> list[str]:
    zone = config.rep_timezone()
    lines: list[str] = []
    for each in execution_cards.earlier(database, card):
        if outcome := _what_became(database, each):
            when = datetime.fromtimestamp(each.shown_at or each.scheduled_at, zone or UTC)
            lines.append(f"- {each.title} ({when:%a} {when.day} {when:%b}): {outcome}")
    return lines


def _what_became(database: sqlite3.Connection, card: execution_cards.Card) -> str | None:
    decided = database.execute(
        "SELECT decision, reason FROM coordinator_reports WHERE task_id=?", (card.task_id,)
    ).fetchone()
    if decided and decided[0] == "drop":
        return "you dropped it" + (f" ({decided[1]})" if decided[1] else "")
    dismissal = card_dismissals.find(database, card.task_id)
    if dismissal is not None:
        return (
            "the user dismissed it"
            if dismissal.withdrawn_reason is None
            else f"Atlas withdrew it ({dismissal.withdrawn_reason})"
        )
    attention = database.execute(
        "SELECT until_at, declined FROM execution_attention WHERE task_id=?", (card.task_id,)
    ).fetchone()
    if attention and attention[1]:
        return "the user dismissed it"
    became = {
        card_outcome(draft).state
        for card_id in execution_cards.reviews(database, card.task_id)
        if (draft := approvals.find_card(database, card_id)) is not None
    }
    if "went" in became:
        return "the user sent its draft"
    if "saved" in became:
        return "the user saved its draft to their Drafts"
    if became & THE_USERS_NO:
        return "the user dismissed its draft"
    if attention and attention[0] is not None:
        return "the user set it aside with Not now"
    if card.shown_at is not None:
        return "shown; the user hasn't acted on it"
    return None


def _asked(database: sqlite3.Connection, task_id: str) -> list[str]:
    newest = question_steps.newest(database, task_id)
    return [each.question for each in questions_asked(newest[1]) or []] if newest else []
