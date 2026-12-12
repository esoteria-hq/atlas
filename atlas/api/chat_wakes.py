"""A click on a chat card carries the chat on: Atlas starts a hidden turn of its own in that chat.

See docs/adr/2026-10-30-chat-cards-follow-one-card-workflow.md."""

import sqlite3
from collections.abc import Sequence

from atlas.api import held_actions, question_notes
from atlas.api.auto_review_cards import retried_in_its_run
from atlas.approvals import rule_changes
from atlas.card_kinds import facts
from atlas.coding_agent_kinds import MAC
from atlas.harness import card_wakes
from atlas.harness.agent import Agent
from atlas.store import approvals, coding_jobs, sessions, tasks
from atlas.store.approvals import Card
from atlas.store.connections import PROVIDER_NAMES, list_connections
from atlas.store.db import transaction
from atlas.store.lifecycles import APPROVALS, TASKS
from atlas.store.screen_endings import Ending
from atlas.store.screen_hand_overs import DOING_IT_YOURSELF


def wake(agent: Agent, database: sqlite3.Connection, cards: Sequence[Card], *, now: float) -> None:
    """Wake Atlas in the cards' chat once a chat draft's Send has settled, the user decided a chat
    approval card or pressed an "Add rule?" card, or every card of a group's press (`cards`, in
    the press's order) has its final outcome: told the last card that wakes, Atlas hears the
    rest as news. Only an outcome Atlas hasn't heard wakes it, each once: two looks for one send
    can both end here (formal/chat_cards, ToldOnce). An approval card whose Allow has its own run
    make the call again carries that run on instead (`auto_review_cards.retried_in_its_run`)."""
    if not cards:
        return
    by_session: dict[str, list[Card]] = {}
    for each in cards:
        by_session.setdefault(each.session_id, []).append(each)
    for session_id, group in by_session.items():
        _wake_session(agent, database, session_id, group, now=now)


def _wake_session(
    agent: Agent,
    database: sqlite3.Connection,
    session_id: str,
    cards: Sequence[Card],
    *,
    now: float,
) -> None:
    unheard = {each.id: each for each in approvals.unheard(database, session_id)}
    card = next(
        (
            unheard[each.id]
            for each in reversed(cards)
            if each.id in unheard and _wakes(unheard[each.id])
        ),
        None,
    )
    if card is None:
        return
    family = facts(card.kind).family
    if sessions.sources(database, [card.session_id]).get(card.session_id) != "chat":
        return
    current = tasks.current(database, card.session_id)
    if current is not None and current.status in TASKS.group("going"):
        return
    provider = next(
        (
            PROVIDER_NAMES.get(each.provider, each.provider)
            for each in list_connections(database)
            if each.id == card.connection_id
        ),
        card.account,
    )
    if family == "held_action":
        allowed = held_actions.pressed_yes(database, card)
        told = card_wakes.after_decision(card, allowed=allowed, provider=provider)
    elif family == "payment":
        told = card_wakes.after_payment(card, provider=provider)
    elif family == "rule":
        told = card_wakes.after_rule_change(card, pressed=_rule_key(card))
    else:
        told = card_wakes.after_send(card, provider=provider)
    _admit(agent, database, [card], told, now=now)


def _wakes(card: Card) -> bool:
    family = facts(card.kind).family
    if family == "draft":
        return card.status in APPROVALS.group("sent_or_failed") or (
            card.status == "dismissed" and card.decided_by is not None
        )
    if family == "held_action":
        return (
            card.status in APPROVALS.group("sent_or_failed")
            or (card.status == "dismissed" and card.decided_by is not None)
        ) and not retried_in_its_run(card)
    return family in ("payment", "rule") and card.status in APPROVALS.group("known_ending")


def _rule_key(card: Card) -> str:
    if card.status == "dismissed":
        return rule_changes.NOT_NOW
    return rule_changes.YES[card.payload["action"]]


def sent_yourself(database: sqlite3.Connection, card_ids: Sequence[str]) -> list[Card]:
    """Of `card_ids` (a hand-over's asks, oldest first), the website cards in a chat whose pages
    the user chose to send themselves: what the Hand back ending it has Atlas check."""
    found = (approvals.find_card(database, card_id) for card_id in card_ids)
    return [
        card
        for card in found
        if card is not None
        and card.problem == DOING_IT_YOURSELF
        and sessions.sources(database, [card.session_id]).get(card.session_id) == "chat"
    ]


def after_sending_it_yourself(
    agent: Agent,
    database: sqlite3.Connection,
    cards: Sequence[Card],
    ending: Ending,
    *,
    now: float,
) -> None:
    """The user handed the screen back, ending the hand-over for website `cards` they chose to send
    themselves: wake Atlas in their chat once to check every page, never to send one. Called once,
    for the hand-over that Hand back ended."""
    _admit(
        agent, database, cards, card_wakes.after_sending_it_yourself(cards, ending=ending), now=now
    )


def _admit(
    agent: Agent, database: sqlite3.Connection, cards: Sequence[Card], told: str, *, now: float
) -> None:
    with transaction(database):
        for card in cards:
            approvals.heard(database, card.id, now=now)
        task = own_turn(agent, database, cards[0].session_id, told, now=now)
        approvals.told_in(database, list(cards), task.message_id)


def own_turn(
    agent: Agent, database: sqlite3.Connection, session_id: str, told: str, *, now: float
) -> tasks.Task:
    """A turn of Atlas's own in the chat, `told` its words for the model alone (a hidden
    wake), ready for task pickup. In the caller's transaction."""
    task = agent.admit(session_id, told, trigger="chat", toolset="chat", hidden=True)
    tasks.requeue(database, task, now=now)
    ready = tasks.find(database, task.id)
    assert ready is not None
    return ready


def turn_to_tell(
    agent: Agent, database: sqlite3.Connection, session_id: str, told: str, *, now: float
) -> tasks.Task:
    """The task that hears news meant for a chat turn that has ended: the chat's turn going on,
    which hears it itself, else a turn of Atlas's own there (`own_turn`), so a finished
    coding job's news reaches the chat whichever turn launched it. In the
    caller's transaction."""
    going = tasks.latest_top_level(database, session_id)
    if going is not None and not tasks.terminal(going):
        return going
    return own_turn(agent, database, session_id, told, now=now)


def coding_job_ends(agent: Agent, database: sqlite3.Connection, *, now: float) -> None:
    """Hand each coding job's end whose launching chat turn answered before it ended (one the user
    allowed on its card, which ran under a turn already over) to that chat (`turn_to_tell`),
    wherever the job ran, then wake each task waiting on a job's end (`coding_jobs.wake`). A job
    no chat launched keeps its end."""
    for job in coding_jobs.ends_unheard(database):
        launched = tasks.find(database, job.task_id)
        if launched is None:
            continue
        if sessions.sources(database, [launched.session_id]).get(launched.session_id) != "chat":
            continue
        where = "the user's Mac" if job.place == MAC else "the cloud computer"
        told = (
            f"[Atlas note, not from the user] The coding job “{job.title}” (job_id {job.job_id})"
            f" on {where} ended; how is in the Task note."
        )
        with transaction(database):
            going = turn_to_tell(agent, database, launched.session_id, told, now=now)
            coding_jobs.handed_over(database, job.job_id, task_id=going.id)
    for session_id in coding_jobs.watched_untold(database):
        if sessions.sources(database, [session_id]).get(session_id) != "chat":
            continue
        told = (
            "[Atlas note, not from the user] A coding job this chat watches finished a run; how is"
            " in the Task note."
        )
        with transaction(database):
            turn_to_tell(agent, database, session_id, told, now=now)
    coding_jobs.wake(database, now=now)


def after_did_it_go(
    agent: Agent,
    database: sqlite3.Connection,
    task_id: str,
    call_id: str,
    *,
    went: bool,
    saw: str,
    now: float,
) -> None:
    """The user answered "Did this go through?" on a chat's step: their answer reaches Atlas as
    their next message, naming the question, and Atlas replies. The
    turn that asked is over, completed, once nothing else of it is uncertain."""
    task = tasks.find(database, task_id)
    if task is None or sessions.sources(database, [task.session_id]).get(task.session_id) != "chat":
        return
    answer = "Yes, it went through" if went else "No, it didn't"
    said = f"{answer}. {saw}" if saw.strip() else answer
    note = question_notes.answering(call_id, "Did this go through?")
    started = agent.admit(
        task.session_id, said, trigger="chat", toolset="chat", model_text=f"{note}\n{said}"
    )
    with transaction(database):
        tasks.requeue(database, started, now=now)
        database.execute(
            "UPDATE tasks SET status='completed',updated_at=? WHERE id=? AND status='waiting'"
            " AND wait_reason='resolved'",
            (now, task.id),
        )
