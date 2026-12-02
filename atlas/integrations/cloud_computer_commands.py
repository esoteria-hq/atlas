"""Bounded managed-command delivery and receipts; unknown executions are never recreated."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from atlas.integrations.cloud_computer_answers import NoAnswer, Unreachable
from atlas.integrations.cloud_computer_turns import ASK_AGAIN_AFTER
from atlas.integrations.cloud_computer_types import Asker, CommandRun


async def run_command(
    start: Callable[[], Awaitable[dict[str, Any]]],
    command_id: str | None,
    asker: Asker,
    time_limit: int,
    *,
    status: Callable[[str, Asker], Awaitable[dict[str, Any]]],
    wait: Callable[[float], Awaitable[None]],
    clock: Callable[[], float],
) -> CommandRun:
    """Bound delivery and polling together; redeliver one managed identity after a lost reply.

    The callback must preserve the complete request, including its identity and execution fence.
    The server persists that identity before launch: redelivery returns its receipt, including
    an unknown outcome, rather than launching it again. Unmanaged commands never redeliver.
    """
    deadline = clock() + time_limit + 75
    try:
        async with asyncio.timeout(time_limit + 75):
            try:
                answer = await start()
            except NoAnswer:
                if command_id is None:
                    raise
                answer = await start()
            return await _settled(
                answer, command_id, asker, deadline, status=status, wait=wait, clock=clock
            )
    except TimeoutError:
        raise NoAnswer(
            "The command has not settled. Read its saved receipt before continuing; "
            "it was not restarted."
        ) from None


async def _settled(
    answer: dict[str, Any],
    command_id: str | None,
    asker: Asker,
    deadline: float,
    *,
    status: Callable[[str, Asker], Awaitable[dict[str, Any]]],
    wait: Callable[[float], Awaitable[None]],
    clock: Callable[[], float],
) -> CommandRun:
    """Poll until the command limit plus one transport allowance; preserve uncertainty afterward."""
    if command_id is not None:
        while answer.get("status") == "running":
            if clock() >= deadline:
                raise NoAnswer(
                    "The command has not settled. Read its saved receipt before continuing; "
                    "it was not restarted."
                )
            await wait(ASK_AGAIN_AFTER)
            try:
                answer = await status(command_id, asker)
            except (NoAnswer, Unreachable):
                # A lost read says nothing about the command. Keep its original deadline and
                # identity; only read the saved receipt again, never dispatch the command.
                continue
        if answer.get("status") == "unknown":
            raise NoAnswer(
                str(answer.get("output", "Command outcome unknown; it was not recreated."))
            )
    exit_code = answer.get("exit_code")
    return CommandRun(
        exit_code=exit_code if isinstance(exit_code, int) else None,
        output=str(answer.get("output", "")),
        timed_out=answer.get("timed_out") is True,
        stopped=answer.get("stopped") is True,
        cut=answer.get("cut") is True,
    )
