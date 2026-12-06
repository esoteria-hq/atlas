"""What an address says on its own, and words as the Rolodex compares them."""

import re

from publicsuffixlist import PublicSuffixList

_ROBOT_MAILBOX = re.compile(
    r"^(no[-_.]?reply|do[-_.]?not[-_.]?reply|mailer[-_.]?daemon|postmaster|bounces?"
    r"|notifications?|newsletters?|alerts?|invoices?|billing|receipts?|statements?)([-+_.].*)?$"
)
_NO_REPLY = re.compile(r"(^|[-+_.])(no[-_.]?reply|do[-_.]?not[-_.]?reply)([-+_.]|$)")
_NOTICE_DOMAIN = re.compile(r"^(updates?|notifications?|notify|alerts?|news(letters?)?)\.")
_SENDING_SUBDOMAINS = frozenset(
    {"mail", "email", "e", "em", "info", "app", "send", "mailer", "marketing", "mg", "go", "hello"}
)
_SHARED_MAILBOX = frozenset(
    {
        "team",
        "hello",
        "hi",
        "hey",
        "info",
        "news",
        "contact",
        "support",
        "help",
        "marketing",
        "updates",
        "product",
        "community",
        "welcome",
        "account",
        "accounts",
        "security",
    }
)

FREE_MAIL = frozenset(
    {
        "gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.uk", "yahoo.co.in", "yahoo.fr",
        "yahoo.de", "ymail.com", "rocketmail.com", "outlook.com", "hotmail.com", "hotmail.co.uk",
        "hotmail.fr", "live.com", "msn.com", "icloud.com", "me.com", "mac.com", "aol.com",
        "proton.me", "protonmail.com", "pm.me", "gmx.com", "gmx.de", "gmx.net", "web.de",
        "fastmail.com", "hey.com", "zoho.com", "zohomail.com", "mail.com", "yandex.com",
        "yandex.ru", "mail.ru", "qq.com", "163.com", "126.com", "tutanota.com", "hushmail.com",
        "comcast.net", "att.net", "verizon.net", "sbcglobal.net",
    }
)  # fmt: skip

_PUBLIC_SUFFIXES = PublicSuffixList(accept_unknown=True, only_icann=True)


_ADDRESS = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")


def is_address(text: str) -> bool:
    return bool(_ADDRESS.fullmatch(text.strip()))


def robot_address(address: str) -> bool:
    """Whether only a robot sends from the address, whatever its mail says."""
    mailbox, _, domain = address.strip().lower().partition("@")
    sending = _subdomain(domain)
    return bool(
        _ROBOT_MAILBOX.match(mailbox)
        or _NO_REPLY.search(mailbox)
        or (sending and _NOTICE_DOMAIN.match(domain))
        or (mailbox in _SHARED_MAILBOX and sending and domain.split(".")[0] in _SENDING_SUBDOMAINS)
    )


def _subdomain(domain: str) -> bool:
    domain = domain.rstrip(".")
    registrable = _registrable(domain)
    return registrable is not None and domain != registrable


def _registrable(domain: str) -> str | None:
    domain = domain.strip().lower().rstrip(".")
    labels = domain.split(".")
    if len(labels) < 2 or not all(labels):
        return None
    return _PUBLIC_SUFFIXES.privatesuffix(domain)


def company_domain(address: str) -> str | None:
    """The registrable domain a company is known by from an email address (eng.acme.com is
    acme.com); None for free mail and an address without one."""
    registrable = _registrable(address.rpartition("@")[2])
    return None if registrable is None or registrable in FREE_MAIL else registrable


def company_name(domain: str) -> str:
    own = domain.split(".")[0]
    return own[:1].upper() + own[1:]


def folded(text: str) -> str:
    return " ".join(text.split()).casefold()


def quote_shows(field: str, value: str, quote: str) -> bool:
    """Whether the quote holds the value it is offered for: a phone's digits, else its words
    (whitespace and case folded)."""
    if field == "phone":
        digits = re.sub(r"\D", "", value)
        return bool(digits) and digits in re.sub(r"\D", "", quote)
    return folded(value) in folded(quote)
