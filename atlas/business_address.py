"""The rep's business address (their company's name and postal address, a rep setting in
config.yaml's `business_address:`, saved in chat when Atlas asks for it once or the user gives a new
one) and the footer it makes, which code adds to every email of a campaign Atlas runs
(`docs/adr/2026-10-15-atlas-run-campaigns-follow-the-reps-words-not-fixed-sending-rules.md`): the
company and address, then the reply-stop line. The model never writes or removes it."""

from dataclasses import dataclass
from typing import cast

from atlas import config

# The longest company name and postal address Atlas keeps.
COMPANY_CHARS = 120
ADDRESS_CHARS = 300
# The second line of every footer: a reply asking to stop leaves the person out for good.
STOP_LINE = 'Not interested? Reply "stop" and I won\'t email again.'


@dataclass(frozen=True)
class BusinessAddress:
    """The rep's company, and its postal address on one line ("1 Main St, Springfield, IL")."""

    company: str
    address: str


def business_address() -> BusinessAddress | None:
    """The address the rep saved; None until they do (or what config.yaml holds isn't one)."""
    saved = config.setting("business_address")
    if not isinstance(saved, dict):
        return None
    fields = cast(dict[str, object], saved)
    try:
        return written(str(fields.get("company", "")), str(fields.get("address", "")))
    except ValueError:
        return None


def written(company: str, address: str) -> BusinessAddress:
    """The address as Atlas keeps it: spaces collapsed, the postal address's lines joined with
    commas. Raises ValueError, in the rep's words, when either is empty or too long."""
    name = " ".join(company.split())
    lines = [" ".join(line.split()) for line in address.replace(",", "\n").splitlines()]
    joined = ", ".join(line for line in lines if line)
    if not name or not joined:
        raise ValueError("A business address needs the company's name and its postal address.")
    if len(name) > COMPANY_CHARS or len(joined) > ADDRESS_CHARS:
        raise ValueError(
            f"A company name is up to {COMPANY_CHARS} characters and an address up to"
            f" {ADDRESS_CHARS}."
        )
    return BusinessAddress(name, joined)


def save_business_address(company: str, address: str) -> BusinessAddress:
    """Save it (as `written` keeps it) and return it; raises ValueError as `written` does."""
    kept = written(company, address)
    config.save_value("business_address", {"company": kept.company, "address": kept.address})
    return kept


def footer(address: BusinessAddress) -> str:
    """The lines every email of a campaign Atlas runs ends with: "Acme Inc · 1 Main St, …", then
    the reply-stop line."""
    return f"{address.company} · {address.address}\n{STOP_LINE}"
