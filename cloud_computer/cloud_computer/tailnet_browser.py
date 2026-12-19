"""Pure helper for RAM-only Tailscale private-network Chrome launches with Trusted Private CAs."""

from __future__ import annotations

import os
import re
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

DEFAULT_TAILNET_RESOLVER = "100.100.100.100"
_DEV_SHM = Path("/dev/shm")
_SAFE_SLUG_RE = re.compile(r"[^a-zA-Z0-9._-]+")
_SAFE_HOST_RE = re.compile(r"^[a-zA-Z0-9._:-]+$")
_DOMAIN_RE = re.compile(
    r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*$"
)
_CA_ENV_KEYS = (
    "SSL_CERT_FILE",
    "NODE_EXTRA_CA_CERTS",
    "CURL_CA_BUNDLE",
    "REQUESTS_CA_BUNDLE",
)


@dataclass(frozen=True)
class TailnetBrowserConfig:
    """Inputs for launching an ephemeral RAM-only Chrome instance on a Tailscale tailnet."""

    session_id: str
    magic_dns_suffix: str = ""
    split_dns_domains: tuple[str, ...] = ()
    resolver_host: str = DEFAULT_TAILNET_RESOLVER
    ca_bundle_path: Path | None = None
    ram_root: Path | None = None


@dataclass(frozen=True)
class TailnetBrowserLaunch:
    """Computed RAM-only Chrome launch arguments, process environment, and ephemeral profile dir."""

    args: tuple[str, ...]
    env: dict[str, str]
    user_data_dir: Path


def _sanitize_session_slug(session_id: str) -> str:
    cleaned = _SAFE_SLUG_RE.sub("-", session_id.strip()).strip(".-")
    if not cleaned:
        raise ValueError("Tailnet browser session_id must contain at least one safe character.")
    return cleaned[:64]


def resolve_ram_profile_dir(session_id: str, *, ram_root: Path | None = None) -> Path:
    """Return an ephemeral RAM-backed Chrome `--user-data-dir` path under `/dev/shm` or tmpfs."""
    slug = _sanitize_session_slug(session_id)
    if ram_root is not None:
        base = ram_root
    elif _DEV_SHM.is_dir() and os.access(_DEV_SHM, os.W_OK | os.X_OK):
        base = _DEV_SHM
    else:
        base = Path(tempfile.gettempdir())
    return base / f"atlas-tailnet-{slug}"


def _clean_domain(raw: str) -> str:
    cleaned = raw.strip().lstrip("*").strip(".").lower()
    if not cleaned or not _DOMAIN_RE.match(cleaned):
        raise ValueError(f"Invalid tailnet DNS domain: {raw!r}")
    return cleaned


def _clean_resolver(raw: str) -> str:
    cleaned = raw.strip()
    if not cleaned or not _SAFE_HOST_RE.match(cleaned):
        raise ValueError(f"Invalid tailnet resolver target: {raw!r}")
    return cleaned


def build_host_resolver_rules(
    *,
    magic_dns_suffix: str = "",
    split_dns_domains: Sequence[str] = (),
    resolver_host: str = DEFAULT_TAILNET_RESOLVER,
) -> str:
    """Build Chrome `--host-resolver-rules` mapping `.ts.net`, MagicDNS, and split-DNS domains."""
    target = _clean_resolver(resolver_host)
    patterns: list[str] = ["*.ts.net"]
    if magic_dns_suffix.strip():
        suffix = _clean_domain(magic_dns_suffix)
        wildcard = f"*.{suffix}"
        if wildcard not in patterns:
            patterns.append(wildcard)
    for raw_domain in split_dns_domains:
        if not raw_domain.strip():
            continue
        domain = _clean_domain(raw_domain)
        for pattern in (domain, f"*.{domain}"):
            if pattern not in patterns:
                patterns.append(pattern)
    return ", ".join(f"MAP {pattern} {target}" for pattern in patterns)


def build_ca_env(
    ca_bundle_path: Path | None,
    *,
    base_env: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Inject Trusted Private CA bundle environment variables for Chrome, curl, and Node."""
    env = dict(base_env) if base_env is not None else {}
    if ca_bundle_path is None:
        return env
    rendered = str(ca_bundle_path)
    if not rendered.strip() or any(ch in rendered for ch in ("\n", "\r", "\x00")):
        raise ValueError("Invalid CA bundle path.")
    for key in _CA_ENV_KEYS:
        env[key] = rendered
    return env


def build_tailnet_chrome_launch(
    config: TailnetBrowserConfig,
    *,
    base_env: Mapping[str, str] | None = None,
) -> TailnetBrowserLaunch:
    """Build RAM-only `--incognito` Chrome flags and CA-aware environment for tailnet browsing."""
    user_data_dir = resolve_ram_profile_dir(config.session_id, ram_root=config.ram_root)
    resolver_rules = build_host_resolver_rules(
        magic_dns_suffix=config.magic_dns_suffix,
        split_dns_domains=config.split_dns_domains,
        resolver_host=config.resolver_host,
    )
    args = (
        "--incognito",
        f"--user-data-dir={user_data_dir}",
        "--disk-cache-size=0",
        "--media-cache-size=0",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-sync",
        f"--host-resolver-rules={resolver_rules}",
    )
    env = build_ca_env(config.ca_bundle_path, base_env=base_env)
    return TailnetBrowserLaunch(args=args, env=env, user_data_dir=user_data_dir)
