"""Direct RPC handler + SQLite round-trip tests for `network.*` Tailscale & Trusted CA methods."""

from __future__ import annotations

import asyncio
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from atlas import paths
from atlas.api.contracts.network_security import (
    TailnetDeviceView,
    TailscaleIdParams,
    TailscaleSaveParams,
    TailscaleStateParams,
    TrustedCaAddParams,
    TrustedCaListParams,
    TrustedCaRemoveParams,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.network_security import NETWORK_SECURITY_ANSWERS
from atlas.api.rpc_errors import RpcError
from atlas.store import db
from atlas.store import network_security as store

_NOW = datetime(2026, 12, 17, 12, 0, 0, tzinfo=UTC)
_HANDLERS = {answer.method.name: answer.handler for answer in NETWORK_SECURITY_ANSWERS}


@dataclass
class _FakeConnection:
    database: sqlite3.Connection
    current_time: float

    def now(self) -> float:
        return self.current_time


def _make_ca_pem(cn: str, *, include_key: bool = False) -> str:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(_NOW - timedelta(days=1))
        .not_valid_after(_NOW + timedelta(days=365))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(private_key=key, algorithm=hashes.SHA256())
    )
    pem = cert.public_bytes(serialization.Encoding.PEM).decode("ascii")
    if include_key:
        pem += "\n" + key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ).decode("ascii")
    return pem


def _run(coro: Any) -> Any:
    return asyncio.run(coro)


def test_all_seven_network_security_rpcs_are_registered() -> None:
    expected = {
        "network.tailscale_state",
        "network.tailscale_save",
        "network.tailscale_set_default",
        "network.tailscale_remove",
        "network.ca_list",
        "network.ca_add",
        "network.ca_remove",
    }
    assert set(_HANDLERS) == expected


def test_tailscale_rpc_round_trip_with_pq_audit_and_default_switch(tmp_path: Path) -> None:
    with paths.profile_at(tmp_path):
        conn = db.connect()
        try:
            rpc_conn = cast("Any", _FakeConnection(database=conn, current_time=_NOW.timestamp()))

            initial = _run(_HANDLERS["network.tailscale_state"](rpc_conn, TailscaleStateParams()))
            assert initial.accounts == []
            assert initial.default_account_id is None

            saved1 = _run(
                _HANDLERS["network.tailscale_save"](
                    rpc_conn,
                    TailscaleSaveParams(
                        label="Official Corp",
                        magic_dns_suffix="acme.ts.net",
                        split_dns_domains=["corp.internal"],
                        status="connected",
                        devices=[
                            TailnetDeviceView(
                                id="dev-old",
                                hostname="legacy-host",
                                tailscale_ip="100.64.1.2",
                                tailscale_version="1.78.0",
                            ),
                            TailnetDeviceView(
                                id="dev-new",
                                hostname="modern-host",
                                tailscale_ip="100.64.1.3",
                                tailscale_version="1.82.0",
                            ),
                        ],
                    ),
                )
            )
            assert len(saved1.accounts) == 1
            acct1 = saved1.accounts[0]
            assert acct1.is_default is True
            assert acct1.pq_blocker_count == 1
            assert [d.blocks_post_quantum for d in acct1.devices] == [True, False]

            rpc_conn.current_time += 5.0
            saved2 = _run(
                _HANDLERS["network.tailscale_save"](
                    rpc_conn,
                    TailscaleSaveParams(
                        label="Headscale Staging",
                        control_url="https://headscale.staging.internal:8443",
                        status="pending_admin_approval",
                    ),
                )
            )
            assert len(saved2.accounts) == 2
            acct2 = next(a for a in saved2.accounts if a.label == "Headscale Staging")
            assert acct2.is_default is False

            switched = _run(
                _HANDLERS["network.tailscale_set_default"](rpc_conn, TailscaleIdParams(id=acct2.id))
            )
            assert switched.default_account_id == acct2.id

            with pytest.raises(RpcError) as exc_info:
                _run(
                    _HANDLERS["network.tailscale_save"](
                        rpc_conn,
                        TailscaleSaveParams(
                            label="Insecure",
                            control_url="http://headscale.local",
                        ),
                    )
                )
            assert exc_info.value.code == RpcErrorCode.INVALID_PARAMS

            after_remove = _run(
                _HANDLERS["network.tailscale_remove"](rpc_conn, TailscaleIdParams(id=acct2.id))
            )
            assert len(after_remove.accounts) == 1
            assert after_remove.default_account_id == acct1.id

            with pytest.raises(RpcError) as missing_err:
                _run(
                    _HANDLERS["network.tailscale_remove"](
                        rpc_conn, TailscaleIdParams(id="ts_nonexistent")
                    )
                )
            assert missing_err.value.code == RpcErrorCode.INVALID_PARAMS
        finally:
            conn.close()


def test_trusted_ca_rpc_round_trip_and_limits(tmp_path: Path) -> None:
    with paths.profile_at(tmp_path):
        conn = db.connect()
        try:
            rpc_conn = cast("Any", _FakeConnection(database=conn, current_time=_NOW.timestamp()))

            empty = _run(_HANDLERS["network.ca_list"](rpc_conn, TrustedCaListParams()))
            assert empty.certs == []
            assert empty.max_certs == 2
            assert empty.bundle_active is False

            with pytest.raises(RpcError) as key_err:
                _run(
                    _HANDLERS["network.ca_add"](
                        rpc_conn,
                        TrustedCaAddParams(
                            label="Bad CA",
                            pem=_make_ca_pem("Bad CA", include_key=True),
                        ),
                    )
                )
            assert key_err.value.code == RpcErrorCode.INVALID_PARAMS

            added1 = _run(
                _HANDLERS["network.ca_add"](
                    rpc_conn,
                    TrustedCaAddParams(label="Corp Root", pem=_make_ca_pem("Corp Root CA")),
                )
            )
            assert len(added1.certs) == 1
            assert added1.certs[0].subject_cn == "Corp Root CA"
            assert added1.bundle_active is True
            assert store.ca_bundle_path().is_file()

            added2 = _run(
                _HANDLERS["network.ca_add"](
                    rpc_conn,
                    TrustedCaAddParams(label="", pem=_make_ca_pem("Staging Root CA")),
                )
            )
            assert len(added2.certs) == 2

            with pytest.raises(RpcError) as cap_err:
                _run(
                    _HANDLERS["network.ca_add"](
                        rpc_conn,
                        TrustedCaAddParams(label="Third", pem=_make_ca_pem("Third CA")),
                    )
                )
            assert cap_err.value.code == RpcErrorCode.INVALID_PARAMS

            after_one_removed = _run(
                _HANDLERS["network.ca_remove"](
                    rpc_conn, TrustedCaRemoveParams(id=added2.certs[0].id)
                )
            )
            assert len(after_one_removed.certs) == 1
            assert after_one_removed.bundle_active is True

            after_all_removed = _run(
                _HANDLERS["network.ca_remove"](
                    rpc_conn, TrustedCaRemoveParams(id=after_one_removed.certs[0].id)
                )
            )
            assert after_all_removed.certs == []
            assert after_all_removed.bundle_active is False
            assert not store.ca_bundle_path().exists()
        finally:
            conn.close()
