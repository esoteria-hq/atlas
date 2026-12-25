"""A sign-in's return from a provider: the address it comes back to, the routing state it
carries, and the page the user's browser shows; and the admin link, the other path that reaches a
profile without a user token.

The state is `v1.<profile>.<64 hex random>`, followed by `.<port>` for a sign-in coming back
through Esoteria's https page: the gateway reads the profile from it to forward the return, and
that profile accepts it only if it handed out this exact state, once, in the last hour
(docs/adr/2026-10-09-the-gateway-forwards-sign-in-returns.md). An admin link is
`/connect/<profile>.<64 hex random>`, forwarded the same way.
"""

import base64
import hashlib
import html
import os
import re
import secrets
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal
from urllib.parse import urlsplit

from starlette.types import Scope

PATH = "/oauth/callback"
# Where a sign-in through Esoteria's desktop app comes back (`loopback_return`).
LOOPBACK_PATH = "/"
ADMIN_LINK_PREFIX = "/connect/"
_STATE = re.compile(r"v1\.([a-z][a-z0-9-]{0,25})\.[0-9a-f]{64}(?:\.[0-9]{1,5})?")
_ADMIN_LINK = re.compile(r"([a-z][a-z0-9-]{0,25})\.[0-9a-f]{64}")


@dataclass(frozen=True)
class SignInReturn:
    """Where a sign-in comes back: the return address the provider is told, and, where that is
    Esoteria's https page (`through`), the engine's port the page sends the browser on to, which
    the sign-in's state carries."""

    address: str
    port: int | None = None


def public_url(headers: Mapping[str, str]) -> str | None:
    """Where the user's browser, and an app's sign-in server, reach this server: the host and
    scheme a reverse proxy saw (`X-Forwarded-Host`, or `Host` when `X-Forwarded-Proto` or
    `X-Forwarded-Prefix` is present, plus optional `X-Forwarded-Prefix`, the last hop of each;
    https when it names no scheme), else `ATLAS_PUBLIC_URL` if configured. None where no proxy
    names a host (development). `headers` are a request's, their names lowercase."""
    forwarded_host = _last_hop(headers.get("x-forwarded-host"))
    forwarded_proto = _last_hop(headers.get("x-forwarded-proto"))
    prefix = _last_hop(headers.get("x-forwarded-prefix")).rstrip("/")
    host = forwarded_host or (_last_hop(headers.get("host")) if (forwarded_proto or prefix) else "")
    if host:
        if prefix and not prefix.startswith("/"):
            prefix = "/" + prefix
        return f"{forwarded_proto or 'https'}://{host}{prefix}"
    configured = os.environ.get("ATLAS_PUBLIC_URL", "").strip().rstrip("/")
    if configured.startswith(("http://", "https://")) and urlsplit(configured).netloc:
        return configured
    return None


def own_app_return(public_url: str) -> str:
    """Where a sign-in through the user's own app comes back: the engine's address, its loopback
    host written `localhost`, the only http host the vendors take in a return address (Notion,
    HubSpot and Xero refuse `127.0.0.1`); an https address as it is."""
    parts = urlsplit(public_url)
    if parts.hostname not in {"127.0.0.1", "::1", "localhost"}:
        return public_url + PATH
    port = f":{parts.port}" if parts.port else ""
    return f"http://localhost{port}{PATH}"


def needs_relay(public_url: str) -> bool:
    """Whether a browser can't be sent back to `public_url` itself: plain http at another computer,
    which only the app's sign-in relay on the user's own computer can stand in for."""
    parts = urlsplit(public_url)
    return parts.scheme == "http" and parts.hostname not in {"127.0.0.1", "::1", "localhost"}


def loopback_return(public_url: str, loopback: str) -> str:
    """Where a sign-in through Esoteria's desktop app comes back: the engine's port on the
    `loopback` host its vendor takes from a desktop app, with no path, written exactly as Google's
    desktop clients (`http://127.0.0.1:port`) and Microsoft's `http://localhost` registration
    expect it. The browser asks for it at the root (`LOOPBACK_PATH`)."""
    port = urlsplit(public_url).port
    return f"http://{loopback}:{port}" if port else f"http://{loopback}"


def through(public_url: str, address: str) -> SignInReturn:
    """A sign-in coming back through Esoteria's https page at `address`, which sends the browser
    on to the engine's root (`LOOPBACK_PATH`) at the port of `public_url`."""
    return SignInReturn(address, urlsplit(public_url).port)


def _last_hop(value: str | None) -> str:
    return value.split(",")[-1].strip() if value else ""


def mint_state(profile: str, port: int | None = None) -> str:
    """A fresh, unguessable state for a sign-in `profile` starts, carrying the engine's `port`
    for a sign-in that comes back through Esoteria's https page."""
    state = f"v1.{profile}.{secrets.token_hex(32)}"
    return f"{state}.{port}" if port is not None else state


def profile_of(state: str) -> str | None:
    """The profile a well-formed state names, or None."""
    match = _STATE.fullmatch(state)
    return match[1] if match else None


def mint_admin_link(profile: str) -> str:
    """A fresh, unguessable admin link's last part, `<profile>.<random>`, for `profile`."""
    return f"{profile}.{secrets.token_hex(32)}"


def admin_link_of(path: str) -> str | None:
    """The admin link a request path carries (its last part), when it is well formed; else None."""
    return _link_of(path, ADMIN_LINK_PREFIX)


# A share's address (`atlas.api.shares`): `/shared/<profile>.<random>`, as an admin link's is.
SHARE_PREFIX = "/shared/"


def profile_of_share(path: str) -> str | None:
    """The profile a share's address names, when it is well formed; else None."""
    link = _link_of(path, SHARE_PREFIX)
    return profile_of_admin_link(link) if link else None


def is_share(scope: Scope) -> bool:
    """A request for a share's page, which reaches its profile without a token."""
    return (
        scope["type"] == "http"
        and scope["method"] == "GET"
        and scope["path"].startswith(SHARE_PREFIX)
    )


def _link_of(path: str, prefix: str) -> str | None:
    if not path.startswith(prefix):
        return None
    token = path.removeprefix(prefix)
    return token if _ADMIN_LINK.fullmatch(token) else None


def profile_of_admin_link(token: str) -> str | None:
    """The profile a well-formed admin link names, or None."""
    match = _ADMIN_LINK.fullmatch(token)
    return match[1] if match else None


type SignInClient = Literal["desktop", "web", "website"]
DESKTOP_RETURN_HREF = "atlas://connectors"
type PageKind = Literal["connected", "partial", "warning", "error"]


@dataclass(frozen=True)
class Detail:
    """One monospaced key-value fact shown inside an IT admin callout."""

    label: str
    value: str


@dataclass(frozen=True)
class ActionLink:
    """A labeled pill link shown below the page's body (an admin console or approval URL)."""

    label: str
    href: str


# Verbatim dot-globe mark and provider marks (kept inline here because `atlas.sign_in_return` is
# a base leaf module that cannot import `atlas.gateway.brand`).
_ATLAS_MARK = (
    "<svg class='mark' xmlns='http://www.w3.org/2000/svg' viewBox='0 0 1000 1000' aria-hidden"
    "='true'><circle cx='551.08' cy='61.09' r='31.44' fill='#121117'/><circle cx='475.76' cy="
    "'117.83' r='38.15' fill='#121117'/><circle cx='432.77' cy='46.96' r='29.94' fill='#12111"
    "7'/><circle cx='653.44' cy='114.6' r='31.8' fill='#121117'/><circle cx='333.97' cy='131."
    "18' r='38.82' fill='#121117'/><circle cx='578.86' cy='47.6' r='24.37' fill='#121117'/><c"
    "ircle cx='571.81' cy='192.48' r='38.74' fill='#121117'/><circle cx='295.59' cy='89.62' r"
    "='31.44' fill='#121117'/><circle cx='738.03' cy='114.62' r='24.9' fill='#121117'/><circl"
    "e cx='358.52' cy='220.03' r='42.01' fill='#121117'/><circle cx='721.19' cy='220.84' r='3"
    "2.77' fill='#121117'/><circle cx='208.84' cy='175.02' r='36.83' fill='#121117'/><circle "
    "cx='497.59' cy='294.07' r='36.65' fill='#5B2A63'/><circle cx='826.85' cy='210.23' r='24."
    "25' fill='#121117'/><circle cx='230.36' cy='277.39' r='40.99' fill='#121117'/><circle cx"
    "='693.5' cy='367.32' r='45.87' fill='#4D308C'/><circle cx='155.25' cy='195.64' r='30.96'"
    " fill='#121117'/><circle cx='368.26' cy='367.82' r='44.28' fill='#121117'/><circle cx='8"
    "41.55' cy='329.58' r='38.79' fill='#3B32A1'/><circle cx='128.11' cy='308.35' r='38.07' f"
    "ill='#121117'/><circle cx='615.56' cy='452.84' r='48.83' fill='#5B2A63'/><circle cx='230"
    ".59' cy='417.96' r='42.75' fill='#121117'/><circle cx='770.78' cy='465.06' r='51.41' fil"
    "l='#3238C8'/><circle cx='77.34' cy='322.92' r='31.67' fill='#121117'/><circle cx='461.63"
    "' cy='501.73' r='40.8' fill='#5B2A63'/><circle cx='116.51' cy='445.98' r='39.08' fill='#"
    "121117'/><circle cx='696.1' cy='537.46' r='60.46' fill='#2D3CE6'/><circle cx='285.66' cy"
    "='549.3' r='41.55' fill='#121117'/><circle cx='852.46' cy='520.24' r='45.78' fill='#5A1F"
    "22'/><circle cx='51.15' cy='458.57' r='32.35' fill='#121117'/><circle cx='575.76' cy='59"
    "6.12' r='48.02' fill='#5B2A63'/><circle cx='156.08' cy='579.72' r='38.08' fill='#121117'"
    "/><circle cx='751.92' cy='592.02' r='54.79' fill='#3F2F90'/><circle cx='372.81' cy='667."
    "41' r='37.33' fill='#121117'/><circle cx='73.21' cy='594.2' r='32.04' fill='#121117'/><c"
    "ircle cx='652.84' cy='666.12' r='49.21' fill='#2B3DEC'/><circle cx='232.92' cy='703.29' "
    "r='34.98' fill='#121117'/><circle cx='827.13' cy='676.88' r='43.18' fill='#5A1F22'/><cir"
    "cle cx='52.16' cy='601.58' r='24.75' fill='#121117'/><circle cx='474.61' cy='767.55' r='"
    "36.9' fill='#5B2A63'/><circle cx='137.69' cy='722.48' r='29.99' fill='#121117'/><circle "
    "cx='711.57' cy='760.51' r='42.4' fill='#4A2964'/><circle cx='331.15' cy='811.49' r='29.7"
    "2' fill='#121117'/><circle cx='104.12' cy='733.74' r='23.53' fill='#121117'/><circle cx="
    "'235.14' cy='836.09' r='25.72' fill='#121117'/></svg>"
)

_GOOGLE_MARK = (
    "<svg class='provider-mark' viewBox='0 0 48 48' aria-hidden='true'>"
    "<path fill='#EA4335' d='M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 "
    "14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z'/>"
    "<path fill='#4285F4' d='M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 "
    "5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z'/>"
    "<path fill='#FBBC05' d='M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19"
    "C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z'/>"
    "<path fill='#34A853' d='M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 "
    "2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z'/>"
    "</svg>"
)

_MICROSOFT_MARK = (
    "<svg class='provider-mark' viewBox='0 0 21 21' aria-hidden='true'>"
    "<rect x='1' y='1' width='9' height='9' fill='#F25022'/>"
    "<rect x='11' y='1' width='9' height='9' fill='#7FBA00'/>"
    "<rect x='1' y='11' width='9' height='9' fill='#00A4EF'/>"
    "<rect x='11' y='11' width='9' height='9' fill='#FFB900'/>"
    "</svg>"
)

_SLACK_MARK = (
    "<svg class='provider-mark' viewBox='0 0 24 24' fill='none' stroke='currentColor' "
    "stroke-width='1.75' stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'>"
    "<rect x='4' y='10' width='7' height='3' rx='1.5'/>"
    "<rect x='13' y='11' width='7' height='3' rx='1.5'/>"
    "<rect x='10' y='4' width='3' height='7' rx='1.5'/>"
    "<rect x='11' y='13' width='3' height='7' rx='1.5'/>"
    "</svg>"
)

_PROVIDER_MARKS: Mapping[str, str] = {
    "google": _GOOGLE_MARK,
    "microsoft": _MICROSOFT_MARK,
    "slack": _SLACK_MARK,
}

_CHECK_ICON = (
    "<svg class='node-ico' viewBox='0 0 16 16' fill='none' stroke='currentColor' stroke-width='2' "
    "stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'>"
    "<path d='M3.5 8.5 6.5 11.5 12.5 5'/></svg>"
)
_WARN_ICON = (
    "<svg class='node-ico' viewBox='0 0 16 16' fill='none' stroke='currentColor' stroke-width='2' "
    "stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'>"
    "<path d='M8 4.2v4.3'/><path d='M8 11.6h.01'/></svg>"
)
_ERROR_ICON = (
    "<svg class='node-ico' viewBox='0 0 16 16' fill='none' stroke='currentColor' stroke-width='2' "
    "stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'>"
    "<path d='M5 5l6 6M11 5l-6 6'/></svg>"
)


def _safe_href(href: str | None) -> str | None:
    """Allow only `https://`, `http://`, relative `/` targets, or the allowlisted desktop deep link
    (`atlas://connectors`), rejecting control chars and protocol-relative URLs."""
    cleaned = href.strip() if href else ""
    if not cleaned or any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in cleaned):
        return None
    if cleaned == DESKTOP_RETURN_HREF:
        return cleaned
    parsed = urlsplit(cleaned)
    if cleaned.startswith("/"):
        valid_relative = (
            not cleaned.startswith(("//", "/\\"))
            and "\\" not in cleaned
            and not parsed.scheme
            and not parsed.netloc
        )
        return cleaned if valid_relative else None
    return cleaned if parsed.scheme in {"http", "https"} and parsed.netloc else None


def _is_external(href: str) -> bool:
    return urlsplit(href).scheme in {"http", "https"}


def _anchor(label: str, href: str, css_class: str) -> str:
    escaped_href = html.escape(href, quote=True)
    escaped_label = html.escape(label, quote=False)
    if _is_external(href):
        return (
            f"<a class='{css_class}' href='{escaped_href}' target='_blank' "
            f"rel='noopener noreferrer'>{escaped_label}"
            "<span class='ext' aria-hidden='true'>↗</span></a>"
        )
    return f"<a class='{css_class}' href='{escaped_href}'>{escaped_label}</a>"


def _provider_tile(provider: str, provider_name: str) -> str:
    if not provider and not provider_name:
        return ""
    key = provider.strip().lower()
    if key in _PROVIDER_MARKS:
        inner = _PROVIDER_MARKS[key]
    else:
        source = (provider_name or provider).strip()
        letter = next((ch for ch in source if ch.isalnum()), source[:1] or "·").upper()
        escaped = html.escape(letter, quote=False)
        inner = f"<span class='mono-mark' aria-hidden='true'>{escaped}</span>"
    return f"<div class='tile'>{inner}</div>"


def _bridge(kind: PageKind, provider: str, provider_name: str) -> str:
    warn_or_err = kind in ("warning", "error")
    wire_cls = "wire warn" if warn_or_err else "wire"
    if kind == "warning":
        node_cls, icon = "node warn", _WARN_ICON
    elif kind == "error":
        node_cls, icon = "node error", _ERROR_ICON
    else:
        node_cls, icon = "node", _CHECK_ICON
    peer = _provider_tile(provider, provider_name)
    tail = f"<span class='{wire_cls}' aria-hidden='true'></span>{peer}" if peer else ""
    return (
        "<div class='bridge'>"
        f"<div class='tile'>{_ATLAS_MARK}</div>"
        f"<span class='{wire_cls}' aria-hidden='true'></span>"
        f"<div class='{node_cls}' aria-hidden='true'>{icon}</div>"
        f"{tail}"
        "</div>"
    )


def _well(account: str, granted: tuple[str, ...], missing: tuple[str, ...]) -> str:
    rows: list[str] = []
    if account:
        rows.append(
            "<div class='well-row'>"
            "<span class='well-k'>Account</span>"
            f"<span class='well-v'>{html.escape(account, quote=False)}</span>"
            "</div>"
        )
    if granted:
        label = "Allowed" if missing else "Access"
        chips = "".join(
            f"<span class='chip'>{html.escape(item, quote=False)}</span>" for item in granted
        )
        rows.append(
            f"<div class='well-row well-chips'><span class='well-k'>{label}</span>"
            f"<div class='chips'>{chips}</div></div>"
        )
    if missing:
        chips = "".join(
            f"<span class='chip off'>{html.escape(item, quote=False)}</span>" for item in missing
        )
        rows.append(
            "<div class='well-row well-chips'><span class='well-k'>Not granted</span>"
            f"<div class='chips'>{chips}</div></div>"
        )
    return f"<div class='well'>{''.join(rows)}</div>" if rows else ""


def _callout(
    title: str,
    text: str,
    details: tuple[Detail, ...],
    copy_link: str | None,
) -> str:
    parts: list[str] = []
    if title:
        parts.append(f"<div class='callout-t'>{html.escape(title, quote=False)}</div>")
    if text:
        parts.append(f"<p class='callout-p'>{html.escape(text, quote=False)}</p>")
    if details:
        rows = "".join(
            "<div class='mono-row'>"
            f"<dt>{html.escape(item.label, quote=False)}</dt>"
            f"<dd>{html.escape(item.value, quote=False)}</dd>"
            "</div>"
            for item in details
        )
        parts.append(f"<dl class='mono-table'>{rows}</dl>")
    if copy_link:
        escaped_href = html.escape(copy_link, quote=True)
        escaped_display = html.escape(copy_link, quote=False)
        attrs = " target='_blank' rel='noopener noreferrer'" if _is_external(copy_link) else ""
        parts.append(
            "<div class='copy-url'>"
            "<span class='copy-label'>Approval link</span>"
            f"<a class='url-link' href='{escaped_href}'{attrs}>{escaped_display}</a>"
            "</div>"
        )
    return f"<div class='callout'>{''.join(parts)}</div>" if parts else ""


def _actions(action: ActionLink | None, return_href: str | None, legacy_link: str | None) -> str:
    buttons: list[str] = []
    safe_action = _safe_href(action.href) if action is not None else None
    safe_return = _safe_href(return_href)
    if action is not None and safe_action is not None:
        buttons.append(_anchor(action.label, safe_action, "btn btn-primary"))
        if safe_return is not None:
            buttons.append(_anchor("Return to Atlas", safe_return, "btn btn-paper"))
    else:
        if safe_return is not None:
            buttons.append(_anchor("Return to Atlas", safe_return, "btn btn-primary"))
        if legacy_link is not None:
            buttons.append(_anchor("Open link", legacy_link, "btn btn-paper"))
    return f"<div class='actions'>{''.join(buttons)}</div>" if buttons else ""


@dataclass(frozen=True)
class Page:
    """What the user's browser shows when a sign-in comes back, with structured status, account
    access chips, IT admin details and safe links rendered in Brand v6.6."""

    status: int
    heading: str
    text: str
    link: str | None = None
    kind: PageKind | None = field(default=None, kw_only=True)
    eyebrow: str = field(default="", kw_only=True)
    provider: str = field(default="", kw_only=True)
    provider_name: str = field(default="", kw_only=True)
    account: str = field(default="", kw_only=True)
    granted: tuple[str, ...] = field(default=(), kw_only=True)
    missing: tuple[str, ...] = field(default=(), kw_only=True)
    callout_title: str = field(default="", kw_only=True)
    callout_text: str = field(default="", kw_only=True)
    details: tuple[Detail, ...] = field(default=(), kw_only=True)
    action: ActionLink | None = field(default=None, kw_only=True)
    return_href: str | None = field(default=None, kw_only=True)
    hint: str = field(default="", kw_only=True)

    def _effective_kind(self) -> PageKind:
        if self.kind is not None:
            return self.kind
        return "error" if self.status >= 400 else "connected"

    def _title(self, kind: PageKind) -> str:
        if kind in ("connected", "partial") and self.provider_name:
            return f"{self.provider_name} connected · Atlas"
        return f"{self.heading} · Atlas"

    def html(self) -> str:
        kind = self._effective_kind()
        title = html.escape(self._title(kind), quote=False)
        heading = html.escape(self.heading, quote=False)
        text = html.escape(self.text, quote=False)
        eyebrow_cls = "eyebrow warn" if kind in ("warning", "error") else "eyebrow"
        eyebrow = (
            f"<p class='{eyebrow_cls}'>{html.escape(self.eyebrow, quote=False)}</p>"
            if self.eyebrow
            else ""
        )
        safe_link = _safe_href(self.link)
        copy_link = safe_link if (safe_link and self.action is not None) else None
        legacy_link = safe_link if (safe_link and self.action is None) else None
        bridge = _bridge(kind, self.provider, self.provider_name)
        well = _well(self.account, self.granted, self.missing)
        callout = _callout(self.callout_title, self.callout_text, self.details, copy_link)
        actions = _actions(self.action, self.return_href, legacy_link)
        hint = (
            f"<p class='foot-hint'>{html.escape(self.hint, quote=False)}</p>" if self.hint else ""
        )
        return (
            "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
            f"<title>{title}</title>"
            "<meta name='viewport' content='width=device-width, initial-scale=1'>"
            "<meta name='color-scheme' content='light dark'>"
            f"<style>{_STYLE}</style></head>"
            "<body><div class='stage'><main class='sheet'>"
            f"{bridge}"
            f"<div class='head'>{eyebrow}<h1>{heading}</h1><p class='lead'>{text}</p></div>"
            f"{well}{callout}{actions}{hint}"
            "</main>"
            f"<div class='brand-foot' aria-hidden='true'>{_ATLAS_MARK}<span>Atlas</span></div>"
            "</div></body></html>"
        )


def style_source(style: str) -> str:
    """The policy source that lets a browser apply exactly `style`, a page's `<style>`."""
    return f"'sha256-{base64.b64encode(hashlib.sha256(style.encode()).digest()).decode()}'"


_STYLE = (
    ":root{color-scheme:light dark;--paper:#f3f2f4;--paper-2:#ffffff;--paper-3:#edebf0;"
    "--well:#f3f2f4;--ink:#121117;--ink-2:#3f3d46;--ink-3:#65626d;"
    "--hair:rgba(18,17,23,.11);--hair-2:rgba(18,17,23,.065);"
    "--warn:#b4361f;--warn-soft:rgba(180,54,31,.075);--warn-line:rgba(180,54,31,.22);"
    "--glow-1:rgba(45,60,230,.065);--glow-2:rgba(91,42,99,.06);--dot:rgba(18,17,23,.075);"
    "--sheet-sh:0 0 0 1px var(--hair-2),0 1px 2px rgba(18,17,23,.04),"
    "0 18px 44px -24px rgba(18,17,23,.22);"
    "--tile-sh:inset 0 1px 0 rgba(255,255,255,.85),0 0 0 1px var(--hair),"
    "0 2px 6px -2px rgba(18,17,23,.08);"
    "--btn-ink-bg:#121117;--btn-ink-fg:#ffffff;"
    "--btn-ink-sh:inset 0 1px 0 rgba(255,255,255,.16),inset 0 -1px 0 rgba(0,0,0,.16),"
    "0 1px 2px rgba(18,17,23,.2),0 4px 10px -4px rgba(18,17,23,.24);"
    "--btn-ink-sh-h:inset 0 1px 0 rgba(255,255,255,.22),inset 0 -1px 0 rgba(0,0,0,.14),"
    "0 2px 4px rgba(18,17,23,.18),0 8px 18px -8px rgba(18,17,23,.34);"
    "--btn-paper-sh:inset 0 1px 0 #ffffff,inset 0 -1px 0 rgba(18,17,23,.04),"
    "0 0 0 1px rgba(18,17,23,.14),0 1px 2px rgba(18,17,23,.07),0 3px 8px -4px rgba(18,17,23,.1);"
    "--btn-paper-sh-h:inset 0 1px 0 #ffffff,inset 0 -1px 0 rgba(18,17,23,.04),"
    "0 0 0 1px rgba(18,17,23,.2),0 2px 3px rgba(18,17,23,.08),0 8px 16px -8px rgba(18,17,23,.18)}"
    "@media (prefers-color-scheme:dark){"
    ":root{--paper:#09090d;--paper-2:#121117;--paper-3:#272531;--well:#0e0e13;"
    "--ink:#edebf0;--ink-2:#c9c6d0;--ink-3:#a4a1ad;"
    "--hair:rgba(237,235,240,.13);--hair-2:rgba(237,235,240,.08);"
    "--warn:#ff5a44;--warn-soft:rgba(255,90,68,.12);--warn-line:rgba(255,90,68,.28);"
    "--glow-1:rgba(45,60,230,.16);--glow-2:rgba(169,112,182,.13);--dot:rgba(237,235,240,.065);"
    "--sheet-sh:0 0 0 1px var(--hair),0 24px 60px -24px rgba(0,0,0,.65);"
    "--tile-sh:inset 0 1px 0 rgba(255,255,255,.07),0 0 0 1px var(--hair),"
    "0 4px 12px -4px rgba(0,0,0,.45);"
    "--btn-ink-bg:#edebf0;--btn-ink-fg:#121117;"
    "--btn-ink-sh:inset 0 1px 0 rgba(255,255,255,.45),inset 0 -1px 0 rgba(0,0,0,.18),"
    "0 1px 2px rgba(0,0,0,.4),0 4px 12px -4px rgba(0,0,0,.5);"
    "--btn-ink-sh-h:inset 0 1px 0 rgba(255,255,255,.55),inset 0 -1px 0 rgba(0,0,0,.14),"
    "0 2px 4px rgba(0,0,0,.4),0 8px 18px -6px rgba(0,0,0,.6);"
    "--btn-paper-sh:inset 0 1px 0 rgba(255,255,255,.06),0 0 0 1px rgba(237,235,240,.16),"
    "0 1px 2px rgba(0,0,0,.35);"
    "--btn-paper-sh-h:inset 0 1px 0 rgba(255,255,255,.1),0 0 0 1px rgba(237,235,240,.26),"
    "0 4px 12px -4px rgba(0,0,0,.5)}"
    ".mark circle[fill='#121117']{fill:#edebf0}}"
    "body{margin:0;min-height:100vh;background:var(--paper);color:var(--ink);"
    "font:15px/1.55 'Hanken Grotesk',system-ui,-apple-system,'Segoe UI',sans-serif;"
    "-webkit-font-smoothing:antialiased;text-rendering:optimizeLegibility}"
    ".stage{min-height:100vh;box-sizing:border-box;display:flex;flex-direction:column;"
    "align-items:center;justify-content:center;gap:14px;padding:24px 16px 20px;"
    "background-image:radial-gradient(640px 420px at 18% 12%,var(--glow-1),transparent 62%),"
    "radial-gradient(560px 420px at 84% 88%,var(--glow-2),transparent 64%),"
    "radial-gradient(var(--dot) 1px,transparent 1px);"
    "background-size:100% 100%,100% 100%,22px 22px}"
    ".sheet{width:min(410px,calc(100vw - 32px));box-sizing:border-box;padding:24px 24px 20px;"
    "border-radius:20px;background:var(--paper-2);box-shadow:var(--sheet-sh);"
    "overflow-wrap:anywhere}"
    ".bridge{display:flex;align-items:center;justify-content:center;margin:0 0 18px}"
    ".tile{width:52px;height:52px;border-radius:14px;background:var(--paper);"
    "box-shadow:var(--tile-sh);display:grid;place-items:center;flex:none}"
    ".tile .mark{width:28px;height:28px}"
    ".tile .provider-mark{width:24px;height:24px;color:var(--ink)}"
    ".mono-mark{font-size:20px;font-weight:600;letter-spacing:-.03em;color:var(--ink);line-height:1}"
    ".wire{width:28px;height:0;border-top:1.5px solid var(--hair);flex:none}"
    ".wire.warn{border-top-style:dashed;border-top-color:var(--warn-line)}"
    ".node{width:26px;height:26px;border-radius:999px;display:grid;place-items:center;flex:none;"
    "background:var(--paper-3);color:var(--ink);"
    "box-shadow:0 0 0 1px var(--hair),0 1px 2px rgba(18,17,23,.06)}"
    ".node.warn,.node.error{background:var(--warn-soft);color:var(--warn);"
    "box-shadow:0 0 0 1px var(--warn-line)}"
    ".node-ico{width:14px;height:14px}"
    ".head{text-align:center}"
    ".eyebrow{margin:0 0 6px;font-size:11px;font-weight:600;letter-spacing:.07em;"
    "text-transform:uppercase;color:var(--ink-3)}"
    ".eyebrow.warn{color:var(--warn)}"
    "h1{margin:0 0 8px;font-size:26px;line-height:1.15;font-weight:500;letter-spacing:-.028em;"
    "color:var(--ink);text-wrap:balance}"
    ".lead{margin:0;font-size:14.5px;line-height:1.55;color:var(--ink-2)}"
    ".well{margin-top:20px;padding:14px 15px;border-radius:13px;background:var(--well);"
    "box-shadow:inset 0 0 0 1px var(--hair-2);display:grid;gap:10px}"
    ".well-row{display:flex;align-items:baseline;justify-content:space-between;gap:12px}"
    ".well-row.well-chips{flex-direction:column;align-items:stretch;gap:7px}"
    ".well-row+.well-row{border-top:1px solid var(--hair-2);padding-top:10px}"
    ".well-k{font-size:11.5px;font-weight:500;color:var(--ink-3);flex:none}"
    ".well-v{font-size:13.5px;font-weight:500;color:var(--ink);text-align:right;min-width:0;"
    "overflow-wrap:anywhere}"
    ".chips{display:flex;flex-wrap:wrap;gap:6px}"
    ".chip{display:inline-flex;align-items:center;padding:3px 9px;border-radius:999px;"
    "font-size:12px;font-weight:500;line-height:1.35;background:var(--paper-2);color:var(--ink);"
    "box-shadow:0 0 0 1px var(--hair)}"
    ".chip.off{background:var(--warn-soft);color:var(--warn);box-shadow:0 0 0 1px var(--warn-line)}"
    ".callout{margin-top:14px;padding:12px 14px;border-radius:13px;background:var(--warn-soft);"
    "box-shadow:inset 0 0 0 1px var(--warn-line);display:grid;gap:8px}"
    ".callout-t{font-size:13px;font-weight:600;color:var(--warn);letter-spacing:-.01em}"
    ".callout-p{margin:0;font-size:13px;line-height:1.5;color:var(--ink-2)}"
    ".mono-table{margin:2px 0 0;display:grid;gap:6px;padding-top:8px;"
    "border-top:1px solid var(--warn-line)}"
    ".mono-row{display:flex;align-items:baseline;justify-content:space-between;gap:12px;"
    "font-size:12px}"
    ".mono-row dt{color:var(--ink-3);font-weight:500;flex:none}"
    ".mono-row dd{margin:0;color:var(--ink);"
    "font-family:ui-monospace,SFMono-Regular,Menlo,Monaco,Consolas,monospace;"
    "font-size:11.5px;text-align:right;min-width:0;overflow-wrap:anywhere;user-select:all}"
    ".copy-url{margin-top:2px;padding-top:8px;border-top:1px solid var(--warn-line);"
    "display:grid;gap:4px}"
    ".copy-label{font-size:11px;font-weight:600;letter-spacing:.04em;text-transform:uppercase;"
    "color:var(--ink-3)}"
    ".url-link{font-family:ui-monospace,SFMono-Regular,Menlo,Monaco,Consolas,monospace;"
    "font-size:11.5px;line-height:1.45;color:var(--ink-2);text-decoration:none;"
    "overflow-wrap:anywhere;user-select:all}"
    ".url-link:hover{color:var(--ink);text-decoration:underline}"
    ".actions{margin-top:16px;display:grid;gap:8px}"
    ".btn{display:inline-flex;align-items:center;justify-content:center;gap:6px;min-height:40px;"
    "padding:0 18px;border-radius:999px;font-size:14px;font-weight:500;letter-spacing:-.005em;"
    "text-decoration:none;box-sizing:border-box;width:100%;"
    "transition:transform .12s cubic-bezier(.2,.7,.2,1),"
    "box-shadow .24s cubic-bezier(.22,1,.36,1),opacity .16s}"
    ".btn:focus-visible{outline:2px solid var(--ink);outline-offset:2px}"
    ".btn:active{transform:translateY(1px)}"
    ".btn-primary{background:var(--btn-ink-bg);color:var(--btn-ink-fg);box-shadow:var(--btn-ink-sh)}"
    ".btn-primary:hover{box-shadow:var(--btn-ink-sh-h);opacity:.94}"
    ".btn-paper{background:var(--paper-2);color:var(--ink);box-shadow:var(--btn-paper-sh)}"
    ".btn-paper:hover{box-shadow:var(--btn-paper-sh-h)}"
    ".ext{font-size:13px;opacity:.75}"
    ".foot-hint{margin:14px 0 0;text-align:center;font-size:12.5px;color:var(--ink-3)}"
    ".brand-foot{display:inline-flex;align-items:center;gap:7px;font-size:13px;font-weight:500;"
    "letter-spacing:-.01em;color:var(--ink-3);opacity:.82}"
    ".brand-foot .mark{width:18px;height:18px}"
    "@media (prefers-reduced-motion:reduce){.btn{transition:none}}"
)

PAGE_STYLE = _STYLE

LOCKED_DOWN_PAGE_HEADERS = {
    "Content-Security-Policy": "; ".join(
        (
            "default-src 'none'",
            f"style-src {style_source(_STYLE)}",
            "form-action 'none'",
            "base-uri 'none'",
            "frame-ancestors 'none'",
        )
    ),
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}

EXPIRED = Page(
    400,
    "Sign-in link expired",
    "This link expired or was already used. Start again from Atlas.",
    kind="error",
    eyebrow="Not connected",
    hint="You can close this tab.",
)
# A no on a page that sends back no state (OpenRouter's), where nothing says whose sign-in it was.
DECLINED = Page(
    200,
    "Not connected",
    "You said no, so nothing was connected. You can connect from Atlas any time.",
    kind="error",
    eyebrow="Not connected",
    hint="You can close this tab.",
)
APPROVED = Page(
    200,
    "Approved",
    "Atlas is approved for your company. Your colleague can connect from Atlas now.",
    kind="connected",
    eyebrow="Company approval",
    return_href="",
    hint="You can close this tab.",
)
NOT_APPROVED = Page(
    200,
    "Not approved",
    "Atlas isn't approved for your company, so your colleague can't connect it yet.",
    kind="warning",
    eyebrow="Company approval",
    return_href="",
    hint="You can close this tab.",
)
