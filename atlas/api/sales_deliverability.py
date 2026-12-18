"""Non-blocking, cached DNS TXT deliverability checks (SPF, DKIM, DMARC) for sending domains.

Runs with a tight timeout and graceful `not_checked` fallback so offline or sandboxed environments
never slow down `sales.campaigns_health`.
"""

from __future__ import annotations

import asyncio
import shutil
from dataclasses import dataclass

from atlas.api.contracts.sales import DnsCheckState

_CACHE_TTL_SECONDS = 3600.0
_LOOKUP_TIMEOUT_SECONDS = 1.5
_COMMON_DKIM_SELECTORS = ("google", "selector1", "selector2", "default", "s1", "k1")


@dataclass(frozen=True)
class DomainDnsResult:
    domain: str
    spf: DnsCheckState
    dkim: DnsCheckState
    dmarc: DnsCheckState
    checked_at: float


_CACHE: dict[str, DomainDnsResult] = {}


def clear_cache() -> None:
    """Clear the in-process DNS deliverability cache (for tests)."""
    _CACHE.clear()


def domain_of_address(address: str) -> str | None:
    """Extract normalized domain from an email address; None when invalid."""
    cleaned = address.strip().lower()
    if "@" not in cleaned:
        return None
    _, _, domain = cleaned.rpartition("@")
    domain = domain.strip().strip(".")
    if not domain or "." not in domain or any(ch.isspace() for ch in domain):
        return None
    return domain


async def _query_txt_records(hostname: str) -> list[str] | None:
    """Return TXT record strings for `hostname`, or None when lookup is unavailable/timed out."""
    dig = shutil.which("dig")
    if dig is None:
        return None
    try:
        proc = await asyncio.create_subprocess_exec(
            dig,
            "+short",
            "+time=1",
            "+tries=1",
            "TXT",
            hostname,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=_LOOKUP_TIMEOUT_SECONDS)
    except (OSError, TimeoutError):
        return None
    if proc.returncode != 0:
        return None
    lines: list[str] = []
    for raw in stdout.decode("utf-8", errors="ignore").splitlines():
        cleaned = raw.strip().replace('" "', "").strip('"')
        if cleaned:
            lines.append(cleaned)
    return lines


async def check_domain_dns(domain: str, *, now: float) -> DomainDnsResult:
    """Check SPF, DMARC, and common DKIM selectors for `domain` with caching and short timeout."""
    stamp = now
    normalized = domain.strip().lower().strip(".")
    cached = _CACHE.get(normalized)
    if cached is not None and (stamp - cached.checked_at) < _CACHE_TTL_SECONDS:
        return cached

    if shutil.which("dig") is None:
        result = DomainDnsResult(
            domain=normalized,
            spf="not_checked",
            dkim="not_checked",
            dmarc="not_checked",
            checked_at=stamp,
        )
        _CACHE[normalized] = result
        return result

    root_txt, dmarc_txt = await asyncio.gather(
        _query_txt_records(normalized),
        _query_txt_records(f"_dmarc.{normalized}"),
    )
    spf: DnsCheckState
    if root_txt is None:
        spf = "not_checked"
    elif any("v=spf1" in entry.lower() for entry in root_txt):
        spf = "pass"
    else:
        spf = "missing"

    dmarc: DnsCheckState
    if dmarc_txt is None:
        dmarc = "not_checked"
    elif any("v=dmarc1" in entry.lower() for entry in dmarc_txt):
        dmarc = "pass"
    else:
        dmarc = "missing"

    dkim: DnsCheckState = "not_checked"
    if root_txt is not None:
        selector_results = await asyncio.gather(
            *(
                _query_txt_records(f"{sel}._domainkey.{normalized}")
                for sel in _COMMON_DKIM_SELECTORS
            )
        )
        if any(
            records
            and any("v=dkim1" in entry.lower() or "p=" in entry.lower() for entry in records)
            for records in selector_results
        ):
            dkim = "pass"
        elif any(records is not None for records in selector_results):
            dkim = "missing"

    result = DomainDnsResult(
        domain=normalized,
        spf=spf,
        dkim=dkim,
        dmarc=dmarc,
        checked_at=stamp,
    )
    _CACHE[normalized] = result
    return result
