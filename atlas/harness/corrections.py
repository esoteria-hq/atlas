"""Taking the user's corrections into a run: each one waiting, before a model call, stored as a
plain user message the call reads (`loop`)."""

import asyncio
from dataclasses import replace
from datetime import datetime
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from atlas.config import calendar_timezone
from atlas.harness.control import ENDED_FIRST, Correction, CorrectionRefused
from atlas.harness.events import CorrectionTaken
from atlas.harness.rep_time import api_content
from atlas.store.db import transaction
from atlas.store.sessions import DisplayMetadata, Message, add_message

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext


async def take_corrections(run: "RunContext") -> list[CorrectionTaken]:
    """Store every correction waiting, in the order they came, each as a user message whose sent
    copy carries the [Now: …] line, and tell each waiting submitter its id.

    A correction is a plain user message wherever it lands, as Grok Bot delivers a message sent
    while it works: tool results are their own wrapped items (`source_evidence.tool_result`), so
    nothing in them can pass for the user's words.
    """
    corrections = run.control.take_corrections()
    if not corrections:
        return []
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
                    task_id=run.tool_context.task.id if run.tool_context.task else None,
                )
                if correction.on_recorded is not None:
                    correction.on_recorded(message_id)
            if correction.pictures:
                run.pictures = {**run.pictures, message_id: correction.pictures}
        except CorrectionRefused as refused:
            if not correction.taken.done():
                correction.taken.set_exception(refused)
            continue
        except BaseException:
            # The run fails here: no submit waits forever on words it will never take.
            for left in corrections[index:]:
                if not left.taken.done():
                    left.taken.set_exception(CorrectionRefused(ENDED_FIRST))
            raise
        accepted.append((correction, message_id))
        if not correction.taken.done():
            correction.taken.set_result(message_id)
    if accepted:
        run.reminding = False
    # One turn of the event loop, so each waiting prompt.submit answers before the run's next
    # event.
    await asyncio.sleep(0)  # noqa: TID251 - yields to the event loop, waits for nothing
    # The user's words start a new turn: the next call writes the note after them.
    run.noted = run.noted and not accepted
    return [CorrectionTaken(message_id, correction.text) for correction, message_id in accepted]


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
