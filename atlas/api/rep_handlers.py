"""The user's own JSON-RPC handlers on /ws (ws.HANDLERS takes them from REP_ANSWERS): the user as
Account shows them, their name (saved, else their first Google or Microsoft connection's), that
mailbox, their time zone and the computer it came from (said on the device line,
atlas/devices/devices.py) and the computers signed in to their Atlas, with a rename and forgetting a
computer when it signs out (never the engine's own Device, which signs in nowhere: its computer is
listed once, by the app on it,
docs/adr/2026-12-03-the-engine-reads-files-itself-where-no-mac-app-does.md); their business
address (`atlas.business_address`), read and saved; and Privacy's two doors, every session the user
had with Atlas, its memory of them and the Glances kept exported as one file, or forgotten for
good."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, get_args

from atlas import business_address, config, time_zones
from atlas.api import forgetting
from atlas.api.contracts.device import DevicePlatform
from atlas.api.contracts.registry_rep import (
    REP_BUSINESS_ADDRESS,
    REP_CLOCK,
    REP_EXPORT,
    REP_FORGET,
    REP_FORGET_DEVICE,
    REP_GET,
    REP_RENAME,
    REP_SAVE_BUSINESS_ADDRESS,
)
from atlas.api.contracts.rep import (
    BusinessAddress,
    ExportedGlance,
    ExportedGlanceDay,
    ExportedMemory,
    ExportedMessage,
    ExportedRolodexFile,
    ExportedSession,
    MailProvider,
    RepBusinessAddress,
    RepBusinessAddressParams,
    RepClockParams,
    RepClockResult,
    RepDevice,
    RepExportParams,
    RepExportResult,
    RepForgetDeviceParams,
    RepForgetDeviceResult,
    RepForgetParams,
    RepForgetResult,
    RepGetParams,
    RepMailbox,
    RepRenameParams,
    RepRenameResult,
    RepSaveBusinessAddressParams,
    RepTimezone,
    RepView,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import answered_by
from atlas.api.rpc_errors import RpcError
from atlas.devices.devices import ENGINE_DEVICE_ID
from atlas.memory import store as memory
from atlas.memory import your_voice
from atlas.store import devices, glances, rolodex_forget
from atlas.store import sessions as stored
from atlas.store.connections import Connection, list_connections
from atlas.store.devices import StoredDevice
from atlas.store.rolodex_people import rep_addresses
from atlas.store.users_name import users_name

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

# The longest name Account keeps.
_NAME_CHARS = 60
_MAIL: tuple[MailProvider, ...] = get_args(MailProvider.__value__)
_PLATFORMS: tuple[DevicePlatform, ...] = get_args(DevicePlatform.__value__)


async def get(connection: RpcConnection, _: RepGetParams) -> RepView:
    mail = _mailbox(list_connections(connection.database))
    zone = config.rep_timezone()
    return RepView(
        name=users_name(connection.database),
        mailbox=mail,
        addresses=sorted(rep_addresses(connection.database)),
        devices=[
            device for stored in devices.listed(connection.database) if (device := _device(stored))
        ],
        timezone=RepTimezone(
            name=zone.key, device_id=devices.zone_from(connection.database, zone.key)
        )
        if zone
        else None,
    )


def _mailbox(connections: list[Connection]) -> RepMailbox | None:
    """The first Google or Microsoft connection's mailbox."""
    for each in connections:
        provider: MailProvider | None = _known(_MAIL, each.provider)
        if provider:
            return RepMailbox(provider=provider, address=each.address)
    return None


def _device(stored: StoredDevice) -> RepDevice | None:
    platform: DevicePlatform | None = _known(_PLATFORMS, stored.platform)
    if not platform or stored.id == ENGINE_DEVICE_ID:
        return None
    return RepDevice(
        id=stored.id,
        name=stored.name,
        platform=platform,
        last_seen=stored.last_seen,
        signed_in_as=stored.signed_in_as,
    )


def _known[T](choices: tuple[T, ...], value: object) -> T | None:
    """`value` as one of `choices`, or None when it is none of them."""
    return next((choice for choice in choices if choice == value), None)


async def rename(_connection: RpcConnection, params: RepRenameParams) -> RepRenameResult:
    name = " ".join(params.name.split())
    if not name or len(name) > _NAME_CHARS:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, f"A name is 1 to {_NAME_CHARS} characters.")
    config.save_rep_name(name)
    return RepRenameResult(name=name)


# Older desktop apps still read and save the business address from Settings' Account; the current
# one leaves it to chat (SaveBusinessAddress), so these stay for them.
async def read_business_address(
    _connection: RpcConnection, _: RepBusinessAddressParams
) -> RepBusinessAddress:
    saved = business_address.business_address()
    return RepBusinessAddress(
        business_address=BusinessAddress(company=saved.company, address=saved.address)
        if saved
        else None
    )


async def save_business_address(
    _connection: RpcConnection, params: RepSaveBusinessAddressParams
) -> BusinessAddress:
    try:
        kept = business_address.save_business_address(params.company, params.address)
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    return BusinessAddress(company=kept.company, address=kept.address)


async def clock(connection: RpcConnection, params: RepClockParams) -> RepClockResult:
    if connection.website is None:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            "Only the website says its clock so: a computer says it on its device line.",
        )
    current = time_zones.current_name(params.timezone)
    if current is None:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS, f"Atlas doesn't know the zone {params.timezone}."
        )
    now = time.time()  # noqa: TID251 - written before the clock rule
    moved = devices.website_zone_moved(connection.database, connection.website, current, now=now)
    if moved:
        config.save_rep_timezone(current)
    return RepClockResult(moved=moved)


async def forget_device(
    connection: RpcConnection, params: RepForgetDeviceParams
) -> RepForgetDeviceResult:
    return RepForgetDeviceResult(forgotten=devices.forget(connection.database, params.device_id))


async def export(connection: RpcConnection, _: RepExportParams) -> RepExportResult:
    held = memory.MemoryStore()
    return RepExportResult(
        exported_at=connection.accounts.clock().timestamp(),
        sessions=[
            _exported(connection, session)
            for session in stored.the_reps_sessions(connection.database)
        ],
        memory=ExportedMemory(
            about_you=held.entries("user"),
            notes=held.entries("memory"),
            your_voice=your_voice.text(),
        ),
        rolodex=[
            ExportedRolodexFile(path=path, text=text)
            for path, text in rolodex_forget.exported_files()
        ],
        glances=[
            ExportedGlanceDay(
                day=day,
                glances=[
                    ExportedGlance(
                        id=glance.id,
                        taken_at=glance.taken_at,
                        app=glance.app,
                        bundle_id=glance.bundle_id,
                        title=glance.title,
                        url=glance.url,
                        text=glance.text,
                    )
                    for glance in kept
                ],
            )
            for day, kept in glances.by_day(connection.database)
        ],
    )


def _exported(connection: RpcConnection, session: stored.Session) -> ExportedSession:
    """A session as the rep saw it: their words and Atlas's, never a tool's output."""
    return ExportedSession(
        id=session.id,
        kind="compose" if session.source == "compose" else "chat",
        title=session.title or "",
        last_activity_at=session.last_activity_at,
        messages=[
            ExportedMessage(
                said_by="you" if message.role == "user" else "atlas",
                text=message.content,
                at=message.created_at,
            )
            for message in stored.display_history(connection.database, session.id)
            if message.role != "tool" and message.content.strip()
        ],
    )


async def forget(connection: RpcConnection, _: RepForgetParams) -> RepForgetResult:
    """Forget everything (`forgetting.forget`), this engine stopping the work it names. Turned
    down before it began, it answers `NOTHING_CHANGED`; any other failure, `NotFinished` among
    them, may have forgotten some or all of it, so it breaks (`INTERNAL_ERROR`) and pressing again
    under its key runs it again."""
    try:
        return await forgetting.forget(connection)
    except forgetting.NotForgotten as error:
        raise RpcError(RpcErrorCode.NOTHING_CHANGED, str(error)) from error


REP_ANSWERS = (
    answered_by(REP_GET, get),
    answered_by(REP_RENAME, rename),
    answered_by(REP_BUSINESS_ADDRESS, read_business_address),
    answered_by(REP_SAVE_BUSINESS_ADDRESS, save_business_address),
    answered_by(REP_FORGET_DEVICE, forget_device),
    answered_by(REP_CLOCK, clock),
    answered_by(REP_EXPORT, export),
    answered_by(REP_FORGET, forget),
)
