"""Unit tests for Tailscale enterprise rules, post-quantum audit, and Trusted Private CAs."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from atlas import paths
from atlas.store import db
from atlas.store import network_security as store
from atlas.tailscale_network import (
    DEFAULT_CONTROL_URL,
    MAX_TRUSTED_CA_CERTS,
    TailnetDevice,
    audit_post_quantum,
    classify_tailscale_error,
    is_tailnet_host,
    parse_trusted_ca_pem,
    validate_control_url,
    write_ca_bundle,
)

_NOW = datetime(2026, 12, 17, 12, 0, 0, tzinfo=UTC)


def _make_cert_pem(
    common_name: str,
    *,
    is_ca: bool = True,
    days_before: int = 1,
    days_after: int = 365,
    include_key: bool = False,
) -> str:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common_name)])
    builder = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(_NOW - timedelta(days=days_before))
        .not_valid_after(_NOW + timedelta(days=days_after))
        .add_extension(x509.BasicConstraints(ca=is_ca, path_length=None), critical=True)
    )
    cert = builder.sign(private_key=key, algorithm=hashes.SHA256())
    pem = cert.public_bytes(serialization.Encoding.PEM).decode("ascii")
    if include_key:
        key_pem = key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ).decode("ascii")
        return pem + "\n" + key_pem
    return pem


def test_validate_control_url_accepts_official_and_custom_https() -> None:
    assert validate_control_url(DEFAULT_CONTROL_URL) == DEFAULT_CONTROL_URL
    assert validate_control_url("https://ControlPlane.Tailscale.com/") == DEFAULT_CONTROL_URL
    assert (
        validate_control_url("https://headscale.acme.internal:8443/ts/")
        == "https://headscale.acme.internal:8443/ts"
    )
    assert validate_control_url("https://10.0.0.5:8443") == "https://10.0.0.5:8443"
    assert validate_control_url("https://[64:ff9b::8.8.8.8]") == "https://[64:ff9b::8.8.8.8]"


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "http://headscale.acme.internal",
        "https://localhost:8443",
        "https://sub.localhost",
        "https://127.0.0.1:8443",
        "https://[::1]:8443",
        "https://169.254.169.254",
        "https://[64:ff9b::169.254.169.254]",
        "https://[64:ff9b::127.0.0.1]",
        "https://[64:ff9b:1::169.254.169.254]",
        "https://[::ffff:127.0.0.1]",
        "https://[::ffff:169.254.169.254]",
        "https://[::169.254.169.254]",
        "https://[::127.0.0.1]",
        "https://240.0.0.1",
        "https://[2002:a9fe:a9fe::1]",
        "https://user:pass@headscale.acme.internal",
        "https://headscale.acme.internal?foo=bar",
        "https://headscale.acme.internal#frag",
    ],
)
def test_validate_control_url_rejects_unsafe_inputs(bad_url: str) -> None:
    with pytest.raises(ValueError):
        validate_control_url(bad_url)


def test_is_tailnet_host_matches_cgnat_magic_dns_and_split_dns() -> None:
    assert is_tailnet_host("100.64.0.1", magic_dns_suffix="", split_dns_domains=()) is True
    assert is_tailnet_host("100.127.255.254", magic_dns_suffix="", split_dns_domains=()) is True
    assert is_tailnet_host("100.63.255.254", magic_dns_suffix="", split_dns_domains=()) is False
    assert (
        is_tailnet_host("8.8.8.8", magic_dns_suffix="tail123.ts.net", split_dns_domains=()) is False
    )
    assert is_tailnet_host("db.tail123.ts.net", magic_dns_suffix="", split_dns_domains=()) is True

    # Short MagicDNS single-label names only match when magic_dns_suffix is configured.
    assert is_tailnet_host("intranet", magic_dns_suffix="corp.ts.net", split_dns_domains=()) is True
    assert is_tailnet_host("intranet", magic_dns_suffix="", split_dns_domains=()) is False
    assert (
        is_tailnet_host("localhost", magic_dns_suffix="corp.ts.net", split_dns_domains=()) is False
    )

    # Split-DNS matching
    assert (
        is_tailnet_host(
            "git.corp.internal",
            magic_dns_suffix="",
            split_dns_domains=("corp.internal",),
        )
        is True
    )
    assert (
        is_tailnet_host(
            "corp.internal",
            magic_dns_suffix="",
            split_dns_domains=("*.corp.internal",),
        )
        is True
    )
    assert (
        is_tailnet_host(
            "evilcorp.internal",
            magic_dns_suffix="",
            split_dns_domains=("corp.internal",),
        )
        is False
    )


def test_audit_post_quantum_flags_devices_below_1_82_0() -> None:
    devices = [
        TailnetDevice("d1", "old-laptop", "100.64.0.10", "1.80.3"),
        TailnetDevice("d2", "edge-box", "100.64.0.11", "1.81.9-t123"),
        TailnetDevice("d3", "modern-mac", "100.64.0.12", "1.82.0"),
        TailnetDevice("d4", "new-server", "100.64.0.13", "1.84.1"),
        TailnetDevice("d5", "unknown-peer", "100.64.0.14", ""),
    ]
    audited = audit_post_quantum(devices)
    by_id = {d.id: d.blocks_post_quantum for d in audited}
    assert by_id == {
        "d1": True,
        "d2": True,
        "d3": False,
        "d4": False,
        "d5": True,
    }


def test_classify_tailscale_error_distinguishes_all_three_categories() -> None:
    assert (
        classify_tailscale_error("Machine authorization required: waiting for admin approval")
        == "pending_admin_approval"
    )
    assert classify_tailscale_error("Node key expired; please reauthenticate") == "auth_failed"
    assert classify_tailscale_error("HTTP 401 unauthorized auth key") == "auth_failed"
    assert (
        classify_tailscale_error("dial tcp controlplane.tailscale.com:443: i/o timeout")
        == "unreachable"
    )


def test_parse_trusted_ca_pem_validates_and_rejects_bad_certs() -> None:
    valid_pem = _make_cert_pem("Acme Corporate Root CA")
    parsed = parse_trusted_ca_pem(valid_pem, now=_NOW)
    assert parsed.subject_cn == "Acme Corporate Root CA"
    assert parsed.issuer_cn == "Acme Corporate Root CA"
    assert len(parsed.sha256_fingerprint.split(":")) == 32
    assert parsed.sha256_fingerprint == parsed.sha256_fingerprint.upper()
    assert parsed.pem.startswith("-----BEGIN CERTIFICATE-----")

    with pytest.raises(ValueError, match="Private keys"):
        parse_trusted_ca_pem(_make_cert_pem("Key Leak CA", include_key=True), now=_NOW)

    with pytest.raises(ValueError, match="expired"):
        parse_trusted_ca_pem(_make_cert_pem("Expired CA", days_before=10, days_after=-1), now=_NOW)

    with pytest.raises(ValueError, match="not yet valid"):
        parse_trusted_ca_pem(_make_cert_pem("Future CA", days_before=-2, days_after=10), now=_NOW)

    with pytest.raises(ValueError, match="Certificate Authority"):
        parse_trusted_ca_pem(_make_cert_pem("Leaf Server", is_ca=False), now=_NOW)

    with pytest.raises(ValueError, match="exactly one"):
        parse_trusted_ca_pem(valid_pem + "\n" + _make_cert_pem("Second CA"), now=_NOW)

    with pytest.raises(ValueError, match="Malformed"):
        parse_trusted_ca_pem(
            "-----BEGIN CERTIFICATE-----\nnot-valid-base64\n-----END CERTIFICATE-----",
            now=_NOW,
        )


def test_write_ca_bundle_writes_and_cleans_up(tmp_path: Path) -> None:
    bundle = tmp_path / "certs" / "trusted_ca_bundle.pem"
    pem1 = _make_cert_pem("CA One")
    pem2 = _make_cert_pem("CA Two")
    written = write_ca_bundle(bundle, [pem1, pem2])
    assert written == bundle
    text = bundle.read_text(encoding="utf-8")
    assert text.count("-----BEGIN CERTIFICATE-----") == 2

    removed = write_ca_bundle(bundle, [])
    assert removed is None
    assert not bundle.exists()


def test_store_multi_account_default_and_ca_max_two_cap(tmp_path: Path) -> None:
    with paths.profile_at(tmp_path):
        conn = db.connect()
        try:
            ts_now = _NOW.timestamp()
            first = store.save_tailscale_account(
                conn,
                store.TailscaleAccountInput(
                    label="Personal Tailnet",
                    magic_dns_suffix="tail1.ts.net",
                    status="connected",
                ),
                now=ts_now,
            )
            assert first.is_default is True

            second = store.save_tailscale_account(
                conn,
                store.TailscaleAccountInput(
                    label="Acme Headscale",
                    control_url="https://headscale.acme.internal",
                    split_dns_domains=("corp.internal",),
                    status="pending_admin_approval",
                ),
                now=ts_now + 10,
            )
            assert second.is_default is False

            promoted = store.set_default_tailscale_account(conn, second.id, now=ts_now + 20)
            assert promoted.is_default is True
            accounts = store.list_tailscale_accounts(conn)
            assert [a.id for a in accounts] == [second.id, first.id]
            assert [a.is_default for a in accounts] == [True, False]

            assert store.remove_tailscale_account(conn, second.id, now=ts_now + 30) is True
            remaining = store.list_tailscale_accounts(conn)
            assert len(remaining) == 1
            assert remaining[0].id == first.id
            assert remaining[0].is_default is True

            # Trusted CA max-2 enforcement and bundle sync
            ca1 = store.add_trusted_ca_cert(
                conn, label="Root 1", pem=_make_cert_pem("Root 1"), now=ts_now
            )
            ca2 = store.add_trusted_ca_cert(
                conn, label="Root 2", pem=_make_cert_pem("Root 2"), now=ts_now + 1
            )
            assert len(store.list_trusted_ca_certs(conn)) == MAX_TRUSTED_CA_CERTS
            assert store.ca_bundle_path().is_file()

            with pytest.raises(ValueError, match="At most 2"):
                store.add_trusted_ca_cert(
                    conn, label="Root 3", pem=_make_cert_pem("Root 3"), now=ts_now + 2
                )

            assert store.remove_trusted_ca_cert(conn, ca1.id) is True
            assert store.ca_bundle_path().is_file()
            assert store.remove_trusted_ca_cert(conn, ca2.id) is True
            assert not store.ca_bundle_path().exists()
        finally:
            conn.close()
