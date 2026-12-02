"""Calendar and retained meeting JSON-RPC handlers."""

from __future__ import annotations

import sqlite3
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
    Recording,
    RecordingRegisterParams,
    RecordingRegisterResult,
    RecordingRenameParams,
    UnbackedLine,
    WriteUpParts,
)
from atlas.api.contracts.registry_meetings import (
    CALENDAR_CREATE,
    CALENDAR_LIST,
    CALENDAR_SELECT,
    MEETING_GET,
    RECORDING_REGISTER,
    RECORDING_RENAME,
)
from atlas.api.contracts.registry_offers import CALENDAR_FREE_BUSY
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import after_the_answer, answered_by
from atlas.api.rpc_errors import RpcError
from atlas.connections.reach import Using
from atlas.integrations.errors import ProviderError
from atlas.store import meetings, write_ups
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
    if view:
        database = connection.database
        view.write_up = parts_view(database, write_ups.of_meeting(database, params.meeting_id))
    return MeetingGetResult(
        meeting=fresh or calendar.with_recording(using(connection), saved), recording=view
    )


def parts_view(
    database: sqlite3.Connection, parts: write_ups.WriteUpParts | None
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
        # The menu bar's Record names no meeting: the calendar, read now, says which it was made in.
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


MEETING_ANSWERS = (
    answered_by(CALENDAR_SELECT, calendar_select),
    answered_by(CALENDAR_LIST, calendar_list),
    answered_by(CALENDAR_CREATE, calendar_create),
    answered_by(CALENDAR_FREE_BUSY, calendar_free_busy),
    answered_by(MEETING_GET, meeting_get),
    answered_by(RECORDING_RENAME, recording_rename),
    answered_by(RECORDING_REGISTER, recording_register),
)
