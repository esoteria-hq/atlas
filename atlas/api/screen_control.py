"""Task-bound Screen ownership and explicit human-step continuation receipts. A hand back that
names its ask keeps how it ended (`screen.endings`), so the ask's card settles after a reload.
Whatever it names, it ends the chat's pending hand-over: each website card it holds that the user
sends themselves keeps the ending, and Atlas checks every page once, woken for it or told so by
the waiting task the hand back carries on. The hand-over is kept in the profile
(`store.screen_hand_overs`), so all of this holds after an engine restart too. A window that opens
a chat again reads its Screen (`screen.state`): who holds the cloud computer, the hand-over its
Hand back names, and whether a website card waits on it, so Take over or Hand back shows again."""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

from atlas.api import chat_wakes
from atlas.api.computer_updates import browser_place, computer_update
from atlas.api.contracts.computer import (
    ComputerPresenceParams,
    ComputerPresenceResult,
    ScreenControlResult,
    ScreenEnding,
    ScreenEndingsParams,
    ScreenEndingsResult,
    ScreenHandBackParams,
    ScreenOpenParams,
    ScreenOpenResult,
    ScreenStateParams,
    ScreenStateResult,
    ScreenTakeOverParams,
)
from atlas.api.contracts.registry_screen import (
    COMPUTER_PRESENCE,
    SCREEN_ENDINGS,
    SCREEN_HAND_BACK,
    SCREEN_OPEN,
    SCREEN_STATE,
    SCREEN_TAKE_OVER,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import answered_by
from atlas.api.rpc_errors import RpcError
from atlas.harness import card_wakes
from atlas.integrations.cloud_computer import CloudComputer, CloudComputerError
from atlas.integrations.cloud_computer_answers import FilledFields
from atlas.integrations.cloud_computer_config import where_atlas_browses
from atlas.store import (
    approvals,
    screen_endings,
    screen_hand_overs,
    stuck_fixes,
    task_directions,
    tasks,
)
from atlas.store.db import transaction

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


def selected_task(
    connection: RpcConnection, session_id: str | None, task_id: str | None
) -> tasks.Task | None:
    """Reject foreign/deleted selections before changing control; legacy clients select current."""
    if task_id is not None:
        task = tasks.find(connection.database, task_id)
        if task is None or session_id is None or task.session_id != session_id:
            raise RpcError(
                RpcErrorCode.SESSION_NOT_FOUND,
                "This Screen task no longer belongs to the selected session.",
            )
        return task
    if session_id is None:
        return None
    task = tasks.current(connection.database, session_id)
    if task is None and connection.sessions.get(session_id) is None:
        raise RpcError(RpcErrorCode.SESSION_NOT_FOUND, "This session no longer exists.")
    return task


# Atlas's Chrome runs hidden on the user's own computer: Take over shows its browser in a window
# of its own there, so it has no Screen to stream.
_NO_STREAM = (
    "Atlas's Chrome runs hidden on this computer and has no Screen to show here: Take over opens "
    "its browser in its own window."
)


def _computer(connection: RpcConnection) -> CloudComputer:
    computer = connection.accounts.cloud_computer
    if computer is None:
        raise RpcError(RpcErrorCode.UNAVAILABLE, "This profile has no cloud computer.")
    return computer


def _screen_of(connection: RpcConnection, task: tasks.Task | None) -> str | None:
    """The task whose Screen `task` uses: a computerUse Subagent's is its parent's."""
    return tasks.browser_owner(connection.database, task).id if task else None


def _heard_in(
    connection: RpcConnection, session_id: str | None, task: tasks.Task | None
) -> str | None:
    """The session that hears what the Screen is doing: the chat of the task whose Screen it is,
    so a computerUse Subagent's Take over reaches the orb of the chat the user watches."""
    return tasks.browser_owner(connection.database, task).session_id if task else session_id


async def open_screen(connection: RpcConnection, params: ScreenOpenParams) -> ScreenOpenResult:
    task = selected_task(connection, params.session_id, params.task_id)
    if where_atlas_browses() == "atlas_chrome":
        raise RpcError(RpcErrorCode.UNAVAILABLE, _NO_STREAM)
    try:
        return ScreenOpenResult(
            ticket=await _computer(connection).screen_ticket(
                wake=params.wake, task_id=_screen_of(connection, task), session_id=params.session_id
            )
        )
    except CloudComputerError as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error


_DECLINED = (
    "Treat it as declined: do not assume the step happened, and do not immediately request "
    "the screen again for the same step. Continue the task without it if you can — skip the "
    "step or find another way. If the task cannot proceed without it, send the user a brief "
    "message saying what is blocked, then stop and wait for their reply."
)
# Grok Bot's RequestTakeOver resume (grok-re `system-prompt/tools-all/TOOLS.md:243`), said on
# every way back: a helper told of a Skip reported a password box "empty" from its look before
# the user typed (live run 2026-11-17-07-41-04-32650).
_LOOK_AGAIN = (
    "Start by looking at the page again (read it, or take a screenshot) to see what they "
    "changed, and say nothing about the page or act on it before that look: what you saw before "
    "is out of date. When the user signs in on the screen, you never see their password or code."
)
# What Atlas reads as the user gives the screen back, Grok Bot's three hand-back prompts (PR #166,
# `cards/CARD-PRESSES.md` 2.12).
HANDED_BACK = {
    "done": (
        f"The user handed the screen back to you. Please continue your task. {_LOOK_AGAIN} This "
        "does not confirm sign-in or task success."
    ),
    "skipped": (
        "The user dismissed your request for the screen without doing the step you asked for. "
        f"{_LOOK_AGAIN} {_DECLINED}"
    ),
    "closed": (
        "The user closed the screen without handing control back, so they may or may not have "
        f"finished the step you asked for. {_LOOK_AGAIN} If the step is clearly done, continue "
        "the task. If you can't tell, ask the user whether they finished."
    ),
}
# A Skip once the user had taken the screen: Grok Bot words every Skip as a dismissed request,
# which told after a Take over read as one never taken (live run 2026-11-16-20-25-09-31054).
SKIPPED_AFTER_TAKING_IT = (
    "The user took the screen, then pressed Skip: they declined the step you asked for, and may "
    f"have changed the page while they held it. {_LOOK_AGAIN} {_DECLINED}"
)


async def take_over(connection: RpcConnection, params: ScreenTakeOverParams) -> ScreenControlResult:
    task = selected_task(connection, params.session_id, params.task_id)
    computer = _computer(connection)
    heard_in = _heard_in(connection, params.session_id, task)
    try:
        await computer.take_over(heard_in, _screen_of(connection, task))
    except CloudComputerError as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error
    if heard_in is not None:
        screen_hand_overs.taken(connection.database, heard_in, task.id if task else None)
    return ScreenControlResult(holder="rep", task_id=task.id if task else None)


async def hand_back(connection: RpcConnection, params: ScreenHandBackParams) -> ScreenControlResult:
    task = selected_task(connection, params.session_id, params.task_id)
    computer = _computer(connection)
    heard_in = _heard_in(connection, params.session_id, task)
    screen = _screen_of(connection, task)
    # A step the user never took the Screen for ends here alone, as Grok Bot's
    # EndGrokBotBoxHandoff does: the cloud computer's Hand back would only check a page Atlas
    # never gave up (cloud_computer/tests/test_hand_back_while_atlas_holds.py).
    took_it = _user_holds(connection, computer, heard_in, screen)
    if took_it:
        try:
            await computer.hand_back(heard_in, screen, declined=params.ending == "skipped")
        except FilledFields as error:
            raise RpcError(RpcErrorCode.UNAVAILABLE, error.for_the_user) from error
        except CloudComputerError as error:
            raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error
    database = connection.database
    now = connection.accounts.clock().timestamp()
    held: tuple[str, ...] = ()
    with transaction(database):
        # The chat's hand-over ends here, given to this Hand back alone, whatever ask it names
        # (the desktop names the newest thing that asked for the Screen): of two at once, the
        # second finds none. Every card it held ends with it, kept under its chat, the cards'.
        if heard_in is not None and (ended := screen_hand_overs.handed_back(database, heard_in)):
            held = ended.asks
            for ask in held:
                screen_endings.keep(database, heard_in, ask, params.ending, now=now)
        if (
            params.ask is not None
            and task is not None
            and params.ask not in held
            and not _sent_yourself(database, params.ask)
        ):
            # Kept under the chat that shows the ask's card: a helper job's root is that chat's
            # task. A card sent yourself that this Hand back didn't end keeps the ending of the
            # one that did.
            screen_endings.keep(
                database,
                tasks.root(database, task).session_id,
                params.ask,
                params.ending,
                now=now,
            )
        # Each card the user sent themselves now says how the Hand back ended it.
        connection.accounts.desk.restate(held)
    to_check = chat_wakes.sent_yourself(database, held)
    result = ScreenControlResult(holder="atlas", task_id=task.id if task else None)
    if not params.continue_session or params.session_id is None:
        return result
    result.continuation = "not_waiting"
    with transaction(database):
        current = tasks.find(connection.database, task.id) if task else None
        if (
            current
            and current.status == "waiting"
            and current.wait_reason == "sign-in"
            and not current.stop_requested
        ):
            admitted = tasks.continue_task(connection.database, current.id, now=now)
            result.continuation = "queued" if admitted else "refused"
        elif current and current.status == "waiting" and current.wait_reason == "blocked":
            admitted = stuck_fixes.handed_back(
                connection.database, params.session_id, now, task_id=current.id
            )
            result.continuation = "queued" if admitted else "refused"
        if result.continuation == "queued" and current is not None:
            # The task it carries on checks the pages the user sent themselves too, so no second
            # turn starts beside it.
            checks = f" {card_wakes.sent_yourself_too(to_check)}" if to_check else ""
            told = (
                SKIPPED_AFTER_TAKING_IT
                if took_it and params.ending == "skipped"
                else HANDED_BACK[params.ending]
            )
            task_directions.add_authority(
                connection.database,
                tasks.root(connection.database, current).id,
                f"Hand back returned control for task {current.id}. {told}" + checks,
                now=now,
            )
    # Only the hand-over this Hand back ended wakes Atlas, once, to check the pages the user sent
    # themselves: one already ended, or a card no hand-over holds, wakes nothing (Grok Bot's
    # EndGrokBotBoxHandoff, PR #166 `cards/CARD-PRESSES.md` 2.12).
    if result.continuation == "not_waiting" and to_check:
        chat_wakes.after_sending_it_yourself(
            connection.agent, database, to_check, params.ending, now=now
        )
        result.continuation = "queued"
    return result


def _user_holds(
    connection: RpcConnection, computer: CloudComputer, heard_in: str | None, screen: str | None
) -> bool:
    """Whether the user holds the Screen: their Take over kept in the chat's hand-over, or the
    cloud computer's last word on the task (a demonstration or paused recording gives it them)."""
    handed = screen_hand_overs.of_session(connection.database, heard_in) if heard_in else None
    return (handed is not None and handed.holding) or computer.updates.holder(screen) == "user"


def _sent_yourself(database: sqlite3.Connection, ask: str) -> bool:
    """Whether `ask` is a website card the user chose to send themselves."""
    card = approvals.find_card(database, ask)
    return card is not None and card.problem == screen_hand_overs.DOING_IT_YOURSELF


async def endings(connection: RpcConnection, params: ScreenEndingsParams) -> ScreenEndingsResult:
    """How the chat's asks ended, and the stage the engine holds for it (no broker call)."""
    computer = connection.accounts.cloud_computer
    told = computer.updates.told(params.session_id) if computer else None
    return ScreenEndingsResult(
        endings=[
            ScreenEnding(ask=each.ask, ending=each.ending)
            for each in screen_endings.of_session(connection.database, params.session_id)
        ],
        computer=computer_update(told) if told else None,
    )


async def presence(
    connection: RpcConnection, params: ComputerPresenceParams
) -> ComputerPresenceResult:
    """The user is typing in a chat that used its cloud computer: wake it early
    (`MachineWake.present`, which never passes the month's hours and tells the chat's windows
    the start it sets off) and answer what that did, as Grok Bot's server answers its app's
    presence reports (~/code/atlas-studies/grokbot/changelog/trace-D.md:124-129)."""
    computer = connection.accounts.cloud_computer
    if computer is None:
        return ComputerPresenceResult(action="refused", reason="unavailable")
    if not computer.updates.used(params.session_id):
        return ComputerPresenceResult(action="none", reason="unused")
    answer = await computer.wake_recovery.present(
        f"presence {params.intent}", session_id=params.session_id
    )
    return ComputerPresenceResult(action=answer.action, reason=answer.reason)


async def state(connection: RpcConnection, params: ScreenStateParams) -> ScreenStateResult:
    session_id = params.session_id
    computer = connection.accounts.cloud_computer
    told = computer.updates.told(session_id) if computer else None
    handed = (
        screen_hand_overs.of_session(connection.database, session_id)
        or screen_hand_overs.HandOver()
    )
    return ScreenStateResult(
        browser=browser_place(),
        computer=computer_update(told) if told else None,
        holder="rep" if handed.holding else "atlas",
        task_id=handed.task_id if handed.holding else None,
        card_waiting=bool(
            approvals.waiting_in(connection.database, ["browser.send"], session_id=session_id)
        ),
        ask=handed.ask,
    )


SCREEN_ANSWERS = (
    answered_by(SCREEN_OPEN, open_screen),
    answered_by(SCREEN_TAKE_OVER, take_over),
    answered_by(SCREEN_HAND_BACK, hand_back),
    answered_by(SCREEN_ENDINGS, endings),
    answered_by(COMPUTER_PRESENCE, presence),
    answered_by(SCREEN_STATE, state),
)
