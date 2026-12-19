"""Settings › Private network & Trusted Private CA RPC handlers over `/ws`."""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

from atlas.api.contracts.network_security import (
    TailnetAccountView,
    TailnetDeviceView,
    TailscaleIdParams,
    TailscaleSaveParams,
    TailscaleStateParams,
    TailscaleStateResult,
    TrustedCaAddParams,
    TrustedCaListParams,
    TrustedCaListResult,
    TrustedCaRemoveParams,
    TrustedCaView,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.store import network_security as store
from atlas.tailscale_network import MAX_TRUSTED_CA_CERTS, TailnetDevice

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


def _account_view(record: store.TailscaleAccountRecord) -> TailnetAccountView:
    devices = [
        TailnetDeviceView(
            id=device.id,
            hostname=device.hostname,
            tailscale_ip=device.tailscale_ip,
            tailscale_version=device.tailscale_version,
            online=device.online,
            blocks_post_quantum=device.blocks_post_quantum,
        )
        for device in record.devices
    ]
    pq_blockers = sum(1 for device in record.devices if device.blocks_post_quantum)
    return TailnetAccountView(
        id=record.id,
        label=record.label,
        control_url=record.control_url,
        magic_dns_suffix=record.magic_dns_suffix,
        split_dns_domains=list(record.split_dns_domains),
        is_default=record.is_default,
        status=record.status,
        devices=devices,
        pq_blocker_count=pq_blockers,
        updated_at=record.updated_at,
    )


def _tailscale_state(database: sqlite3.Connection) -> TailscaleStateResult:
    accounts = [_account_view(record) for record in store.list_tailscale_accounts(database)]
    default_id = next((item.id for item in accounts if item.is_default), None)
    return TailscaleStateResult(accounts=accounts, default_account_id=default_id)


def _ca_list(database: sqlite3.Connection) -> TrustedCaListResult:
    certs = [
        TrustedCaView(
            id=record.id,
            label=record.label,
            subject_cn=record.subject_cn,
            issuer_cn=record.issuer_cn,
            sha256_fingerprint=record.sha256_fingerprint,
            not_before=record.not_before,
            not_after=record.not_after,
            created_at=record.created_at,
        )
        for record in store.list_trusted_ca_certs(database)
    ]
    bundle_active = bool(certs) and store.ca_bundle_path().is_file()
    return TrustedCaListResult(
        certs=certs,
        max_certs=MAX_TRUSTED_CA_CERTS,
        bundle_active=bundle_active,
    )


async def _read_tailscale_state(
    connection: RpcConnection, _: TailscaleStateParams
) -> TailscaleStateResult:
    return _tailscale_state(connection.database)


async def _save_tailscale(
    connection: RpcConnection, params: TailscaleSaveParams
) -> TailscaleStateResult:
    devices = tuple(
        TailnetDevice(
            id=device.id,
            hostname=device.hostname,
            tailscale_ip=device.tailscale_ip,
            tailscale_version=device.tailscale_version,
            online=device.online,
            blocks_post_quantum=device.blocks_post_quantum,
        )
        for device in params.devices
    )
    payload = store.TailscaleAccountInput(
        id=params.id,
        label=params.label,
        control_url=params.control_url,
        magic_dns_suffix=params.magic_dns_suffix,
        split_dns_domains=tuple(params.split_dns_domains),
        is_default=params.is_default,
        status=params.status,
        devices=devices,
    )
    try:
        store.save_tailscale_account(connection.database, payload, now=connection.now())
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    return _tailscale_state(connection.database)


async def _set_default_tailscale(
    connection: RpcConnection, params: TailscaleIdParams
) -> TailscaleStateResult:
    try:
        store.set_default_tailscale_account(connection.database, params.id, now=connection.now())
    except KeyError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    return _tailscale_state(connection.database)


async def _remove_tailscale(
    connection: RpcConnection, params: TailscaleIdParams
) -> TailscaleStateResult:
    removed = store.remove_tailscale_account(connection.database, params.id, now=connection.now())
    if not removed:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, f"Tailscale account not found: {params.id}")
    return _tailscale_state(connection.database)


async def _list_ca(connection: RpcConnection, _: TrustedCaListParams) -> TrustedCaListResult:
    return _ca_list(connection.database)


async def _add_ca(connection: RpcConnection, params: TrustedCaAddParams) -> TrustedCaListResult:
    try:
        store.add_trusted_ca_cert(
            connection.database,
            label=params.label,
            pem=params.pem,
            now=connection.now(),
        )
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    return _ca_list(connection.database)


async def _remove_ca(
    connection: RpcConnection, params: TrustedCaRemoveParams
) -> TrustedCaListResult:
    removed = store.remove_trusted_ca_cert(connection.database, params.id)
    if not removed:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, f"Trusted CA not found: {params.id}")
    return _ca_list(connection.database)


NETWORK_SECURITY_ANSWERS = (
    rpc(
        "network.tailscale_state",
        _read_tailscale_state,
        "Read configured Tailscale accounts, DNS settings, and post-quantum audit status.",
    ),
    rpc(
        "network.tailscale_save",
        _save_tailscale,
        "Create or update a Tailscale account (official or custom Headscale control plane).",
    ),
    rpc(
        "network.tailscale_set_default",
        _set_default_tailscale,
        "Switch the active default Tailscale account for private-network routing.",
    ),
    rpc(
        "network.tailscale_remove",
        _remove_tailscale,
        "Remove a configured Tailscale account.",
    ),
    rpc(
        "network.ca_list",
        _list_ca,
        "List installed Trusted Private CA certificates.",
    ),
    rpc(
        "network.ca_add",
        _add_ca,
        "Validate and install a public Trusted Private CA PEM certificate (max 2).",
    ),
    rpc(
        "network.ca_remove",
        _remove_ca,
        "Remove an installed Trusted Private CA certificate and refresh the CA bundle.",
    ),
)
