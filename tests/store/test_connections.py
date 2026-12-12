"""Connection upgrades keep account identities, order, metadata and links, whatever order the
rebuilds arrive in."""

import sqlite3
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from atlas.crm_account import CrmAccount
from atlas.store.connections import (
    PROVIDER_NAMES,
    Workspace,
)

SLACK = "202610101100_connections_hold_slack_workspaces.sql"
PIPEDRIVE = "202610110800_connections_take_pipedrive.sql"
EVERY_PROVIDER = "202610111100_connections_take_every_provider.sql"
BEFORE_NOTION = "202610111129_keep_crm_accounts_before_notion.sql"
NOTION = "202610111130_connections_allow_notion.sql"

_THEN = (
    "id, provider, address, account_key, name, scopes, connected_at, workspace_id,"
    " workspace_name, workspace_address, crm_account_id, crm_account_name, crm_account_address,"
    " crm_user"
)


@dataclass(frozen=True)
class _Link:
    connection_id: str | None
    crm_id: str


def link_crm(
    database: sqlite3.Connection,
    subject: str,
    subject_id: str,
    twin: tuple[Any, ...],
    *,
    now: float,
) -> None:
    connection_id, crm_object, crm_id, owns, changed = twin
    database.execute(
        "INSERT INTO crm_links (subject, subject_id, connection_id, crm_object, crm_id, rep_owns,"
        " crm_changed_at, read_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (subject, subject_id, connection_id, crm_object, crm_id, int(owns), changed, now),
    )
    database.commit()


def CrmTwin(*twin: Any) -> tuple[Any, ...]:
    return twin


def links_of(database: sqlite3.Connection, subject: str, subject_id: str) -> list[_Link]:
    rows = database.execute(
        "SELECT connection_id, crm_id FROM crm_links WHERE subject = ? AND subject_id = ?"
        " ORDER BY id",
        (subject, subject_id),
    )
    return [_Link(connection_id, crm_id) for connection_id, crm_id in rows]


SALESFORCE = "202610110700_connections_take_salesforce.sql"


FINANCE = "202610121200_connections_take_finance_providers.sql"


CAMPAIGN_APPS = "202610112351_connections_take_campaign_apps.sql"
LINEAR = "202610120001_connections_take_linear.sql"
MORE_APPS = "202610120100_connections_take_more_apps.sql"
APP_LAUNCHES = "202610120200_approvals_take_app_launches.sql"
MORE_APP_IDS = (
    "attio", "close", "folk", "streak", "dayai", "affinity", "activecampaign", "copper",
    "nutshell", "hunter", "prospeo", "rocketreach", "anymailfinder", "findymail", "lusha",
    "leadmagic", "dropcontact", "bouncer", "signalhire", "tomba", "icypeas", "fullenrich",
    "zerobounce", "theirstack", "storeleads", "explorium", "coresignal", "smartlead", "n8n",
)  # fmt: skip
MAIN_PROVIDERS = ("linear", "figma", "scrapecreators", "youtube", "x_official", "xquik", "reddit")
_NW = CrmAccount("4512345", "northwind.io", "", "301")
_TOOK: list[tuple[str, CrmAccount | None, Workspace | None]] = [
    ("google", None, None), ("microsoft", None, None),
    ("slack", None, Workspace("T0NW", "Northwind", "northwind.slack.com")),
    ("notion", None, Workspace("w-nw", "Northwind notes", "")),
    ("hubspot", _NW, None), ("salesforce", _NW, None), ("pipedrive", _NW, None),
    ("github", None, None), ("apollo", None, None), ("instantly", None, None), ("clay", None, None),
    *((provider, None, None) for provider in MAIN_PROVIDERS),
]  # fmt: skip


_ARRIVALS: dict[str, tuple[Callable[[str], bool], int]] = {
    "with the campaign apps": (lambda name: name < CAMPAIGN_APPS, 8),
    "with main's providers": (lambda name: name < LINEAR, 11),
    "after all of main": (
        lambda name: name < FINANCE and name not in (MORE_APPS, APP_LAUNCHES),
        len(_TOOK),
    ),
}


VENDOR_MCP_APPS = "202610151300_connections_take_vendor_mcp_apps.sql"
VENDOR_MCP_APP_IDS = (
    "atlassian", "asana", "monday", "clickup", "todoist", "airtable", "calendly", "fireflies",
    "intercom", "dropbox", "gamma", "canva", "miro",
)  # fmt: skip


def test_the_connections_tables_check_takes_every_provider_the_code_names(
    migrated_database: Path,
) -> None:
    with closing(sqlite3.connect(migrated_database)) as database:
        (table,) = database.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'connections'"
        ).fetchone()
    checked = table.split("provider IN (", 1)[1].split(")", 1)[0]
    taken = {name.strip().strip("'") for name in checked.split(",")}

    missing = sorted(set(PROVIDER_NAMES) - taken)
    assert not missing, (
        f"the connections table's provider CHECK doesn't take {missing}: add a migration that"
        " rebuilds the table keeping every provider and column it has"
        " (docs/adr/2026-10-11-provider-rebuilds-preserve-every-provider.md)"
    )
