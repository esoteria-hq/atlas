"""The user's own addresses, in one place, so nothing Atlas does treats the user as a contact
(discovery, the Rolodex's reading and list of people to read, who is outside): each connected
account's address; the addresses kept as the user's in an account (`rep_aliases`): its send-as
addresses (Gmail's), and one the Rolodex's reading ruled the user's own with an `own` heading in
log.md, kept for each account it was found in; and the emails of the Vault contact the user keeps
as themselves, labelled "Me". Grok Bot keeps the user's own details in the Vault, labelled "Me",
and looks there before treating an address as anyone else's
(~/code/atlas-studies/grokbot/skills/managed-served/vault/SKILL.md:3, :13, :28); Gmail's
send-as addresses are known as the user's
(~/code/atlas-studies/grokbot/changelog/grok-bot-changelog-2026-10-27.md:321)."""

import sqlite3
from collections.abc import Iterable

from atlas.store import vault
from atlas.vault_entries import ContactDetails

# The label of the Vault contact holding the user's own details.
ME = "me"
# The address in the column named, with any +tag of its mailbox taken off (`maya+todo@x.io` is
# `maya@x.io`), as SQL: mail the user sends a +tag of their own address is still theirs.
UNTAGGED = (
    "(CASE WHEN instr(substr({0}, 1, instr({0}, '@')), '+') > 0 THEN substr({0}, 1,"
    " instr({0}, '+') - 1) || substr({0}, instr({0}, '@')) ELSE {0} END)"
)


def untagged(address: str) -> str:
    """`address` with any +tag of its mailbox taken off, as `UNTAGGED` does in SQL."""
    mailbox, at, domain = address.partition("@")
    return f"{mailbox.split('+', 1)[0]}{at}{domain}" if at else address


def of_the_user(database: sqlite3.Connection) -> frozenset[str]:
    """Every address that is the user, lowercase. Reads the Vault only when it holds a contact,
    and leaves the Vault's out while it can't be opened."""
    rows = database.execute(
        "SELECT address FROM connections UNION SELECT address FROM rep_aliases"
    ).fetchall()
    return frozenset(
        {str(address).strip().lower() for (address,) in rows if address} | _kept_as_me(database)
    )


def keep(database: sqlite3.Connection, connection_id: str, addresses: Iterable[str]) -> None:
    """Keep `addresses` as the user's own, found in the account `connection_id`; kept already,
    they stay as they are. In the caller's transaction."""
    database.executemany(
        "INSERT OR IGNORE INTO rep_aliases (connection_id, address) VALUES (?, ?)",
        [(connection_id, kept) for address in addresses if (kept := address.strip().lower())],
    )


def rule_own(database: sqlite3.Connection, address: str) -> None:
    """The Rolodex's reading ruled `address` the user's own: kept for every account whose mail or
    meetings it is on. In the caller's transaction."""
    address = address.strip().lower()
    for (connection_id,) in database.execute(
        "SELECT DISTINCT connection_id FROM rolodex_item_people WHERE address = ?", (address,)
    ).fetchall():
        keep(database, str(connection_id), [address])


def _kept_as_me(database: sqlite3.Connection) -> set[str]:
    if (
        database.execute("SELECT 1 FROM vault_entries WHERE kind = 'contact' LIMIT 1").fetchone()
        is None
    ):
        return set()
    try:
        entries = vault.entries(database)
    except vault.VaultUnavailable:
        return set()
    return {
        email.strip().lower()
        for entry in entries
        if isinstance(entry.details, ContactDetails)
        and entry.details.label.strip().casefold() == ME
        for email in entry.details.emails
    }
