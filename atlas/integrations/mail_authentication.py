"""Whether an email passes sender authentication, from the Authentication-Results header the
receiving mail server (Gmail's mx.google.com, Exchange Online) stamped on it: DMARC passed, or
Microsoft's composite check did, or SPF or DKIM passed for the From address's own domain. DMARC
failing fails it whatever else passed. A message with no such header passes only when the user
sent it themselves, as mail the receiving server never saw has none.
"""

from email.utils import parseaddr
from typing import Literal

HEADER = "Authentication-Results"

# What the receiving server's check says of a message: it passed or failed, it carries none
# (`unchecked`), or it carries none because the mailbox's own address sent it (`own`).
type Verdict = Literal["passed", "failed", "unchecked", "own"]


def passes(results: str, sender: str, *, own: str = "") -> bool:
    """Whether the message from `sender` (an address) passes, by `results`, the first
    Authentication-Results header (the receiving server's; ones further down may be forged).
    `own` is the mailbox's own address, whose sent mail carries no results."""
    return verdict(results, sender, own=own) in ("passed", "own")


def verdict(results: str, sender: str, *, own: str = "") -> Verdict:
    """What `results`, the first Authentication-Results header, say of the message from
    `sender`; `own` is the mailbox's own address, whose sent mail carries no results."""
    address = parseaddr(sender)[1].lower()
    if not results.strip():
        return "own" if own and address == own.lower() else "unchecked"
    verdicts = _verdicts(results)
    dmarc = verdicts.get("dmarc", [])
    if any(result == "fail" for result, _ in dmarc):
        return "failed"
    if any(result == "pass" for result, _ in [*dmarc, *verdicts.get("compauth", [])]):
        return "passed"
    domain = address.rpartition("@")[2]
    aligned = bool(domain) and any(
        result == "pass" and _aligned(signed, domain)
        for method in ("dkim", "spf")
        for result, signed in verdicts.get(method, [])
    )
    return "passed" if aligned else "failed"


def _verdicts(results: str) -> dict[str, list[tuple[str, str]]]:
    """Each method's results (`dkim=pass header.i=@acme.com`) with the domain it vouches for:
    DKIM's signing domain, SPF's envelope sender's."""
    found: dict[str, list[tuple[str, str]]] = {}
    for part in results.split(";"):
        words = part.split()
        method = next((word for word in words if "=" in word), None)
        if method is None:
            continue
        name, _, result = method.partition("=")
        properties: dict[str, str] = {}
        for word in words:
            key, _, value = word.partition("=")
            properties[key] = value
        vouched = (
            properties.get("header.d")
            or properties.get("header.i")
            or properties.get("smtp.mailfrom")
            or properties.get("header.from")
            or ""
        )
        found.setdefault(name.lower(), []).append(
            (result.lower(), vouched.rpartition("@")[2].lower().strip("<>"))
        )
    return found


def _aligned(signed: str, sender: str) -> bool:
    """Whether a domain vouched for is the sender's, or one under or above it (relaxed DMARC
    alignment: mail.acme.com vouches for acme.com)."""
    return bool(signed) and (
        signed == sender or signed.endswith("." + sender) or sender.endswith("." + signed)
    )
