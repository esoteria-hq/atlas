"""Authenticated brief generation, and Documents' reads: briefs, the documents Atlas made in the
user's chats and their routines' reports (`written_documents`)."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import TYPE_CHECKING

from atlas import config
from atlas.api import brief_request, written_documents
from atlas.api import routines as routine_handlers
from atlas.api.brief_execution import SKILLS, ensure
from atlas.api.contracts.briefs import (
    BriefConfigureParams,
    BriefParams,
    BriefRunResult,
    BriefSettings,
    DocumentChangeParams,
    DocumentGetResult,
    DocumentListResult,
    DocumentParams,
    DocumentReadResult,
    EmptyParams,
)
from atlas.api.contracts.routines import RoutineActionParams
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.connections.reach import Using
from atlas.store import brief_notes, briefs, routines

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def generate(connection: RpcConnection, params: BriefParams) -> BriefRunResult:
    try:
        return await brief_request.generate(
            connection.agent,
            Using(connection.database, connection.accounts.providers, connection.accounts.clock),
            params,
        )
    except (ValueError, OSError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error


async def listing(connection: RpcConnection, _: EmptyParams) -> DocumentListResult:
    return documents_now(connection.database, connection.accounts.clock())


def documents_now(database: sqlite3.Connection, now: datetime) -> DocumentListResult:
    """The documents as Documents lists them at `now`, the briefs written by then published."""
    briefs.publish(database)
    return documents_listed(database, now)


def documents_listed(database: sqlite3.Connection, now: datetime) -> DocumentListResult:
    """What `documents_now` answers once the briefs written are published (as brief delivery
    does every half second); reads only."""
    zone = config.rep_timezone()
    today = (now.astimezone(zone) if zone else now).date()
    return DocumentListResult(
        documents=written_documents.listed(database, today, zone), today=today.isoformat()
    )


async def get(connection: RpcConnection, params: DocumentParams) -> DocumentGetResult:
    briefs.publish(connection.database)
    return DocumentGetResult(
        document=written_documents.find(connection.database, params.id, config.rep_timezone())
    )


async def read(connection: RpcConnection, params: DocumentParams) -> DocumentReadResult:
    try:
        return DocumentReadResult(
            read_at=written_documents.read(
                connection.database,
                params.id,
                connection.accounts.clock().timestamp(),
                config.rep_timezone(),
            )
        )
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error


async def settings(connection: RpcConnection, _: EmptyParams) -> BriefSettings:
    ensure(connection.database, connection.accounts.clock().timestamp())
    enabled: dict[str, bool] = {}
    for kind in SKILLS:
        routine = routines.find(connection.database, "brief:" + kind)
        enabled[kind] = bool(routine and routine.enabled and not routine.deleted)
    zone = config.rep_timezone()
    return BriefSettings(
        morning=enabled["morning"],
        pre=enabled["pre"],
        post=enabled["post"],
        morning_time=config.brief_morning_time(),
        timezone=str(zone) if zone else None,
        pre_lead=config.brief_pre_lead(),
        pre_meetings=brief_notes.meetings(connection.database, "pre"),
        post_meetings=brief_notes.meetings(connection.database, "post"),
    )


async def configure(connection: RpcConnection, params: BriefConfigureParams) -> BriefSettings:
    ensure(connection.database, connection.accounts.clock().timestamp())
    for kind in SKILLS:
        value = getattr(params, kind)
        if value is not None:
            routine = routines.find(connection.database, "brief:" + kind)
            if routine and routine.deleted:
                await routine_handlers.restore(
                    connection, RoutineActionParams(routine_id=routine.id)
                )
            await routine_handlers.change(
                connection, RoutineActionParams(routine_id="brief:" + kind, enabled=value)
            )
    if params.morning_time is not None:
        config.save_brief_morning_time(params.morning_time)
    if params.pre_lead is not None:
        config.save_brief_pre_lead(params.pre_lead)
    now = connection.accounts.clock().timestamp()
    if params.pre_meetings is not None:
        brief_notes.set_meetings(connection.database, "pre", params.pre_meetings, now=now)
    if params.post_meetings is not None:
        brief_notes.set_meetings(connection.database, "post", params.post_meetings, now=now)
    return await settings(connection, EmptyParams())


BRIEF_ANSWERS = (
    rpc("brief.settings", settings, "Read built-in brief switches and delivery time."),
    rpc("brief.configure", configure, "Change built-in brief switches or morning delivery time."),
    rpc("brief.generate", generate, "Generate a fresh brief using the effective skill."),
    rpc("document.list", listing, "List retained briefs."),
    rpc("document.get", get, "Read a retained brief."),
    rpc("document.read", read, "Mark a retained brief read.", params=DocumentChangeParams),
)
