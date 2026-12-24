"""Calendar and retained meeting JSON-RPC handlers."""

from __future__ import annotations

import asyncio
import base64
import sqlite3
from collections.abc import Sequence
from dataclasses import asdict
from functools import partial
from typing import TYPE_CHECKING

from atlas import config
from atlas.api import calendar, invite_cards, promise_states
from atlas.api.card_views import card_viewed
from atlas.api.contracts.approvals import ApprovalCard
from atlas.api.contracts.meetings import (
    CalendarCreateParams,
    CalendarCreateResult,
    CalendarFreeBusyParams,
    CalendarFreeBusyResult,
    CalendarListParams,
    CalendarListResult,
    CalendarSelectParams,
    CalendarSelectResult,
    MeetingGetResult,
    MeetingParams,
    MeetingPromise,
    MeetingRisk,
    MeetingVisual,
    Recording,
    RecordingRegisterParams,
    RecordingRegisterResult,
    RecordingRenameParams,
    RecordingVisualParams,
    RecordingVisualResult,
    UnbackedLine,
    WriteUpParts,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import after_the_answer, rpc
from atlas.api.rpc_errors import RpcError
from atlas.connections.reach import Using
from atlas.integrations.errors import ProviderError
from atlas.store import meeting_visuals, meetings, write_ups
from atlas.store.approvals import Card

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


def using(connection: RpcConnection) -> Using:
    return Using(connection.database, connection.accounts.providers, connection.accounts.clock)


def announced(connection: RpcConnection, card: Card) -> ApprovalCard:
    """A card the engine drafted for a page, as the user sees it; every client hears of it as
    approval.request after this answer."""
    viewed = card_viewed(connection.database, card, now=connection.accounts.clock().timestamp())
    after_the_answer(partial(connection.sessions.approvals.request, card.id))
    return viewed


async def calendar_select(
    connection: RpcConnection, params: CalendarSelectParams
) -> CalendarSelectResult:
    try:
        calendar.selected(using(connection), params.connection_id)
        config.save_calendar_connection(params.connection_id)
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    return CalendarSelectResult(connection_id=params.connection_id)


async def calendar_list(
    connection: RpcConnection, params: CalendarListParams
) -> CalendarListResult:
    try:
        return await calendar.listing(using(connection), params)
    except (ValueError, ProviderError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error


async def calendar_create(
    connection: RpcConnection, params: CalendarCreateParams
) -> CalendarCreateResult:
    try:
        if invite_cards.held(params):
            card = invite_cards.propose(using(connection), params)
            return CalendarCreateResult(card=announced(connection, card))
        return await calendar.create(using(connection), params)
    except (ValueError, ProviderError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error


async def calendar_free_busy(
    connection: RpcConnection, params: CalendarFreeBusyParams
) -> CalendarFreeBusyResult:
    try:
        return await calendar.free_busy(using(connection), params)
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error


async def meeting_get(connection: RpcConnection, params: MeetingParams) -> MeetingGetResult:
    saved = meetings.meeting(connection.database, params.meeting_id)
    if saved is None:
        return MeetingGetResult()
    fresh = await calendar.refresh(using(connection), params.meeting_id)
    record = meetings.latest_recording(connection.database, params.meeting_id)
    view = (
        recording_view(record, meetings.recording_title(connection.database, record))
        if record
        else None
    )
    if view and record:
        database = connection.database
        kept_visuals = meeting_visuals.of_recording(database, record["id"], kept_only=True)
        view.write_up = parts_view(
            database, write_ups.of_meeting(database, params.meeting_id), kept_visuals
        )
    return MeetingGetResult(
        meeting=fresh or calendar.with_recording(using(connection), saved), recording=view
    )


def parts_view(
    database: sqlite3.Connection,
    parts: write_ups.WriteUpParts | None,
    visuals: Sequence[meeting_visuals.MeetingVisual] = (),
) -> WriteUpParts | None:
    if parts is None:
        return None
    return WriteUpParts(
        write_up_id=parts.write_up_id,
        summary=parts.summary,
        decisions=parts.decisions,
        risks=[MeetingRisk.model_validate(asdict(r)) for r in parts.risks],
        promises=[
            MeetingPromise(
                index=index,
                whose=p.whose,
                who=p.who,
                task=p.task,
                quote=p.quote,
                condition=p.condition,
                due=p.due,
                doer=p.doer,
                needs=p.needs,
                filed=promise_states.filed_state(database, p.filed_task),
            )
            for index, p in enumerate(parts.promises)
        ],
        unbacked=[UnbackedLine.model_validate(u.__dict__) for u in parts.unbacked],
        verdict=parts.verdict,
        rewritten=parts.rewritten,
        moments=parts.moments,
        visuals=[
            MeetingVisual(
                tag=v.tag,
                at_sec=v.at_sec,
                caption=v.caption,
                media_type=v.media_type,
                width=v.width,
                height=v.height,
            )
            for v in visuals
        ],
    )


def recording_view(record: meetings.Json, title: str | None = None) -> Recording:
    meta = record["metadata"]
    return Recording(
        id=record["id"],
        meeting_id=record["meeting_id"],
        title=title or meta["title"],
        started_at=meta["started_at"],
        ended_at=meta["ended_at"],
        state=record["state"],
        problem=record["problem"],
        turns=record["turns"],
        ended_by=meta.get("ended_by"),
        capture_loss_ms=meta.get("capture_loss_ms", 0),
        stalled_ms=meta.get("stalled_ms", 0),
        mic_silent=meta.get("mic_silent", False),
        speaker_bleed=record["speaker_bleed"],
        skipped="no_speech" if meetings.no_speech(record) else None,
    )


async def recording_register(
    connection: RpcConnection, params: RecordingRegisterParams
) -> RecordingRegisterResult:
    database = connection.database
    on_calendar: list[str] = []
    if params.meeting_id is None and meetings.recording(database, str(params.recording_id)) is None:
        on_calendar = await calendar.during(using(connection), params.started_at, params.ended_at)
    try:
        record = meetings.register(database, params.model_dump(mode="json"), on_calendar)
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    title = meetings.recording_title(connection.database, record)
    return RecordingRegisterResult(recording=recording_view(record, title))


async def recording_rename(
    connection: RpcConnection, params: RecordingRenameParams
) -> MeetingGetResult:
    try:
        meeting_id = meetings.rename_recording(
            connection.database, str(params.recording_id), params.title
        )
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    return await meeting_get(connection, MeetingParams(meeting_id=meeting_id))


async def _recording_visual(
    connection: RpcConnection, params: RecordingVisualParams
) -> RecordingVisualResult:
    visual = meeting_visuals.get(connection.database, str(params.recording_id), params.tag)
    if visual is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Atlas cannot find this meeting visual.")
    raw = await asyncio.to_thread(meeting_visuals.read_bytes, visual)
    if raw is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Atlas cannot find this meeting visual.")
    return RecordingVisualResult(
        tag=visual.tag,
        at_sec=visual.at_sec,
        caption=visual.caption,
        media_type=visual.media_type,
        data=base64.b64encode(raw).decode(),
        width=visual.width,
        height=visual.height,
    )


MEETING_ANSWERS = (
    rpc("calendar.select", calendar_select, "Choose one connected account's calendar."),
    rpc(
        "calendar.list",
        calendar_list,
        ("The connected account's primary calendar in a date window, with retained recordings."),
    ),
    rpc(
        "calendar.create",
        calendar_create,
        (
            "Create the invite on the connected primary calendar; submitting authorizes"
            " invitations. Who decided it is `by`, pressed (the default) or spoken; a spoken"
            " invite the floor holds (more than ten guests) creates nothing and returns its"
            " pending `card` instead."
        ),
    ),
    rpc(
        "calendar.free_busy",
        calendar_free_busy,
        ("The user's and each guest's busy times on the chosen calendar account, for Find a time."),
    ),
    rpc(
        "meeting.get",
        meeting_get,
        (
            "A retained calendar occurrence and its latest recording, with its newest write-up"
            " in parts (summary, decisions, risks, and the promises made in this meeting only)"
            " once Atlas has read it."
        ),
    ),
    rpc(
        "recording.rename",
        recording_rename,
        ("Rename an off-calendar meeting without changing its recording or saved Page ask."),
    ),
    rpc(
        "recording.register",
        recording_register,
        ("Register completed audio before its authenticated upload; a repeated id is idempotent."),
    ),
    rpc(
        "recording.visual",
        _recording_visual,
        ("One shared-screen visual kept for a recording, as base64."),
    ),
)
