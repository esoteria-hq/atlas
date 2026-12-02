"""A web address's origin (scheme, host, and a port other than the scheme's own), the one way the
Vault's sites, the Secure Form's page, a login card's site and the page in front are compared. A
host is written as a browser's address bar holds it: an international name in punycode as a
browser encodes it (UTS 46, non-transitional: münchen.de is xn--mnchen-3ya.de, faß.de is
xn--fa-hia.de, never fass.de), an IPv6 address in brackets. Origins match exactly, so a
subdomain, another port or the other scheme is another site. A leaf, so the Vault's and the Secure
Form's models (`vault_entries`, `secure_form_fields`), the store and the tools share it."""

import ipaddress
import re
from urllib.parse import SplitResult, quote, urlsplit

import idna

_NAME = re.compile(r"[a-z0-9-]+(?:\.[a-z0-9-]+)*")
# The longest address `web_address` gives, in characters.
ADDRESS_LONGEST = 2000
# What a path keeps as written: the characters RFC 3986 allows in it, and percent escapes.
_PATH_KEEPS = "/:@!$&'()*+,;=-._~%"


def web_origin(address: str) -> str:
    """`address`'s origin; "" for one that isn't an http(s) address with a plain host (no user
    name in it, no space or control character anywhere). A path, query or fragment is dropped."""
    parts = _split(address)
    if parts is None:
        return ""
    host = _host(parts.hostname or "")
    if not host:
        return ""
    default = {"http": 80, "https": 443}[parts.scheme]
    port = parts.port
    return f"{parts.scheme}://{host}" + (f":{port}" if port not in (None, default) else "")


def web_address(address: str) -> str:
    """`address` as a page's plain address: its origin and path only (the query and fragment
    dropped, anything outside a path's characters percent-escaped), at most `ADDRESS_LONGEST`
    characters. "" when it has no `web_origin` or would run longer."""
    origin = web_origin(address)
    parts = _split(address)
    if not origin or parts is None:
        return ""
    plain = origin + quote(parts.path or "/", safe=_PATH_KEEPS)
    return plain if len(plain) <= ADDRESS_LONGEST else ""


def site_origin(address: str) -> str:
    """The origin of a site as the user writes it ("acme.com", "https://app.acme.com/login"): one
    written without a scheme is https. "" when it names none."""
    written = address.strip()
    return web_origin(written if not written or "://" in written else f"https://{written}")


def _split(address: str) -> SplitResult | None:
    """`address`'s parts, for an http(s) address without a user name, space or control character
    (which `urlsplit` would quietly drop, joining what was around it); None otherwise."""
    written = address.strip()
    if any(character.isspace() or not character.isprintable() for character in written):
        return None
    try:
        parts = urlsplit(written)
        _ = parts.port
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or parts.username is not None:
        return None
    return parts


def _host(hostname: str) -> str:
    """`hostname` as an origin writes it, or "" for one that is neither a name nor an IP address
    (an IPv6 zone included, which no website has)."""
    if ":" in hostname:
        try:
            return f"[{ipaddress.IPv6Address(hostname).compressed}]" if "%" not in hostname else ""
        except ValueError:
            return ""
    try:
        name = ascii_host(hostname)
    except idna.IDNAError:
        return ""
    return name if _NAME.fullmatch(name) else ""


def ascii_host(hostname: str) -> str:
    """`hostname` in the ASCII form a browser writes it (UTS 46, non-transitional), "" for "".
    Raises `idna.IDNAError`, a ValueError, for a name no browser could reach."""
    # Python's own "idna" codec is IDNA 2003, which turns faß.de into fass.de, another site.
    return idna.encode(hostname, uts46=True, transitional=False).decode("ascii") if hostname else ""
