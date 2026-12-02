"""What an address says on its own: whether it is one, whether a robot sends from it, the company
domain it belongs to (none for free mail), the company's name from it, and a header's name as
first and last; and words as the Rolodex compares them, case and spacing aside (a subject, Re:
and Fwd: aside too)."""

import re

from publicsuffixlist import PublicSuffixList

# The mailbox names robots send from (no-reply@, mailer-daemon@, notifications@, invoices@ and
# the like), with any suffix after a separator (noreply-calendly@, bounces+1234@).
_ROBOT_MAILBOX = re.compile(
    r"^(no[-_.]?reply|do[-_.]?not[-_.]?reply|mailer[-_.]?daemon|postmaster|bounces?"
    r"|notifications?|newsletters?|alerts?|invoices?|billing|receipts?|statements?)([-+_.].*)?$"
)
# A no-reply anywhere in the mailbox name (chromewebstore-noreply@, drive-shares-dm-noreply@).
_NO_REPLY = re.compile(r"(^|[-+_.])(no[-_.]?reply|do[-_.]?not[-_.]?reply)([-+_.]|$)")
# The sending domains products mail their notices from (updates.linear.app, notifications.x.com).
_NOTICE_DOMAIN = re.compile(r"^(updates?|notifications?|notify|alerts?|news(letters?)?)\.")
# The subdomains companies send their product and marketing mail from (live 2026-10-20
# team@mail.baseten.co, team@info.hostinger.com, hello@app.usebouncer.com): people write from the
# company's own domain. Some organisations give their people addresses there too
# (jane@mail.utoronto.ca), so only a shared mailbox there is a robot's (`_SHARED_MAILBOX`).
_SENDING_SUBDOMAINS = frozenset(
    {"mail", "email", "e", "em", "info", "app", "send", "mailer", "marketing", "mg", "go", "hello"}
)
# The mailbox names a whole company sends from, never a person's own.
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

# Mail providers anyone can sign up to: their domains never make a company or a colleague. The
# one list (.scratch/rolodex/spec.md, companies).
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

# The endings anyone registers a domain under, by the Public Suffix List's ICANN section: a
# company's own domain is one label before one (acme.co.uk, acme.com.sg).
_PUBLIC_SUFFIXES = PublicSuffixList(accept_unknown=True, only_icann=True)


# An email address as anyone may write one: something, an @, and a domain with a dot.
_ADDRESS = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")


def is_address(text: str) -> bool:
    """Whether the text is one email address, spacing aside: something, an @, and a domain with
    a dot."""
    return bool(_ADDRESS.fullmatch(text.strip()))


def robot_address(address: str) -> bool:
    """Whether only a robot sends from the address, whatever its mail says: a robot's mailbox
    name, a no-reply anywhere in it, a product's notice domain or a shared mailbox on a sending
    subdomain (live
    2026-10-20 Chrome Web Store, a Google Sheets share and Linear's security notices were filed as
    people)."""
    mailbox, _, domain = address.strip().lower().partition("@")
    sending = _subdomain(domain)
    return bool(
        _ROBOT_MAILBOX.match(mailbox)
        or _NO_REPLY.search(mailbox)
        or (sending and _NOTICE_DOMAIN.match(domain))
        or (mailbox in _SHARED_MAILBOX and sending and domain.split(".")[0] in _SENDING_SUBDOMAINS)
    )


def _subdomain(domain: str) -> bool:
    """Whether the domain has a name before its registrable domain (mail.baseten.co,
    updates.linear.app; never mail.ru or news.co.uk, a company's own)."""
    domain = domain.rstrip(".")
    registrable = _registrable(domain)
    return registrable is not None and domain != registrable


def _registrable(domain: str) -> str | None:
    """The domain one label before its public suffix (eng.acme.com.sg is acme.com.sg); None for
    a suffix alone or a domain without a dot."""
    domain = domain.strip().lower().rstrip(".")
    labels = domain.split(".")
    if len(labels) < 2 or not all(labels):
        return None
    return _PUBLIC_SUFFIXES.privatesuffix(domain)


def company_domain(address: str) -> str | None:
    """The domain a company is known by from an email address: its registrable domain
    (eng.acme.com is acme.com, mail.corp.com.sg corp.com.sg); None for free mail and an address
    without one."""
    registrable = _registrable(address.rpartition("@")[2])
    return None if registrable is None or registrable in FREE_MAIL else registrable


def company_name(domain: str) -> str:
    """A company's name as its registrable domain says it: acme.com is Acme."""
    own = domain.split(".")[0]
    return own[:1].upper() + own[1:]


def folded(text: str) -> str:
    """Words as the Rolodex compares them: on one line, case aside ("Head of  Ops" is "head of
    ops")."""
    return " ".join(text.split()).casefold()


def quote_shows(field: str, value: str, quote: str) -> bool:
    """Whether the quote holds the value it is offered for: a phone's digits, else its words
    (whitespace and case folded)."""
    if field == "phone":
        digits = re.sub(r"\D", "", value)
        return bool(digits) and digits in re.sub(r"\D", "", quote)
    return folded(value) in folded(quote)
