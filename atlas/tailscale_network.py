"""Tailscale enterprise multi-account rules, post-quantum audit, and Trusted Private CA parsing.

Pure leaf module importing only Python stdlib and `cryptography`.
"""

from __future__ import annotations

import ipaddress
import os
import re
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.x509.oid import NameOID

DEFAULT_CONTROL_URL = "https://controlplane.tailscale.com"
POST_QUANTUM_MIN_VERSION = (1, 82, 0)
MAX_TRUSTED_CA_CERTS = 2

type TailscaleStatus = Literal[
    "disconnected",
    "connecting",
    "connected",
    "pending_admin_approval",
    "auth_failed",
    "unreachable",
]
type TailscaleErrorKind = Literal["pending_admin_approval", "auth_failed", "unreachable"]

_CGNAT_NETWORK = ipaddress.IPv4Network("100.64.0.0/10")
_TAILSCALE_ULA_NETWORK = ipaddress.IPv6Network("fd7a:115c:a1e0::/48")
_NAT64_NETWORK = ipaddress.IPv6Network("64:ff9b::/96")
_SINGLE_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_HOSTNAME_RE = re.compile(
    r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*$"
)
_SEMVER_RE = re.compile(r"^v?(\d+)\.(\d+)(?:\.(\d+))?")
_CERT_BEGIN = "-----BEGIN CERTIFICATE-----"
_PRIVATE_KEY_MARKER = "PRIVATE KEY"

_ADMIN_APPROVAL_NEEDLES = (
    "admin approval",
    "pending approval",
    "needs approval",
    "waiting for approval",
    "approve this device",
    "machine authorization",
    "unauthorized machine",
    "node needs approval",
    "needs machine approval",
)
_AUTH_FAILED_NEEDLES = (
    "auth failed",
    "authentication",
    "auth key",
    "key expired",
    "node key",
    "expired",
    "reauthenticate",
    "login required",
    "logged out",
    "invalid key",
    "unauthorized",
    "401",
    "403",
    "token",
)


@dataclass(frozen=True)
class TailnetDevice:
    """One peer device observed on a Tailscale tailnet."""

    id: str
    hostname: str
    tailscale_ip: str
    tailscale_version: str
    online: bool = True
    blocks_post_quantum: bool = False


@dataclass(frozen=True)
class ParsedCaCert:
    """Validated public X.509 Certificate Authority parsed from PEM text."""

    subject_cn: str
    issuer_cn: str
    sha256_fingerprint: str
    not_before: str
    not_after: str
    pem: str


def _is_disallowed_control_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address):
        if ip in _NAT64_NETWORK:
            return _is_disallowed_control_ip(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF))
        if ip.ipv4_mapped is not None:
            return _is_disallowed_control_ip(ip.ipv4_mapped)
        carried = ip.sixtofour or (ip.teredo[1] if ip.teredo else None)
        if carried is not None and _is_disallowed_control_ip(carried):
            return True
    return (
        ip.is_loopback or ip.is_unspecified or ip.is_link_local or ip.is_multicast or ip.is_reserved
    )


def _reject_control_host(host: str) -> None:
    """Reject loopback, unspecified, link-local, reserved, and malformed control server hosts."""
    if not host or any(ch.isspace() for ch in host):
        raise ValueError("Control server URL must include a valid host.")
    if host == "localhost" or host.endswith(".localhost"):
        raise ValueError("Control server URL cannot target localhost.")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        if not _HOSTNAME_RE.match(host):
            raise ValueError(f"Control server host is invalid: {host!r}") from None
        return
    if _is_disallowed_control_ip(ip):
        raise ValueError("Control server URL cannot target loopback or link-local addresses.")


def validate_control_url(raw: str) -> str:
    """Validate and normalize an HTTPS Tailscale / Headscale control plane URL."""
    cleaned = raw.strip()
    if not cleaned:
        raise ValueError("Control server URL is required.")
    parsed = urlsplit(cleaned)
    if parsed.scheme.lower() != "https":
        raise ValueError("Control server URL must use https://.")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("Control server URL must not include credentials.")
    if parsed.query or parsed.fragment:
        raise ValueError("Control server URL must not include a query or fragment.")
    host = (parsed.hostname or "").lower().rstrip(".")
    _reject_control_host(host)
    port = parsed.port
    formatted_host = f"[{host}]" if ":" in host else host
    netloc = f"{formatted_host}:{port}" if port is not None else formatted_host
    path = parsed.path.rstrip("/")
    return f"https://{netloc}{path}"


def normalize_dns_suffix(raw: str) -> str:
    """Normalize a MagicDNS suffix to lowercase with no leading or trailing dots."""
    cleaned = raw.strip().strip(".").lower()
    if cleaned and not _HOSTNAME_RE.match(cleaned):
        raise ValueError(f"Invalid MagicDNS suffix: {raw!r}")
    return cleaned


def normalize_split_dns_domains(domains: Sequence[str]) -> tuple[str, ...]:
    """Normalize, validate, and deduplicate split-DNS domains."""
    seen: set[str] = set()
    normalized: list[str] = []
    for raw in domains:
        cleaned = raw.strip().lstrip("*").strip(".").lower()
        if not cleaned:
            continue
        if not _HOSTNAME_RE.match(cleaned):
            raise ValueError(f"Invalid split-DNS domain: {raw!r}")
        if cleaned not in seen:
            seen.add(cleaned)
            normalized.append(cleaned)
    return tuple(normalized)


def _is_tailnet_ip(host: str) -> bool | None:
    """Return True/False if `host` is an IP literal, or None if it is a hostname."""
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return None
    if isinstance(ip, ipaddress.IPv4Address):
        return ip in _CGNAT_NETWORK
    return ip in _TAILSCALE_ULA_NETWORK


def _matches_magic_dns(cleaned: str, magic_dns_suffix: str) -> bool:
    suffix = magic_dns_suffix.strip().strip(".").lower()
    if not suffix:
        return False
    if cleaned.endswith(f".{suffix}"):
        return True
    return "." not in cleaned and cleaned != "localhost" and bool(_SINGLE_LABEL_RE.match(cleaned))


def _matches_split_dns(cleaned: str, split_dns_domains: tuple[str, ...]) -> bool:
    for domain in split_dns_domains:
        normalized = domain.strip().lstrip("*").strip(".").lower()
        if normalized and (cleaned == normalized or cleaned.endswith(f".{normalized}")):
            return True
    return False


def is_tailnet_host(
    host: str,
    *,
    magic_dns_suffix: str,
    split_dns_domains: tuple[str, ...],
) -> bool:
    """Return True if `host` routes over the tailnet (CGNAT, `.ts.net`, MagicDNS, split-DNS)."""
    cleaned = host.strip().strip("[]").rstrip(".").lower()
    if not cleaned:
        return False
    ip_match = _is_tailnet_ip(cleaned)
    if ip_match is not None:
        return ip_match
    return (
        cleaned.endswith(".ts.net")
        or _matches_magic_dns(cleaned, magic_dns_suffix)
        or _matches_split_dns(cleaned, split_dns_domains)
    )


def _parse_tailscale_version(raw: str) -> tuple[int, int, int] | None:
    """Parse the major.minor.patch prefix from a Tailscale client version string."""
    match = _SEMVER_RE.match(raw.strip())
    if not match:
        return None
    return (int(match.group(1)), int(match.group(2)), int(match.group(3) or 0))


def audit_post_quantum(devices: list[TailnetDevice]) -> list[TailnetDevice]:
    """Flag devices running Tailscale `< 1.82.0` (or unknown version) that block PQ encryption."""
    audited: list[TailnetDevice] = []
    for device in devices:
        parsed = _parse_tailscale_version(device.tailscale_version)
        blocks_pq = parsed is None or parsed < POST_QUANTUM_MIN_VERSION
        audited.append(replace(device, blocks_post_quantum=blocks_pq))
    return audited


def classify_tailscale_error(message: str) -> TailscaleErrorKind:
    """Classify a Tailscale error into admin approval wait, auth/key failure, or unreachable."""
    lowered = message.strip().lower()
    if any(needle in lowered for needle in _ADMIN_APPROVAL_NEEDLES):
        return "pending_admin_approval"
    if any(needle in lowered for needle in _AUTH_FAILED_NEEDLES):
        return "auth_failed"
    return "unreachable"


def _common_name(name: x509.Name) -> str:
    """Extract the Common Name, falling back to Organization or RFC4514 string."""
    for oid in (NameOID.COMMON_NAME, NameOID.ORGANIZATION_NAME):
        attrs = name.get_attributes_for_oid(oid)
        if attrs:
            value = str(attrs[0].value).strip()
            if value:
                return value
    return name.rfc4514_string() or "Unknown"


def _assert_is_ca(cert: x509.Certificate) -> None:
    """Require BasicConstraints with `ca=True` so leaf/server certs cannot be trusted as CAs."""
    try:
        constraints = cert.extensions.get_extension_for_class(x509.BasicConstraints).value
    except x509.ExtensionNotFound as error:
        raise ValueError(
            "Certificate is not a CA (missing BasicConstraints CA=true extension)."
        ) from error
    if not constraints.ca:
        raise ValueError("Certificate is not a Certificate Authority (CA=false).")


def parse_trusted_ca_pem(pem_text: str, *, now: datetime | None = None) -> ParsedCaCert:
    """Parse and validate a single public X.509 CA certificate in PEM format."""
    cleaned = pem_text.strip()
    if not cleaned:
        raise ValueError("CA certificate PEM is required.")
    if _PRIVATE_KEY_MARKER in cleaned.upper():
        raise ValueError("Private keys are not allowed; provide only the public CA certificate.")
    if cleaned.count(_CERT_BEGIN) != 1:
        raise ValueError("Provide exactly one PEM-encoded X.509 CA certificate.")
    try:
        cert = x509.load_pem_x509_certificate(cleaned.encode("utf-8"))
    except ValueError as error:
        raise ValueError(f"Malformed X.509 PEM certificate: {error}") from error
    _assert_is_ca(cert)
    reference = (
        now.astimezone(UTC) if now is not None else datetime.now(UTC)  # noqa: TID251 - default wall-clock expiry check when caller omits clock
    )
    if cert.not_valid_after_utc <= reference:
        raise ValueError("CA certificate is expired.")
    if cert.not_valid_before_utc > reference:
        raise ValueError("CA certificate is not yet valid.")
    digest = cert.fingerprint(hashes.SHA256())
    fingerprint = ":".join(f"{byte:02X}" for byte in digest)
    normalized_pem = cert.public_bytes(serialization.Encoding.PEM).decode("ascii")
    return ParsedCaCert(
        subject_cn=_common_name(cert.subject),
        issuer_cn=_common_name(cert.issuer),
        sha256_fingerprint=fingerprint,
        not_before=cert.not_valid_before_utc.isoformat(),
        not_after=cert.not_valid_after_utc.isoformat(),
        pem=normalized_pem,
    )


def write_ca_bundle(bundle_path: Path, pems: Sequence[str]) -> Path | None:
    """Write a combined PEM bundle atomically, or remove it when no trusted CAs remain."""
    normalized = [pem.strip() for pem in pems if pem.strip()]
    if not normalized:
        bundle_path.unlink(missing_ok=True)
        return None
    bundle_path.parent.mkdir(parents=True, exist_ok=True)
    content = "\n".join(normalized) + "\n"
    fd, tmp_name = tempfile.mkstemp(dir=bundle_path.parent, prefix=".ca-bundle-", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        tmp_path.chmod(0o644)
        os.replace(tmp_path, bundle_path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise
    return bundle_path
