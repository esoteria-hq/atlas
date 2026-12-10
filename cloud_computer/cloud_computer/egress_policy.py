"""Default-deny egress policy and host-held credential models for terminal commands."""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal
from urllib.parse import unquote

from cloud_computer import command_secrets
from cloud_computer.public_address import IPAddress, is_public

DEFAULT_ALLOWED_HOSTS: frozenset[str] = frozenset(
    {
        "pypi.org",
        "files.pythonhosted.org",
        "registry.npmjs.org",
        "github.com",
        "api.github.com",
        "objects.githubusercontent.com",
        "raw.githubusercontent.com",
    }
)
DEFAULT_ALLOWED_PORTS: frozenset[int] = frozenset({80, 443})
PROXY_TOKEN_HEADER = "X-Atlas-Proxy-Token"

_ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,127}$")
HEADER_NAME_PATTERN = re.compile(r"^[A-Za-z0-9!#$%&'*+.^_`|~-]{1,128}$")
_HOST_LABEL = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")
_PACKAGE_SOURCE_LINE = re.compile(r"^\^([A-Za-z0-9_\\.-]+)\$$")
_PROXIES = frozenset({"http_proxy", "https_proxy", "no_proxy", "pip_index_url"})
HOP_HEADERS = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-connection",
        "proxy-authorization",
        "te",
        "trailer",
        "upgrade",
    }
)
_FORBIDDEN_INJECT_HEADERS = HOP_HEADERS | frozenset(
    {"host", "content-length", "transfer-encoding", "x-atlas-proxy-token"}
)


def load_package_sources(path: Path | None = None) -> frozenset[str]:
    """Read exact hostnames from an `infra/cloud-computer/package-sources` filter file."""
    target = path or (
        Path(__file__).resolve().parents[2] / "infra" / "cloud-computer" / "package-sources"
    )
    if not target.is_file():
        return frozenset()
    hosts: set[str] = set()
    for raw in target.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = _PACKAGE_SOURCE_LINE.fullmatch(line)
        if match:
            candidate = match.group(1).replace(r"\.", ".").lower()
            if _is_valid_host_literal_or_name(candidate):
                hosts.add(candidate)
    return frozenset(hosts)


def default_allowed_hosts(package_sources: Path | None = None) -> frozenset[str]:
    """Baseline allowed domains: `DEFAULT_ALLOWED_HOSTS` unioned with `package-sources`."""
    return DEFAULT_ALLOWED_HOSTS | load_package_sources(package_sources)


def normalize_host_pattern(pattern: str) -> str:
    """Validate and normalize an allowlist rule: exact host, `.suffix`, or `*.suffix`."""
    raw = pattern.strip().lower()
    if not raw or any(ch in raw for ch in ("\r", "\n", "\0", " ", "\t", "/", "@")):
        raise ValueError(f"Invalid egress host rule: {pattern!r}")
    if raw.startswith("*."):
        suffix = raw[2:].rstrip(".")
        if not suffix or "*" in suffix or not _is_valid_hostname(suffix):
            raise ValueError(f"Invalid wildcard egress host rule: {pattern!r}")
        return f".{suffix}"
    if raw.startswith("."):
        suffix = raw[1:].rstrip(".")
        if not suffix or "*" in suffix or not _is_valid_hostname(suffix):
            raise ValueError(f"Invalid suffix egress host rule: {pattern!r}")
        return f".{suffix}"
    if "*" in raw:
        raise ValueError(f"Wildcard is only allowed as a leading '*.': {pattern!r}")
    host = raw.strip("[]").rstrip(".")
    if not _is_valid_host_literal_or_name(host):
        raise ValueError(f"Invalid egress host rule: {pattern!r}")
    return host


def normalize_target_host(host: str) -> str:
    return host.strip("[]").rstrip(".").lower()


def _is_valid_hostname(host: str) -> bool:
    if not host or len(host) > 253 or host.startswith(".") or host.endswith("."):
        return False
    labels = host.split(".")
    return all(_HOST_LABEL.fullmatch(label) is not None for label in labels)


def _is_valid_host_literal_or_name(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return _is_valid_hostname(host)
    else:
        return True


def _check_no_ctl(value: str, label: str) -> None:
    if any(ch in value for ch in ("\r", "\n", "\0")):
        raise ValueError(f"{label} must not contain CR, LF, or NUL.")


def _validate_credential_name(name: str) -> None:
    if not _ENV_NAME.fullmatch(name):
        raise ValueError(f"{name!r} is not a valid environment variable name.")
    if (
        name in command_secrets.RESERVED
        or name.startswith(command_secrets.RESERVED_PREFIXES)
        or name.lower() in _PROXIES
        or "CURSOR_SANDBOX" in name.upper()
    ):
        raise ValueError(f"{name} is reserved by the cloud computer.")


def _validate_credential_host(host: str) -> None:
    _check_no_ctl(host, "Credential host")
    cleaned_host = normalize_target_host(host)
    if "*" in host or not _is_valid_host_literal_or_name(cleaned_host):
        raise ValueError(f"Invalid credential host: {host!r}")


def _validate_credential_secret(name: str, secret_value: str) -> None:
    if not secret_value:
        raise ValueError(f"{name} secret_value must not be empty.")
    _check_no_ctl(secret_value, f"{name} secret_value")
    if len(secret_value.encode("utf-8")) > command_secrets.MOST_VALUE:
        raise ValueError(f"{name} secret_value exceeds maximum size.")


def _validate_credential_header(header_name: str, header_prefix: str) -> None:
    _check_no_ctl(header_name, "header_name")
    if not HEADER_NAME_PATTERN.fullmatch(header_name):
        raise ValueError(f"Invalid header_name: {header_name!r}")
    if header_name.lower() in _FORBIDDEN_INJECT_HEADERS:
        raise ValueError(f"Header {header_name!r} cannot be injected by a credential.")
    _check_no_ctl(header_prefix, "header_prefix")
    if len(header_prefix) > 128:
        raise ValueError("header_prefix is too long.")


def _validate_credential_endpoint(scheme: str, port: int | None, path_prefix: str) -> None:
    if scheme not in ("http", "https"):
        raise ValueError(f"Unsupported credential scheme: {scheme!r}")
    if port is not None and (isinstance(port, bool) or not 1 <= port <= 65535):
        raise ValueError(f"Invalid credential port: {port!r}")
    _check_no_ctl(path_prefix, "path_prefix")
    if not path_prefix.startswith("/") or any(ch in path_prefix for ch in ("?", "#")):
        raise ValueError(f"Invalid path_prefix: {path_prefix!r}")
    if ".." in path_prefix.split("/"):
        raise ValueError(f"path_prefix must not contain '..': {path_prefix!r}")


@dataclass(frozen=True, slots=True)
class EgressPolicy:
    """Default-deny network egress policy enforced outside the sandbox."""

    allowed_hosts: frozenset[str] = DEFAULT_ALLOWED_HOSTS
    allowed_ports: frozenset[int] = DEFAULT_ALLOWED_PORTS
    block_private_ips: bool = True
    allow_loopback_upstream: bool = False
    _normalized_hosts: frozenset[str] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        normalized = frozenset(normalize_host_pattern(rule) for rule in self.allowed_hosts)
        for port in self.allowed_ports:
            if isinstance(port, bool) or not 1 <= port <= 65535:
                raise ValueError(f"Invalid egress port: {port!r}")
        object.__setattr__(self, "_normalized_hosts", normalized)

    def allows_host(self, host: str) -> bool:
        """Whether `host` matches an exact or leading-dot wildcard entry in `allowed_hosts`."""
        candidate = normalize_target_host(host)
        if not candidate or not _is_valid_host_literal_or_name(candidate):
            return False
        if candidate in self._normalized_hosts:
            return True
        return any(
            rule.startswith(".") and candidate.endswith(rule) and len(candidate) > len(rule)
            for rule in self._normalized_hosts
        )

    def allows_port(self, port: int) -> bool:
        return port in self.allowed_ports

    def allows_address(self, address: IPAddress) -> bool:
        """Whether connecting to resolved IP `address` is permitted under SSRF rules."""
        if not self.block_private_ips:
            return True
        if self.allow_loopback_upstream and address.is_loopback:
            return True
        return is_public(address)

    def with_hosts(self, extra: Iterable[str]) -> EgressPolicy:
        return EgressPolicy(
            allowed_hosts=self.allowed_hosts | frozenset(extra),
            allowed_ports=self.allowed_ports,
            block_private_ips=self.block_private_ips,
            allow_loopback_upstream=self.allow_loopback_upstream,
        )

    def with_ports(self, extra: Iterable[int]) -> EgressPolicy:
        return EgressPolicy(
            allowed_hosts=self.allowed_hosts,
            allowed_ports=self.allowed_ports | frozenset(extra),
            block_private_ips=self.block_private_ips,
            allow_loopback_upstream=self.allow_loopback_upstream,
        )


@dataclass(frozen=True, slots=True)
class ProxyCredential:
    """A host-held credential injected by `EgressProxy` for one exact upstream target."""

    name: str
    host: str
    secret_value: str = field(repr=False)
    header_name: str = "Authorization"
    header_prefix: str = "Bearer "
    scheme: Literal["http", "https"] = "https"
    port: int | None = None
    path_prefix: str = "/"

    def __post_init__(self) -> None:
        _validate_credential_name(self.name)
        _validate_credential_host(self.host)
        _validate_credential_secret(self.name, self.secret_value)
        _validate_credential_header(self.header_name, self.header_prefix)
        _validate_credential_endpoint(self.scheme, self.port, self.path_prefix)

    @property
    def normalized_host(self) -> str:
        return normalize_target_host(self.host)

    @property
    def effective_port(self) -> int:
        return self.port if self.port is not None else (443 if self.scheme == "https" else 80)

    def host_header(self) -> str:
        default_port = 443 if self.scheme == "https" else 80
        host = f"[{self.normalized_host}]" if ":" in self.normalized_host else self.normalized_host
        return host if self.effective_port == default_port else f"{host}:{self.effective_port}"

    def matches_path(self, raw_path: str) -> bool:
        """Whether `raw_path` (which may carry a query string) stays within `path_prefix`."""
        path_only, _, _ = raw_path.partition("?")
        if not path_only.startswith("/") or any(ch in raw_path for ch in ("\r", "\n", "\0")):
            return False
        decoded = unquote(path_only)
        if any(ch in decoded for ch in ("\r", "\n", "\0", "\\")) or ".." in decoded.split("/"):
            return False
        if self.path_prefix == "/":
            return True
        if self.path_prefix.endswith("/"):
            return decoded.startswith(self.path_prefix)
        return decoded == self.path_prefix or decoded.startswith(f"{self.path_prefix}/")
