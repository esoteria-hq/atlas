"""Pre-turn app and URL discovery hints injected into Chat Task notes without changing the
frozen prompt."""

import re
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit

from atlas import app_sites, apps, config
from atlas import hosted_mcp_catalog as hosted
from atlas.store import connect_cards, connections, custom_mcp
from atlas.tools.registry import ToolContext, connectable

MAX_HINTS = 3

_URL_RE = re.compile(
    r"(?:https?://[^\s<>\"')\]}]+|(?<![@\w.-])(?:[a-z0-9-]+\.)+[a-z]{2,}(?:/[^\s<>\"')\]}]*)?)",
    re.IGNORECASE,
)

# Common English words that appear in connector names/IDs; require Title Case or a domain match.
_CASE_SENSITIVE_NAMES = frozenset(
    {
        "adapter",
        "adaption",
        "allo",
        "bird",
        "buffer",
        "cello",
        "clarify",
        "clay",
        "clerk",
        "close",
        "copper",
        "craft",
        "descript",
        "envoy",
        "executor",
        "extend",
        "falconer",
        "folk",
        "framer",
        "gong",
        "google",
        "guru",
        "harmonic",
        "hex",
        "jam",
        "kit",
        "knock",
        "link",
        "mainframe",
        "mem",
        "meticulous",
        "modem",
        "monday",
        "mural",
        "orthogonal",
        "outreach",
        "plain",
        "profound",
        "railway",
        "ramp",
        "readme",
        "refero",
        "render",
        "resend",
        "restream",
        "riverside",
        "runway",
        "sanity",
        "streak",
        "wonder",
        "workable",
        "x",
    }
)

_SKIP_SINGLE_WORDS = frozenset({"monday", "x"})

_NATIVE_ALIASES: dict[str, str] = {
    "gmail": "google",
    "gcal": "google",
    "google calendar": "google",
    "google drive": "google",
    "google docs": "google",
    "google sheets": "google",
    "google slides": "google",
    "google meet": "google",
    "outlook": "microsoft",
    "o365": "microsoft",
    "office 365": "microsoft",
    "microsoft 365": "microsoft",
    "microsoft teams": "microsoft",
    "onedrive": "microsoft",
    "sharepoint": "microsoft",
    "jira": "atlassian",
    "confluence": "atlassian",
    "twitter": "x",
    "qbo": "quickbooks",
    "quickbooks online": "quickbooks",
    "monday.com": "monday",
    "apollo.io": "apollo",
    "youtube": "youtube",
    "zoho crm": "zoho_crm",
    "zoho books": "zoho_books",
    "zoho desk": "zoho_desk",
}

_PRESET_EXTRA_DOMAINS: dict[str, str] = {
    "sentry.io": "sentry",
    "supabase.co": "supabase",
    "grafana.net": "grafana",
}

_STRIP_HOST_PREFIXES = ("mcp.", "docs.", "api.", "app.", "charts.", "remote.")
_SHARED_PLATFORM_SUFFIXES = frozenset(
    {
        "fly.dev",
        "github.io",
        "gitlab.io",
        "herokuapp.com",
        "netlify.app",
        "onrender.com",
        "pages.dev",
        "railway.app",
        "run.app",
        "vercel.app",
        "workers.dev",
    }
)


type _Kind = Literal["native", "preset"]
type _Target = tuple[_Kind, str]


@dataclass(frozen=True)
class _ServiceMatch:
    pos: int
    kind: _Kind
    key: str


@dataclass(frozen=True)
class _Matcher:
    url_hosts: dict[str, _Target]
    ci_pattern: re.Pattern[str]
    cs_pattern: re.Pattern[str]
    ci_targets: dict[str, _Target]
    cs_targets: dict[str, _Target]


def _register_term(
    ci_targets: dict[str, _Target],
    cs_targets: dict[str, _Target],
    term: str,
    target: _Target,
    *,
    force_ci: bool = False,
) -> None:
    cleaned = " ".join(term.strip().split())
    if not cleaned:
        return
    low = cleaned.casefold()
    if not force_ci and low in _SKIP_SINGLE_WORDS:
        return
    if not force_ci and low in _CASE_SENSITIVE_NAMES:
        if len(cleaned) > 1 and cleaned != low:
            cs_targets.setdefault(cleaned, target)
        return
    ci_targets.setdefault(low, target)


def _add_native_terms(ci_targets: dict[str, _Target], cs_targets: dict[str, _Target]) -> None:
    for provider, label in connections.PROVIDER_NAMES.items():
        if provider == "custom_mcp":
            continue
        target: _Target = ("native", provider)
        _register_term(ci_targets, cs_targets, label, target)
        _register_term(ci_targets, cs_targets, provider.replace("_", " "), target)
    for alias, provider in _NATIVE_ALIASES.items():
        if provider in connections.PROVIDER_NAMES:
            _register_term(ci_targets, cs_targets, alias, ("native", provider), force_ci=True)


def _add_preset_terms(
    url_hosts: dict[str, _Target],
    ci_targets: dict[str, _Target],
    cs_targets: dict[str, _Target],
) -> None:
    for preset in hosted.presets():
        if preset.id in connections.PROVIDER_NAMES:
            continue
        target: _Target = ("preset", preset.id)
        _register_term(ci_targets, cs_targets, preset.name, target)
        if "-" not in preset.id:
            _register_term(ci_targets, cs_targets, preset.id, target)
        host = (urlsplit(preset.url).hostname or "").casefold().removesuffix(".")
        if host:
            url_hosts.setdefault(host, target)
            bare = _bare_domain(host)
            if bare and bare != host:
                url_hosts.setdefault(bare, target)
    for extra_host, preset_id in _PRESET_EXTRA_DOMAINS.items():
        url_hosts.setdefault(extra_host, ("preset", preset_id))


@lru_cache(maxsize=1)
def _matcher() -> _Matcher:
    url_hosts: dict[str, _Target] = {}
    ci_targets: dict[str, _Target] = {}
    cs_targets: dict[str, _Target] = {}
    _add_native_terms(ci_targets, cs_targets)
    _add_preset_terms(url_hosts, ci_targets, cs_targets)
    return _Matcher(
        url_hosts=url_hosts,
        ci_pattern=_compile_words(ci_targets.keys(), flags=re.IGNORECASE),
        cs_pattern=_compile_words(cs_targets.keys(), flags=0),
        ci_targets=ci_targets,
        cs_targets=cs_targets,
    )


def _compile_words(terms: Iterable[str], *, flags: int) -> re.Pattern[str]:
    ordered = sorted((t for t in terms if t), key=len, reverse=True)
    if not ordered:
        return re.compile(r"(?!x)x")
    body = "|".join(re.escape(term) for term in ordered)
    return re.compile(rf"(?<![\w.-])(?:{body})(?:'s|’s)?(?![\w.-])", flags)


def _bare_domain(host: str) -> str:
    bare = host
    for prefix in _STRIP_HOST_PREFIXES:
        if bare.startswith(prefix):
            bare = bare[len(prefix) :]
            break
    if bare.count(".") < 1 or any(
        bare == s or bare.endswith(f".{s}") for s in _SHARED_PLATFORM_SUFFIXES
    ):
        return ""
    return bare


def _url_target(token: str, matcher: _Matcher) -> _Target | None:
    cleaned = token.rstrip(".,;:!?)'\"]")
    if not cleaned:
        return None
    try:
        if native := app_sites.app_of(cleaned):
            return ("native", native)
        if preset := hosted.at(cleaned):
            return ("preset", preset.id)
        host = app_sites.host_of(cleaned)
    except ValueError:
        host = None
    if host is not None:
        return next(
            (
                target
                for site, target in matcher.url_hosts.items()
                if host == site or host.endswith(f".{site}")
            ),
            None,
        )
    return None


def _scan_matches(text: str) -> list[_Target]:
    matcher = _matcher()
    found = [
        _ServiceMatch(match.start(), candidate[0], candidate[1])
        for match in _URL_RE.finditer(text)
        if (candidate := _url_target(match.group(0), matcher)) is not None
    ]
    for match in matcher.ci_pattern.finditer(text):
        word = re.sub(r"(?:'s|’s)$", "", match.group(0), flags=re.IGNORECASE).casefold()
        if target := matcher.ci_targets.get(word):
            found.append(_ServiceMatch(match.start(), target[0], target[1]))
    for match in matcher.cs_pattern.finditer(text):
        word = re.sub(r"(?:'s|’s)$", "", match.group(0))
        if target := matcher.cs_targets.get(word):
            found.append(_ServiceMatch(match.start(), target[0], target[1]))
    found.sort(key=lambda item: item.pos)
    return list(dict.fromkeys((item.kind, item.key) for item in found))


def _native_offered(context: ToolContext | None, provider: str) -> bool:
    if (
        provider not in connections.PROVIDER_NAMES
        or provider == "custom_mcp"
        or apps.switched_off(provider) is not None
        or not config.finance_switched_on(provider)
    ):
        return False
    return context is None or connectable(context, provider) is not False


def _native_hint(
    provider: str,
    *,
    existing: list[connections.Connection],
    waiting: list[connect_cards.ConnectCard],
    context: ToolContext | None,
) -> str | None:
    if not _native_offered(context, provider):
        return None
    if any(card.connector == provider for card in waiting):
        return None
    matching = [each for each in existing if each.provider == provider]
    if any(each.state == "connected" for each in matching):
        return None
    name = connections.PROVIDER_NAMES.get(provider, provider)
    if any(each.state == "needs_reconnect" for each in matching):
        return (
            f"- {name} (`{provider}`) needs sign-in again if the request needs it: "
            f"call AskToConnect(connector={provider!r})."
        )
    return (
        f"- {name} (`{provider}`) can be connected here if the request needs it: "
        f"call AskToConnect(connector={provider!r})."
    )


def _preset_hint(
    preset_id: str,
    *,
    presets_by_id: dict[str, hosted.HostedPreset],
    saved_mcp: list[custom_mcp.SavedMcp],
    waiting: list[connect_cards.ConnectCard],
) -> str | None:
    preset = presets_by_id.get(preset_id)
    if preset is None or not hosted.enabled(preset):
        return None
    matching = [
        saved
        for saved in saved_mcp
        if saved.preset_id == preset.id or saved.url == preset.url or hosted.at(saved.url) == preset
    ]
    if any(saved.state == "connected" for saved in matching):
        return None
    matching_ids = {saved.id for saved in matching}
    if any(
        card.connector == "custom_mcp"
        and (
            (bool(card.server_url) and hosted.at(card.server_url) == preset)
            or (card.connection_id is not None and card.connection_id in matching_ids)
        )
        for card in waiting
    ):
        return None
    if any(saved.state == "needs_reconnect" for saved in matching):
        return (
            f"- {preset.name} (`{preset.id}`, hosted MCP) needs sign-in again if the request needs "
            f"it: call AskToConnect(connector={preset.id!r})."
        )
    return (
        f"- {preset.name} (`{preset.id}`, hosted MCP) can be connected here if the request needs "
        f"it: call AskToConnect(connector={preset.id!r})."
    )


def hints(
    database: sqlite3.Connection,
    *,
    session_id: str,
    text: str,
    context: ToolContext | None = None,
) -> str:
    """Up to `MAX_HINTS` concise lines naming offered unconnected or needs-reconnect connectors
    mentioned by URL, name, or alias in `text`; empty when none apply."""
    if not text.strip():
        return ""
    candidates = _scan_matches(text)
    if not candidates:
        return ""
    existing = connections.list_connections(database)
    saved_mcp = custom_mcp.listing(database)
    waiting = [
        card for card in connect_cards.of_session(database, session_id) if card.state == "waiting"
    ]
    presets_by_id = {preset.id: preset for preset in hosted.presets()}
    lines: list[str] = []
    for kind, key in candidates:
        if len(lines) >= MAX_HINTS:
            break
        line = (
            _native_hint(key, existing=existing, waiting=waiting, context=context)
            if kind == "native"
            else _preset_hint(
                key, presets_by_id=presets_by_id, saved_mcp=saved_mcp, waiting=waiting
            )
        )
        if line is not None:
            lines.append(line)
    return "\n".join(lines)
