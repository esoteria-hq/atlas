"""What a sign-in email holds for the sign-in that sent it: the site's domain, whether an address
is the site's, whether the receiving mailbox verified the site sent it, and the one-time code or
the sign-in link in a message, picked out by fixed patterns. Nothing else in the message is read,
so no words in it can ask for anything; anything ambiguous answers None, and the user is asked
instead (docs/specs/2026-10-29-cloud-computer.md, Sign-in order)."""

import ipaddress
import re
from dataclasses import dataclass
from email.utils import parseaddr
from urllib.parse import urlsplit

from publicsuffixlist import PublicSuffixList

from atlas.store.rolodex_rules import FREE_MAIL
from atlas.web_origins import web_origin

_SUFFIXES = PublicSuffixList(accept_unknown=True, only_icann=False)

# Words that put a number beside them in a code's place; "sign in" and "login" are left out, as
# a footer's "Sign in" sits beside its year.
_CODE_WORDS = re.compile(
    r"\b(?:code|passcode|otp|one[- ]time|verification|verify|security code|2fa"
    r"|two[- ]factor|pin)\b",
    re.IGNORECASE,
)
# Digits alone (4 to 8, or two groups of three), not part of a time, an amount, a date, a phone
# number or an address.
_DIGITS = re.compile(r"(?<![\w$€£.,:/+#-])(\d{3}[ -]\d{3}|\d{4,8})(?![\w%]|[.,:/-]\w)")
# Capital letters and digits mixed (6 to 10), as some sites send.
_MIXED = re.compile(r"(?<![\w-])(?=[A-Z0-9]*\d)(?=[A-Z0-9]*[A-Z])([A-Z0-9]{6,10})(?![\w-])")
# A year beside a code word is more likely the year than a code.
_YEAR = re.compile(r"(?:19|20)\d\d")

_ADDRESS = re.compile(r"https://[^\s<>\"'()\[\]]+", re.IGNORECASE)
_SIGN_IN_PATH = re.compile(
    r"sign[-_]?in|log[-_]?in|magic|verif|confirm|auth|token|session|otp", re.IGNORECASE
)
_NOT_SIGN_IN = re.compile(
    r"unsubscribe|privacy|terms|help|support|settings|preferences|legal", re.IGNORECASE
)


@dataclass(frozen=True)
class SignInLink:
    """The one sign-in link a message holds, on the site's domain (`address`), or why none."""

    address: str | None
    # A link that would sign in sits on another website, so it is never opened.
    elsewhere: bool = False


def site_domain(origin: str) -> str | None:
    """The page's registrable domain under the bundled Public Suffix List, including private
    hosting suffixes. None for an invalid origin, IP, shared suffix or free-mail provider."""
    host = urlsplit(web_origin(origin)).hostname or ""
    if not host:
        return None
    try:
        ipaddress.ip_address(host)
    except ValueError:
        domain = _SUFFIXES.privatesuffix(host)
        return None if domain in FREE_MAIL else domain
    return None


def on_site(host: str, domain: str) -> bool:
    """Whether `host` is the site's `domain` or one of its subdomains."""
    host = host.lower().rstrip(".")
    return host == domain or host.endswith(f".{domain}")


def from_site(sender: str, domain: str) -> bool:
    """Whether a message's From header is an address on the site's `domain`."""
    address = parseaddr(sender)[1]
    return "@" in address and on_site(address.rpartition("@")[2], domain)


# One method's verdict in an Authentication-Results header ("dkim=pass (...) header.d=acme.com"),
# up to the next method.
_VERDICT = re.compile(r"\b(dkim|dmarc)\s*=\s*(\w+)([^;]*)", re.IGNORECASE)
_PROPERTY = re.compile(r"\bheader\.(d|i|from)\s*=\s*([^\s;()]+)", re.IGNORECASE)


def authenticated(results: str, domain: str) -> bool:
    """Whether the receiving mailbox's Authentication-Results (its topmost header) say the site's
    `domain` sent the message: a DKIM signature that passed for the domain or a subdomain
    (`header.d`, or `header.i`'s host), or DMARC that passed for a From on it. A From header alone
    can say anything; "" (no results) is no proof."""
    for method, verdict, said in _VERDICT.findall(results):
        if verdict.lower() != "pass":
            continue
        named = {key.lower(): value for key, value in _PROPERTY.findall(said)}
        hosts = (
            [named.get("d", ""), named.get("i", "").rpartition("@")[2]]
            if method.lower() == "dkim"
            else [named.get("from", "")]
        )
        if any(host and on_site(host, domain) for host in hosts):
            return True
    return False


def sender_address(sender: str) -> str:
    return parseaddr(sender)[1].lower()


def one_time_code(subject: str, text: str) -> str | None:
    """The one code the message gives beside a code word (on its line or the next line with
    words), separators taken out; None when it gives none, or more than one."""
    lines = [line.strip() for line in [subject, *text.splitlines()] if line.strip()]
    found: set[str] = set()
    for number, line in enumerate(lines):
        if not _CODE_WORDS.search(line):
            continue
        for near in lines[number : number + 2]:
            found |= _codes(near)
    return found.pop() if len(found) == 1 else None


def _codes(line: str) -> set[str]:
    digits = {re.sub(r"[ -]", "", each) for each in _DIGITS.findall(line)}
    return {each for each in digits if not _YEAR.fullmatch(each)} | set(_MIXED.findall(line))


def sign_in_link(text: str, html: str, domain: str) -> SignInLink:
    """The one link in the message that reads as signing in (by its path), on the site's
    `domain` over https; `elsewhere` when the only such links go to another website."""
    hrefs = re.findall(r"href=[\"'](https://[^\"']+)", html, re.IGNORECASE)
    links = {_trimmed(each) for each in [*_ADDRESS.findall(text), *hrefs]}
    signing_in = [each for each in links if _signs_in(each)]
    here = {each for each in signing_in if on_site(urlsplit(each).hostname or "", domain)}
    if len(here) == 1:
        return SignInLink(here.pop())
    return SignInLink(None, elsewhere=not here and bool(signing_in))


def _signs_in(address: str) -> bool:
    parts = urlsplit(address)
    words = f"{parts.path}?{parts.query}"
    return bool(_SIGN_IN_PATH.search(words)) and not _NOT_SIGN_IN.search(parts.path)


def _trimmed(address: str) -> str:
    return address.replace("&amp;", "&").rstrip(".,;:!?")
