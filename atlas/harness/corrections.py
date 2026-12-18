"""Taking the user's corrections into a run: each one waiting, before a model call, stored as a
plain user message the call reads (`loop`)."""

import asyncio
from dataclasses import replace
from datetime import datetime
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from atlas.config import calendar_timezone
from atlas.harness import sent_pictures
from atlas.harness.control import ENDED_FIRST, Correction, CorrectionRefused
from atlas.harness.events import CorrectionTaken
from atlas.harness.rep_time import api_content
from atlas.store import checkpoints, traces
from atlas.store.db import transaction
from atlas.store.sessions import DisplayMetadata, Message, add_message

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext


async def take_corrections(run: "RunContext", *, cut: str | None) -> list[CorrectionTaken]:
    """Store every correction waiting, in the order they came, each as a user message whose sent
    copy carries the [Now: …] line, and tell each waiting submitter its id. `cut` is the traced
    call the run's model call just cut short was (None: none, or nothing traced it), which a
    correction that cut it marks redirected."""
    corrections = run.control.take_corrections()
    if not corrections:
        return []
    if cut is not None and any(correction.status == "redirected" for correction in corrections):
        traces.redirected(run.connection, cut)
    now = run.clock()
    accepted: list[tuple[Correction, int]] = []
    for index, correction in enumerate(corrections):
        try:
            with transaction(run.connection):
                prepared = (
                    replace(correction, told=correction.prepare())
                    if correction.prepare is not None
                    else correction
                )
                message_id = add_message(
                    run.connection,
                    run.session_id,
                    _as_message(prepared, now, run.zone),
                    now=now.timestamp(),
                    task_id=(
                        run.tool_context.run_state.task.id
                        if run.tool_context.run_state.task
                        else None
                    ),
                )
                if correction.on_recorded is not None:
                    correction.on_recorded(message_id)
            if correction.pictures:
                sent_pictures.remember(run.session_id, message_id, correction.pictures)
                run.pictures = {**run.pictures, message_id: correction.pictures}
        except CorrectionRefused as refused:
            if not correction.taken.done():
                correction.taken.set_exception(refused)
            continue
        except BaseException:
            for left in corrections[index:]:
                if not left.taken.done():
                    left.taken.set_exception(CorrectionRefused(ENDED_FIRST))
            raise
        accepted.append((correction, message_id))
        if not correction.taken.done():
            correction.taken.set_result(message_id)
    if accepted:
        run.reminding = False
        run.owes_send = ""
    await asyncio.sleep(0)  # noqa: TID251 - yields to the event loop, waits for nothing
    run.noted = run.noted and not accepted
    return [CorrectionTaken(message_id, correction.text) for correction, message_id in accepted]


def sync_instruction_revision(run: "RunContext") -> None:
    """Record the task's current instruction revision on `run.tool_context` after corrections are
    taken in, so `TodoWrite` accepts updates for this turn and rejects stale ones after a newer
    correction arrives."""
    task = run.tool_context.run_state.task
    run.tool_context = replace(
        run.tool_context,
        run_state=replace(
            run.tool_context.run_state,
            instruction_revision=checkpoints.revision(run.connection, task) if task else None,
        ),
    )


def _as_message(correction: Correction, now: datetime, zone: ZoneInfo | None) -> Message:
    return Message(
        "user",
        correction.text,
        api_content=api_content(
            correction.told or correction.text,
            now=now,
            zone=zone,
            calendar_zone=calendar_timezone(),
        ),
        display_metadata=DisplayMetadata(out_of_band=True),
    )
