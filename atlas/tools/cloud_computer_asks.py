"""Asking the run's cloud computer from a tool: what the browser, terminal and file tools share.
A wait on it ends at once when the rep presses Stop (`Stopped`), and its refusals come back as
`CloudComputerError` in words for the model."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import cast

from atlas.config import cloud_capabilities, has_cloud_computer
from atlas.integrations.cloud_computer import Asker, CloudComputer, CloudComputerError
from atlas.store import action_reviews, cloud_secrets, task_folders, tasks
from atlas.store.vault import VaultUnavailable
from atlas.tools.moving_in import move_in_once
from atlas.tools.no_cloud_computer import NO_CLOUD_COMPUTER as NO_CLOUD_COMPUTER
from atlas.tools.no_cloud_computer import NO_WHOLE_CLOUD_COMPUTER
from atlas.tools.registry import ToolContext

STOPPED = "Atlas stopped waiting for its cloud computer: the user pressed Stop."

type Ask[T] = Callable[[CloudComputer, Asker], Awaitable[T]]


class Stopped(Exception):
    """The rep pressed Stop while Atlas waited on its cloud computer."""


def saved_secrets(context: ToolContext) -> dict[str, str]:
    """The user's secrets for commands, by name, for a command's environment
    (`store.cloud_secrets`); none while the Vault can't be opened."""
    try:
        return cloud_secrets.environment(context.database)
    except VaultUnavailable:
        return {}


async def ask_cloud_computer[T](context: ToolContext, ask: Ask[T]) -> T:
    """`ask` of the run's cloud computer, given up on when the rep presses Stop (`Stopped`).
    Raises CloudComputerError with its reason in words for the model."""
    computer = cast(CloudComputer | None, context.cloud_computer)
    if computer is None:
        raise CloudComputerError(NO_CLOUD_COMPUTER)
    if context.reviewed_card_id:
        action_reviews.check(
            context.database, context.reviewed_card_id, now=context.clock().timestamp()
        )
    elif context.task and not tasks.owned(
        context.database, context.task, now=context.clock().timestamp()
    ):
        raise Stopped
    if has_cloud_computer():
        # A whole cloud computer's storage and home folder; Atlas's Chrome has neither.
        limits = cloud_capabilities()
        asker = run_asker(context)
        # Waking is heard where the asker asks: a computerUse Subagent's, in its parent's chat.
        await or_stop(
            context,
            computer.configure_storage(
                limits.project_bytes, limits.free_bytes, session_id=asker.session_id
            ),
        )
        await or_stop(
            context,
            move_in_once(context.database, computer, now=context.clock().timestamp()),
        )
    return await or_stop(context, ask(computer, run_asker(context)))


async def ask_whole_cloud_computer[T](context: ToolContext, ask: Ask[T]) -> T:
    """`ask_cloud_computer`, for an ask only a whole cloud computer answers (its commands,
    files, repositories, feeds and coding jobs): never sent to Atlas's Chrome, which only
    browses, but refused with CloudComputerError saying so."""
    if context.cloud_computer is not None and not has_cloud_computer():
        raise CloudComputerError(NO_WHOLE_CLOUD_COMPUTER)
    return await ask_cloud_computer(context, ask)


def run_asker(context: ToolContext) -> Asker:
    """The parent browser and session for computerUse, with its chat task folder."""
    owner = tasks.browser_owner(context.database, context.task) if context.task else None
    return Asker(
        owner.session_id if owner else context.session_id,
        context.trigger,
        owner.id if owner else None,
        owner.epoch if owner else None,
        context.authority_guard,
        context.expected_evidence,
        task_folders.folder_of(
            context.database, owner.session_id if owner else context.session_id, now=context.clock()
        ),
    )


async def or_stop[T](context: ToolContext, waiting: Awaitable[T]) -> T:
    """`waiting`'s result, unless the rep presses Stop first (`Stopped`, and it is cancelled)."""
    asked = asyncio.ensure_future(waiting)
    if context.stopped is None:
        return await asked
    stop = asyncio.ensure_future(context.stopped.wait())
    try:
        await asyncio.wait({asked, stop}, return_when=asyncio.FIRST_COMPLETED)
    except asyncio.CancelledError:
        # The call was cancelled: the ask goes with it, never left polling on its own.
        asked.cancel()
        raise
    finally:
        stop.cancel()
    if not asked.done():
        asked.cancel()
        raise Stopped
    return asked.result()
