"""Task-bound Screen ownership and explicit human-step continuation receipts."""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from typing import TYPE_CHECKING

from atlas.api import chat_wakes
from atlas.api.computer_updates import computer_update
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
    ScreenShowParams,
    ScreenStateParams,
    ScreenStateResult,
    ScreenTakeOverParams,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.contracts.teammates import TeammateChangedPayload
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.api.task_views import TAKE_OVER_NAMES
from atlas.harness import card_wakes
from atlas.integrations.cloud_computer import CloudComputer, CloudComputerError
from atlas.integrations.cloud_computer_answers import FilledFields, NoAnswer
from atlas.integrations.cloud_computer_config import (
    resolve_cloud_computer,
    where_atlas_browses,
)
from atlas.store import (
    approvals,
    routine_stuck,
    routines,
    screen_endings,
    screen_hand_overs,
    stuck_fixes,
    task_directions,
    tasks,
    teammates,
)
from atlas.store.db import transaction

if TYPE_CHECKING:
    from atlas.api.approval_cards import ApprovalDesk
    from atlas.api.ws import RpcConnection
    from atlas.harness.agent import Agent, Clock

logger = logging.getLogger(__name__)


def _routine_of_task(database: sqlite3.Connection, task: tasks.Task) -> routines.Routine | None:
    root = tasks.root(database, task)
    routine = routines.of_task(database, root.id)
    if routine is None:
        login = database.execute(
            "SELECT routine FROM login_cards WHERE task_id = ?", (root.id,)
        ).fetchone()
        if login is not None:
            routine = routines.find(database, str(login[0]))
    if routine is None or routine.deleted:
        return None
    return routine


def teammate_owner_session(
    database: sqlite3.Connection, session_id: str, task_id: str | None = None
) -> tuple[str, str] | None:
    """Owning Teammate's chat session and task id for a routine or login-card browser session."""
    task = tasks.find(database, task_id) if task_id else tasks.current(database, session_id)
    if task is None:
        return None
    routine = _routine_of_task(database, task)
    if routine is None or not routine.teammate_id:
        return None
    owner = teammates.get_teammate(database, routine.teammate_id)
    return (owner.session_id, task.id) if owner is not None else None


def _belongs_to_session(database: sqlite3.Connection, session_id: str, task: tasks.Task) -> bool:
    if task.session_id == session_id:
        return True
    owner = teammates.find_by_session(database, session_id)
    if owner is None:
        return False
    routine = _routine_of_task(database, task)
    if routine is None:
        return False
    if routine.teammate_id is not None:
        return routine.teammate_id == owner.id
    return routines.asked_in(database, routine.id) == session_id


def selected_task(
    connection: RpcConnection, session_id: str | None, task_id: str | None
) -> tasks.Task | None:
    """Reject foreign/deleted selections before changing control; omitted task selects current."""
    if task_id is not None:
        task = tasks.find(connection.database, task_id)
        if (
            task is None
            or session_id is None
            or not _belongs_to_session(connection.database, session_id, task)
        ):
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


_ON_THE_SCREEN = "The cloud computer is shown on the Screen, here in the app."


def _computer(connection: RpcConnection) -> CloudComputer:
    computer = resolve_cloud_computer(connection.accounts.cloud_computer)
    if computer is None:
        raise RpcError(RpcErrorCode.UNAVAILABLE, "This profile has no cloud computer.")
    return computer


def _screen_of(connection: RpcConnection, task: tasks.Task | None) -> str | None:
    return tasks.browser_owner(connection.database, task).id if task else None


def _heard_in(
    connection: RpcConnection, session_id: str | None, task: tasks.Task | None
) -> str | None:
    return tasks.browser_owner(connection.database, task).session_id if task else session_id


async def open_screen(connection: RpcConnection, params: ScreenOpenParams) -> ScreenOpenResult:
    task = selected_task(connection, params.session_id, params.task_id)
    try:
        return ScreenOpenResult(
            ticket=await _computer(connection).screen_ticket(
                wake=params.wake,
                task_id=_screen_of(connection, task),
                session_id=_heard_in(connection, params.session_id, task),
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
_LOOK_AGAIN = (
    "Start by looking at the page again (read it, or take a screenshot) to see what they "
    "changed, and say nothing about the page or act on it before that look: what you saw before "
    "is out of date. When the user signs in on the screen, you never see their password or code."
)
# What Atlas reads as the user gives the screen back, one for each way.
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
    "expired": (
        "The user never handed the screen back within 24 hours, so control returned "
        f"automatically. {_LOOK_AGAIN} Do not assume the step happened, and do not immediately "
        "request the screen again for the same step. Continue the task without it if you can. "
        "If the task cannot proceed without it, send the user a brief message saying the "
        "request expired and what is still needed, then stop and wait for their reply."
    ),
}
# A Skip once the user had taken the screen, worded so it never reads as a dismissed request.
SKIPPED_AFTER_TAKING_IT = (
    "The user took the screen, then pressed Skip: they declined the step you asked for, and may "
    f"have changed the page while they held it. {_LOOK_AGAIN} {_DECLINED}"
)


async def show(connection: RpcConnection, params: ScreenShowParams) -> ScreenControlResult:
    if where_atlas_browses() != "atlas_chrome":
        raise RpcError(RpcErrorCode.UNAVAILABLE, _ON_THE_SCREEN)
    task = selected_task(connection, params.session_id, params.task_id)
    heard_in = _heard_in(connection, params.session_id, task)
    try:
        held = await _computer(connection).show(heard_in, _screen_of(connection, task))
    except CloudComputerError as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error
    return ScreenControlResult(
        holder="rep" if held.held_by == "user" else "atlas", task_id=task.id if task else None
    )


async def take_over(connection: RpcConnection, params: ScreenTakeOverParams) -> ScreenControlResult:
    task = selected_task(connection, params.session_id, params.task_id)
    computer = _computer(connection)
    heard_in = _heard_in(connection, params.session_id, task)
    screen = _screen_of(connection, task)
    try:
        await computer.take_over(heard_in, screen)
    except NoAnswer as error:
        if not await computer.user_holds(screen):
            raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error
    except CloudComputerError as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error
    if heard_in is not None:
        screen_hand_overs.taken(
            connection.database, heard_in, task.id if task else None, now=connection.now()
        )
    return ScreenControlResult(holder="rep", task_id=task.id if task else None)


async def hand_back(connection: RpcConnection, params: ScreenHandBackParams) -> ScreenControlResult:
    task = selected_task(connection, params.session_id, params.task_id)
    computer = _computer(connection)
    heard_in = _heard_in(connection, params.session_id, task)
    screen = _screen_of(connection, task)
    took_it = _user_holds(connection, computer, heard_in, screen)
    if took_it:
        try:
            await computer.hand_back(heard_in, screen, declined=params.ending == "skipped")
        except FilledFields as error:
            raise RpcError(RpcErrorCode.UNAVAILABLE, error.for_the_user) from error
        except CloudComputerError as error:
            raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error
    return _handed_back(
        HandBackUsing(connection.database, connection.accounts.desk, connection.agent),
        params,
        task,
        heard_in,
        took_it=took_it,
        now=connection.now(),
    )


@dataclass(frozen=True)
class HandBackUsing:
    """What ending a hand-over uses: the profile, its cards, and the agent a chat carries on in."""

    database: sqlite3.Connection
    desk: ApprovalDesk
    agent: Agent


def _handed_back(
    using: HandBackUsing,
    params: ScreenHandBackParams,
    task: tasks.Task | None,
    heard_in: str | None,
    *,
    took_it: bool,
    now: float,
) -> ScreenControlResult:
    """The chat's hand-over ends as `params` says, the cloud computer given back already."""
    database = using.database
    held: tuple[str, ...] = ()
    with transaction(database):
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
            screen_endings.keep(
                database,
                tasks.root(database, task).session_id,
                params.ask,
                params.ending,
                now=now,
            )
        using.desk.restate(held)
    to_check = chat_wakes.sent_yourself(database, held)
    result = ScreenControlResult(holder="atlas", task_id=task.id if task else None)
    if not params.continue_session or params.session_id is None:
        return result
    result.continuation = "not_waiting"
    with transaction(database):
        current = _handed_back_to(database, task) if task else None
        if (
            current
            and current.status == "waiting"
            and current.wait_reason == "sign-in"
            and not current.stop_requested
        ):
            admitted = tasks.continue_task(database, current.id, now=now)
            result.continuation = "queued" if admitted else "refused"
        elif current and current.status == "waiting" and current.wait_reason == "blocked":
            admitted = stuck_fixes.handed_back(database, params.session_id, now, task_id=current.id)
            result.continuation = "queued" if admitted else "refused"
        if result.continuation == "queued" and current is not None:
            checks = f" {card_wakes.sent_yourself_too(to_check)}" if to_check else ""
            told = (
                SKIPPED_AFTER_TAKING_IT
                if took_it and params.ending == "skipped"
                else HANDED_BACK[params.ending]
            )
            task_directions.add_authority(
                database,
                tasks.root(database, current).id,
                f"Hand back returned control for task {current.id}. {told}" + checks,
                now=now,
            )
    if result.continuation == "not_waiting" and to_check:
        chat_wakes.after_sending_it_yourself(
            using.agent, database, to_check, params.ending, now=now
        )
        result.continuation = "queued"
    return result


CLOSED_WINDOW_LOOK_SECONDS = 1.0
HAND_OVER_EXPIRES_AFTER = screen_hand_overs.EXPIRES_AFTER
EXPIRE_LOOK_SECONDS = 60.0


async def expire_hand_overs(
    using: HandBackUsing, computer: CloudComputer | None, clock: Clock
) -> int:
    """Return control after 24 hours for both open hand-overs and unclaimed sign-in asks."""
    database = using.database
    now = clock().timestamp()
    active_computer = resolve_cloud_computer(computer)
    expired_count = 0
    for session_id, handed in screen_hand_overs.expired(
        database, now=now, after=HAND_OVER_EXPIRES_AFTER
    ):
        task = (
            tasks.find(database, handed.task_id)
            if handed.task_id
            else tasks.current(database, session_id)
        )
        if handed.holding and active_computer is not None:
            screen = tasks.browser_owner(database, task).id if task else None
            try:
                await active_computer.hand_back(session_id, screen, declined=True)
            except CloudComputerError as error:
                logger.warning("couldn't release expired screen for %s: %s", session_id, error)
            current_held = screen_hand_overs.of_session(database, session_id)
            if (
                current_held is None
                or current_held.opened_at <= 0
                or current_held.opened_at > now - HAND_OVER_EXPIRES_AFTER
            ):
                continue
        ask_task = _handed_back_to(database, task) if task else None
        ask = _open_ask(database, ask_task)
        _handed_back(
            using,
            ScreenHandBackParams(
                session_id=task.session_id if task else session_id,
                task_id=task.id if task else None,
                continue_session=True,
                ending="expired",
                ask=ask,
            ),
            task,
            session_id,
            took_it=handed.holding,
            now=now,
        )
        expired_count += 1
    for waiting in tasks.expired_sign_in_waits(database, now=now, after=HAND_OVER_EXPIRES_AFTER):
        fresh = tasks.find(database, waiting.id)
        if (
            fresh is None
            or fresh.status != "waiting"
            or fresh.wait_reason != "sign-in"
            or fresh.stop_requested
        ):
            continue
        heard_in = tasks.browser_owner(database, fresh).session_id
        if screen_hand_overs.of_session(database, heard_in) is not None:
            continue
        ask = _open_ask(database, fresh)
        _handed_back(
            using,
            ScreenHandBackParams(
                session_id=fresh.session_id,
                task_id=fresh.id,
                continue_session=True,
                ending="expired",
                ask=ask,
            ),
            fresh,
            heard_in,
            took_it=False,
            now=now,
        )
        expired_count += 1
    return expired_count


async def hand_back_closed_windows(
    using: HandBackUsing, computer: CloudComputer, clock: Clock
) -> None:
    """On Atlas's Chrome, each hand-over whose window the user closed (the service holding the
    browser again by itself) ends as a closed Screen does, carrying its chat on, whichever chat the
    app shows or none."""
    database = using.database
    holding = screen_hand_overs.holding(database)
    if not holding or where_atlas_browses() != "atlas_chrome":
        return
    for session_id, handed in holding:
        task = tasks.find(database, handed.task_id) if handed.task_id else None
        screen = tasks.browser_owner(database, task).id if task else None
        held = await computer.closed_by_the_user(session_id, screen)
        now_held = screen_hand_overs.of_session(database, session_id)
        if held is None or now_held is None or not now_held.holding:
            continue
        ask_task = _handed_back_to(database, task) if task else None
        ask = _open_ask(database, ask_task)
        _handed_back(
            using,
            ScreenHandBackParams(
                session_id=session_id, continue_session=True, ending="closed", ask=ask
            ),
            task,
            session_id,
            took_it=True,
            now=clock().timestamp(),
        )
        computer.updates.control_moved(session_id, screen, held)


def _open_ask(database: sqlite3.Connection, task: tasks.Task | None) -> str | None:
    """What the app names the step the task waits on the user for, if it does: a helper's task
    id (its sign-in card), else the Take over call (the card under the chat's reply)."""
    if task is None or task.status != "waiting" or task.wait_reason != "sign-in":
        return None
    if task.parent_id:
        return task.id
    call = screen_hand_overs.asked(database, task.id, TAKE_OVER_NAMES)
    return call.call_id if call else None


def _handed_back_to(database: sqlite3.Connection, task: tasks.Task) -> tasks.Task | None:
    newest = tasks.current(database, task.session_id)
    if newest and newest.id != task.id and tasks.browser_owner(database, newest).id == task.id:
        return newest
    return tasks.find(database, task.id)


def _user_holds(
    connection: RpcConnection, computer: CloudComputer, heard_in: str | None, screen: str | None
) -> bool:
    handed = screen_hand_overs.of_session(connection.database, heard_in) if heard_in else None
    return (handed is not None and handed.holding) or computer.updates.holder(screen) == "user"


def _sent_yourself(database: sqlite3.Connection, ask: str) -> bool:
    card = approvals.find_card(database, ask)
    return card is not None and card.problem == screen_hand_overs.DOING_IT_YOURSELF


async def endings(connection: RpcConnection, params: ScreenEndingsParams) -> ScreenEndingsResult:
    """How the chat's asks ended, and the stage the engine holds for it (no broker call)."""
    computer = resolve_cloud_computer(connection.accounts.cloud_computer)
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
    the start it sets off) and answer what that did."""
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
    shown = _shown_task(connection, params)
    state_session = _heard_in(connection, session_id, shown) or session_id
    computer = resolve_cloud_computer(connection.accounts.cloud_computer)
    told = computer.updates.told(state_session) if computer else None
    handed = (
        screen_hand_overs.of_session(connection.database, state_session)
        or screen_hand_overs.HandOver()
    )
    place = where_atlas_browses()
    held = (
        await computer.holder(_screen_of(connection, shown))
        if computer and place == "atlas_chrome"
        else None
    )
    card_waiting = bool(
        approvals.waiting_in(connection.database, ["browser.send"], session_id=state_session)
        or (
            state_session != session_id
            and approvals.waiting_in(connection.database, ["browser.send"], session_id=session_id)
        )
    )
    return ScreenStateResult(
        browser=place,
        computer=computer_update(told) if told else None,
        holder="rep" if handed.holding else "atlas",
        task_id=handed.task_id if handed.holding else None,
        shown=held is not None and held.shown,
        card_waiting=card_waiting,
        ask=handed.ask,
    )


def _shown_task(connection: RpcConnection, params: ScreenStateParams) -> tasks.Task | None:
    if params.task_id:
        named = tasks.find(connection.database, params.task_id)
        if named is not None:
            if not _belongs_to_session(connection.database, params.session_id, named):
                raise RpcError(
                    RpcErrorCode.SESSION_NOT_FOUND,
                    "This Screen task no longer belongs to the selected session.",
                )
            return named
    return tasks.current(connection.database, params.session_id)


def _mirror_routine_ending(
    connection: RpcConnection, params: ScreenHandBackParams, task: tasks.Task | None
) -> None:
    if params.ask is None or params.session_id is None or task is None:
        return
    root_session = tasks.root(connection.database, task).session_id
    if params.session_id != root_session and not _sent_yourself(connection.database, params.ask):
        screen_endings.keep(
            connection.database,
            params.session_id,
            params.ask,
            params.ending,
            now=connection.now(),
        )


def _clear_stuck_take_over(
    connection: RpcConnection, params: ScreenHandBackParams, task: tasks.Task | None
) -> None:
    if task is None or params.ending != "done":
        return
    database = connection.database
    routine = _routine_of_task(database, task)
    if routine is None:
        return
    stuck = routine_stuck.find(database, routine.id)
    if stuck is None or stuck.fix != "take_over":
        return
    with transaction(database):
        routine_stuck.fixed(database, routine.id, connection.now())
    connection.sessions.invalidate_pages("routines")
    if routine.teammate_id is not None:
        connection.sessions.tell_every_client(
            TeammateChangedPayload(teammate_id=routine.teammate_id)
        )


async def _hand_back_rpc(
    connection: RpcConnection, params: ScreenHandBackParams
) -> ScreenControlResult:
    """RPC entry point for `screen.hand_back`: forwards `active_tab_id` to the cloud computer
    and routes owned cross-session routine hand-backs while delegating state transitions to the
    formally verified `hand_back`."""
    task = selected_task(connection, params.session_id, params.task_id)
    routed = (
        params.model_copy(update={"session_id": task.session_id})
        if task is not None
        and params.session_id is not None
        and task.session_id != params.session_id
        else params
    )
    if routed.active_tab_id:
        computer = _computer(connection)
        heard_in = _heard_in(connection, routed.session_id, task)
        screen = _screen_of(connection, task)
        if _user_holds(connection, computer, heard_in, screen):
            try:
                await computer.hand_back(
                    heard_in,
                    screen,
                    declined=routed.ending == "skipped",
                    active_tab_id=routed.active_tab_id,
                )
            except FilledFields as error:
                raise RpcError(RpcErrorCode.UNAVAILABLE, error.for_the_user) from error
            except CloudComputerError as error:
                raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error
            result = _handed_back(
                HandBackUsing(connection.database, connection.accounts.desk, connection.agent),
                routed,
                task,
                heard_in,
                took_it=True,
                now=connection.now(),
            )
            _mirror_routine_ending(connection, params, task)
            _clear_stuck_take_over(connection, params, task)
            return result.model_copy(update={"active_tab_id": routed.active_tab_id})
    result = await hand_back(connection, routed)
    _mirror_routine_ending(connection, params, task)
    _clear_stuck_take_over(connection, params, task)
    if routed.active_tab_id:
        return result.model_copy(update={"active_tab_id": routed.active_tab_id})
    return result


SCREEN_ANSWERS = (
    rpc(
        "screen.open",
        open_screen,
        (
            "A ticket for the Screen: the user's cloud computer live, opened once with it at"
            " /screen?ticket=<ticket> (the user's token, as /ws) within 30 seconds. Refused"
            " (unavailable) when the profile has no cloud computer or it has no screen."
        ),
    ),
    rpc(
        "screen.show",
        show,
        (
            "On a Self-hosted Atlas browsing in Atlas's Chrome, the chat's browser opens in its"
            " own window on the user's computer for them to watch: Atlas keeps holding it and"
            " working in it, and closing the window hides it again. Only screen.take_over gives"
            " it to the user. Refused (unavailable) on a cloud computer, whose Screen shows it,"
            " or where the computer has no screen."
        ),
    ),
    rpc(
        "screen.take_over",
        take_over,
        (
            "The user takes the cloud computer's mouse and keyboard on the Screen: their input"
            " reaches it, and Atlas's browser steps say the user has control until they hand"
            " back."
        ),
    ),
    rpc(
        "screen.hand_back",
        _hand_back_rpc,
        (
            "The user gives the cloud computer back to Atlas; continue_session resumes the same"
            " waiting task after a safe Hand back, without adding a synthetic user message."
            " With ask, that step's ending is kept for screen.endings, and active_tab_id focuses"
            " the tab the user left open. It ends the chat's hand-over: each card the user chose"
            " to send themselves keeps the ending, and Atlas checks their pages."
        ),
    ),
    rpc(
        "screen.endings",
        endings,
        (
            "How each step Atlas asked the user for on a chat's cloud computer ended (done,"
            " skipped, closed), by its ask, oldest first; and the cloud computer's stage the"
            " engine holds for the chat (none for a chat it hasn't told since it started), for"
            " a window following it again."
        ),
    ),
    rpc(
        "computer.presence",
        presence,
        (
            "The user is about to need a chat's cloud computer (typing in the chat): the engine"
            " wakes it early when the chat used it, as a run's early wake does, and tells the"
            " chat's windows each stage of a start it sets off; the answer says what it did"
            " (none, in_flight, woken, refused) and why."
        ),
    ),
    rpc(
        "screen.state",
        state,
        (
            "A chat's Screen now, read by a window that opens the chat or reconnects: the cloud"
            " computer's last update for it, whether the user holds it (Take over until Hand"
            " back) and for which task, whether a website card in it waits on a page there, and"
            " ask: the newest card the user chose to send themselves, for the window's Hand"
            " back to name."
        ),
    ),
)
