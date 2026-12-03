"""Connection upgrades retain account identities, order, metadata and links across CRM and
Notion arrival orders, including interruption around the immutable Notion rebuild, and when the
more apps' rebuild arrives with main's provider rebuilds or after them; reconnecting the same
account still yields one row; and every provider the code names (the native connectors' entries
and the apps table's) fits the last rebuild, which the test reads from the migrated table."""

import shutil
import sqlite3
import uuid
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pytest

from atlas.crm_account import CrmAccount
from atlas.store.connections import (
    PROVIDER_NAMES,
    Connection,
    Workspace,
    list_connections,
    save_connection,
)
from atlas.store.db import MIGRATIONS, migrate, open_database, transaction

SLACK = "202610101100_connections_hold_slack_workspaces.sql"
PIPEDRIVE = "202610110800_connections_take_pipedrive.sql"
EVERY_PROVIDER = "202610111100_connections_take_every_provider.sql"
BEFORE_NOTION = "202610111129_keep_crm_accounts_before_notion.sql"
NOTION = "202610111130_connections_allow_notion.sql"

# The connections table's columns before it kept a connection's settings and notice
# (202610112351): what a table migrated only part way has, and every later one keeps.
_THEN = (
    "id, provider, address, account_key, name, scopes, connected_at, workspace_id,"
    " workspace_name, workspace_address, crm_account_id, crm_account_name, crm_account_address,"
    " crm_user"
)


def _saved_then(
    database: sqlite3.Connection,
    *,
    provider: str,
    address: str,
    name: str,
    scopes: tuple[str, ...],
    now: float,
    key: str,
    workspace: Workspace | None = None,
    crm: CrmAccount | None = None,
) -> Connection:
    """A connection saved into a table migrated only part way, as the engine saved one then."""
    where = (workspace.id, workspace.name, workspace.address) if workspace else (None,) * 3
    account = (crm.id, crm.name, crm.address, crm.user) if crm else (None,) * 4
    made = uuid.uuid4().hex
    with transaction(database):
        database.execute(
            f"INSERT INTO connections ({_THEN}) VALUES ({', '.join('?' * 14)})",
            (made, provider, address, key, name, " ".join(scopes), now, *where, *account),
        )
    return Connection(made, provider, address, name, scopes, "connected", None, now, workspace,
                      crm)  # fmt: skip


def _rows(database: sqlite3.Connection) -> list[tuple[Any, ...]]:
    """Every connection as those columns hold it, in the order the rep made them."""
    return database.execute(
        f"SELECT {_THEN}, state, problem FROM connections ORDER BY rowid"
    ).fetchall()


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
    """A CRM link as the old Rolodex kept it: the table outlives it until it is dropped."""
    connection_id, crm_object, crm_id, owns, changed = twin
    database.execute(
        "INSERT INTO crm_links (subject, subject_id, connection_id, crm_object, crm_id, rep_owns,"
        " crm_changed_at, read_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (subject, subject_id, connection_id, crm_object, crm_id, int(owns), changed, now),
    )
    database.commit()


def CrmTwin(*twin: Any) -> tuple[Any, ...]:  # reads as the old record it stands for
    return twin


def links_of(database: sqlite3.Connection, subject: str, subject_id: str) -> list[_Link]:
    rows = database.execute(
        "SELECT connection_id, crm_id FROM crm_links WHERE subject = ? AND subject_id = ?"
        " ORDER BY id",
        (subject, subject_id),
    )
    return [_Link(connection_id, crm_id) for connection_id, crm_id in rows]


@pytest.mark.no_database
def test_connections_made_before_slack_are_kept_in_order_when_the_table_is_rebuilt(
    tmp_path: Path,
) -> None:
    before = tmp_path / "migrations"
    before.mkdir()
    for migration in MIGRATIONS.glob("*.sql"):
        if migration.name < SLACK:
            shutil.copy(migration, before)
    with closing(open_database()) as database:
        migrate(database, before)
        database.executemany(
            "INSERT INTO connections (id, provider, address, name, scopes, state, problem,"
            " connected_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                ("c-b", "microsoft", "rowan@contoso.com", "Rowan K", "Mail.ReadWrite", "connected",
                 None, 1.0),
                ("c-a", "google", "rowan@example.com", "Rowan", "openid", "needs_reconnect",
                 "Google no longer accepts Atlas's sign-in. Press Reconnect.", 2.0),
            ],
        )  # fmt: skip
        database.commit()

        migrate(database)
        kept = list_connections(database)
        again = save_connection(
            database, provider="google", address="Rowan@Example.com", name="", scopes=(), now=3.0
        )
        slack = save_connection(
            database,
            provider="slack",
            address="rowan@example.com",
            name="Rowan",
            scopes=("search:read",),
            now=4.0,
            key="T0ESO:U0ROWAN",
            workspace=Workspace("T0ESO", "Esoteria", "esoteria.slack.com"),
        )
        after = list_connections(database)

    assert [(c.id, c.provider, c.address, c.name, c.scopes, c.state) for c in kept] == [
        ("c-b", "microsoft", "rowan@contoso.com", "Rowan K", ("Mail.ReadWrite",), "connected"),
        ("c-a", "google", "rowan@example.com", "Rowan", ("openid",), "needs_reconnect"),
    ]
    assert kept[1].problem == "Google no longer accepts Atlas's sign-in. Press Reconnect."
    assert [c.workspace for c in kept] == [None, None]
    assert (again.id, again.state) == ("c-a", "connected")
    assert [c.id for c in after] == ["c-b", "c-a", slack.id]
    assert after[2].workspace == Workspace("T0ESO", "Esoteria", "esoteria.slack.com")


SALESFORCE = "202610110700_connections_take_salesforce.sql"


def test_a_hubspot_connection_keeps_its_account_and_links_when_the_table_takes_salesforce(
    tmp_path: Path,
) -> None:
    before = tmp_path / "migrations"
    before.mkdir()
    for migration in MIGRATIONS.glob("*.sql"):
        if migration.name < SALESFORCE:
            shutil.copy(migration, before)
    hubspot = CrmAccount("4512345", "northwind.io", "", "301")
    with closing(open_database()) as database:
        migrate(database, before)
        made = _saved_then(database, provider="hubspot", address="maya@northwind.io",
                           name="Maya", scopes=(), now=1.0, key="4512345:301",
                           crm=hubspot)  # fmt: skip
        database.execute(
            "INSERT INTO crm_links (subject, subject_id, connection_id, crm_object, crm_id,"
            " rep_owns, read_at) VALUES ('person', 'p_priya', ?, 'contact', '5512', 1, 1.0)",
            (made.id,),
        )
        database.commit()

        migrate(database)
        org = CrmAccount("00DNW0000000001EAA", "Northwind", "https://northwind.my.salesforce.com",
                         "005NW00000MAYA0AAA")  # fmt: skip
        for name in ("Maya", "Maya Chen"):
            save_connection(database, provider="salesforce", address="maya@northwind.io",
                            name=name, scopes=(), now=2.0, key=f"{org.id}:{org.user}",
                            crm=org)  # fmt: skip
        kept = list_connections(database)
        links = database.execute("SELECT connection_id FROM crm_links").fetchall()

    assert [(c.id, c.provider, c.crm) for c in kept] == [
        (made.id, "hubspot", hubspot),
        (kept[1].id, "salesforce", org),
    ]
    assert (kept[1].name, kept[1].described) == (
        "Maya Chen",
        "maya@northwind.io in Salesforce (Northwind)",
    )
    assert links == [(made.id,)]


def test_a_hubspot_connection_made_before_pipedrive_keeps_its_account_and_what_names_it(
    tmp_path: Path,
) -> None:
    before = tmp_path / "migrations"
    before.mkdir()
    for migration in MIGRATIONS.glob("*.sql"):
        if migration.name < PIPEDRIVE:
            shutil.copy(migration, before)
    northwind = CrmAccount("4512345", "northwind.io", "", "301")
    with closing(open_database()) as database:
        migrate(database, before)
        hubspot = _saved_then(
            database, provider="hubspot", address="maya@northwind.io", name="Maya Chen",
            scopes=("oauth",), now=1.0, key="4512345:301", crm=northwind,
        )  # fmt: skip
        link_crm(
            database,
            "person",
            "p_priya",
            CrmTwin(hubspot.id, "contact", "5512", True, 1.0),
            now=1.0,
        )

        migrate(database)
        pipedrive = save_connection(
            database, provider="pipedrive", address="maya@northwind.io", name="Maya Chen",
            scopes=("base",), now=2.0, key="7701:9101",
            crm=CrmAccount("7701", "Northwind", "https://northwind.pipedrive.com", "9101"),
        )  # fmt: skip
        after = list_connections(database)
        [link] = links_of(database, "person", "p_priya")

    assert [(c.id, c.provider, c.crm) for c in after] == [
        (hubspot.id, "hubspot", northwind),
        (pipedrive.id, "pipedrive", pipedrive.crm),
    ]
    assert link.connection_id == hubspot.id


@pytest.mark.no_database
def test_salesforce_and_pipedrive_can_both_connect_once_the_table_takes_pipedrive_and_after(
    tmp_path: Path,
) -> None:
    before = tmp_path / "migrations"
    before.mkdir()
    for migration in MIGRATIONS.glob("*.sql"):
        if migration.name <= PIPEDRIVE:
            shutil.copy(migration, before)
    northwind = CrmAccount("4512345", "northwind.io", "", "301")
    org = CrmAccount("00DNW0000000001EAA", "Northwind", "https://northwind.my.salesforce.com",
                     "005NW00000MAYA0AAA")  # fmt: skip
    company = CrmAccount("7701", "Northwind", "https://northwind.pipedrive.com", "9101")
    with closing(open_database()) as database:
        migrate(database, before)
        google = _saved_then(database, provider="google", address="maya@northwind.io",
                                 name="Maya", scopes=("openid",), now=1.0,
                             key="maya@northwind.io")  # fmt: skip
        hubspot = _saved_then(database, provider="hubspot", address="maya@northwind.io",
                                  name="Maya Chen", scopes=("oauth",), now=2.0, key="4512345:301",
                                  crm=northwind)  # fmt: skip
        pipedrive = _saved_then(database, provider="pipedrive", address="maya@northwind.io",
                                    name="Maya Chen", scopes=("base",), now=3.0, key="7701:9101",
                                    crm=company)  # fmt: skip
        link_crm(
            database,
            "person",
            "p_priya",
            CrmTwin(hubspot.id, "contact", "5512", True, 2.0),
            now=2.0,
        )
        link_crm(
            database,
            "person",
            "p_priya",
            CrmTwin(pipedrive.id, "person", "5101", True, 3.0),
            now=3.0,
        )
        # The Pipedrive rebuild, the last to run here, still takes Salesforce.
        salesforce = _saved_then(database, provider="salesforce", address="maya@northwind.io",
                                     name="Maya Chen", scopes=(), now=4.0,
                                     key=f"{org.id}:{org.user}", crm=org)  # fmt: skip

        assert EVERY_PROVIDER in migrate(database)
        again = save_connection(database, provider="pipedrive", address="maya@northwind.io",
                                name="Maya Chen", scopes=("base",), now=5.0, key="7701:9101",
                                crm=company)  # fmt: skip
        link_crm(
            database,
            "person",
            "p_priya",
            CrmTwin(salesforce.id, "contact", "003NW0000PRIYA", True, 4.0),
            now=4.0,
        )
        after = list_connections(database)
        links = {
            (link.connection_id, link.crm_id) for link in links_of(database, "person", "p_priya")
        }

    assert [(c.id, c.provider, c.crm) for c in after] == [
        (google.id, "google", None),
        (hubspot.id, "hubspot", northwind),
        (pipedrive.id, "pipedrive", company),
        (salesforce.id, "salesforce", org),
    ]
    assert again.id == pipedrive.id
    assert [c.described for c in after[1:]] == [
        "maya@northwind.io in HubSpot (northwind.io)",
        "maya@northwind.io in Pipedrive (Northwind)",
        "maya@northwind.io in Salesforce (Northwind)",
    ]
    assert links == {
        (hubspot.id, "5512"),
        (pipedrive.id, "5101"),
        (salesforce.id, "003NW0000PRIYA"),
    }


def test_a_notion_profile_keeps_its_workspace_when_earlier_crm_migrations_arrive(
    tmp_path: Path,
) -> None:
    notion = "202610111130_connections_allow_notion.sql"
    crm_rebuilds = {
        "202610110300_connections_take_crm_accounts.sql",
        "202610110700_connections_take_salesforce.sql",
        "202610110800_connections_take_pipedrive.sql",
        EVERY_PROVIDER,
        BEFORE_NOTION,
    }
    before = tmp_path / "migrations"
    before.mkdir()
    for migration in MIGRATIONS.glob("*.sql"):
        if migration.name < notion and migration.name not in crm_rebuilds:
            shutil.copy(migration, before)
    shutil.copy(
        Path(__file__).parent / "fixtures/notion_connections_before_crm.sql", before / notion
    )
    with closing(open_database()) as database:
        migrate(database, before)
        database.execute(
            "INSERT INTO connections (id, provider, address, account_key, name, connected_at,"
            " workspace_id, workspace_name, workspace_address)"
            " VALUES ('c_notion', 'notion', 'maya@northwind.io', 'workspace:maya', 'Maya', 1,"
            " 'workspace', 'Northwind notes', '')"
        )
        database.commit()
        migrate(database)
        (kept,) = list_connections(database)
        assert kept.id == "c_notion"
        assert kept.workspace == Workspace("workspace", "Northwind notes", "")
        northwind = CrmAccount("4512345", "northwind.io", "", "301")
        made = save_connection(
            database,
            provider="hubspot",
            address="maya@northwind.io",
            name="Maya",
            scopes=(),
            now=2,
            key="4512345:301",
            crm=northwind,
        )
        assert [(c.id, c.crm) for c in list_connections(database)] == [
            (kept.id, None),
            (made.id, northwind),
        ]


@pytest.mark.parametrize("stopped_after", [BEFORE_NOTION, NOTION])
def test_an_interrupted_notion_upgrade_restores_crm_accounts_and_links(
    tmp_path: Path,
    stopped_after: str,
) -> None:
    before = tmp_path / "before"
    interrupted = tmp_path / "interrupted"
    before.mkdir()
    interrupted.mkdir()
    for migration in MIGRATIONS.glob("*.sql"):
        if migration.name < BEFORE_NOTION:
            shutil.copy(migration, before)
        if migration.name <= stopped_after:
            shutil.copy(migration, interrupted)
    account = CrmAccount("4512345", "Northwind", "", "301")
    workspace = Workspace("T0NW", "Northwind", "northwind.slack.com")
    with closing(open_database()) as database:
        migrate(database, before)
        google = _saved_then(
            database, provider="google", address="maya@northwind.io", name="Maya",
            scopes=("openid",), now=1, key="reserved:" + "0" * 160,
        )  # fmt: skip
        slack = _saved_then(
            database, provider="slack", address="maya@northwind.io", name="Maya",
            scopes=("search:read",), now=2, key="T0NW:U0MAYA", workspace=workspace,
        )  # fmt: skip
        hubspot = _saved_then(
            database, provider="hubspot", address="maya@northwind.io", name="Maya Chen",
            scopes=("oauth",), now=3, key="4512345:301", crm=account,
        )  # fmt: skip
        link_crm(
            database,
            "person",
            "p_priya",
            CrmTwin(hubspot.id, "contact", "5512", True, 3),
            now=3,
        )
        expected = _rows(database)
        original_keys = database.execute(
            "SELECT id, account_key FROM connections ORDER BY rowid"
        ).fetchall()
        migrate(database, interrupted)
        assert database.execute("PRAGMA foreign_key_check").fetchall() == []

    # A fresh connection resumes after either committed step, as a restarted engine does.
    with closing(open_database()) as database:
        migrate(database)
        assert _rows(database) == expected
        assert [row[0] for row in expected] == [google.id, slack.id, hubspot.id]
        assert (
            database.execute("SELECT id, account_key FROM connections ORDER BY rowid").fetchall()
            == original_keys
        )
        assert [
            (link.connection_id, link.crm_id) for link in links_of(database, "person", "p_priya")
        ] == [(hubspot.id, "5512")]
        again = save_connection(
            database, provider="hubspot", address="maya@northwind.io", name="Maya Chen",
            scopes=("oauth",), now=4, key="4512345:301", crm=account,
        )  # fmt: skip
        assert again.id == hubspot.id
        assert (
            database.execute(
                "SELECT name FROM sqlite_master WHERE name = 'connections_before_notion'"
            ).fetchall()
            == []
        )


@pytest.mark.no_database
def test_a_failed_notion_restore_rolls_back_the_whole_provider_upgrade(tmp_path: Path) -> None:
    before = tmp_path / "before"
    failing = tmp_path / "failing"
    before.mkdir()
    shutil.copytree(MIGRATIONS, failing)
    for migration in MIGRATIONS.glob("*.sql"):
        if migration.name < BEFORE_NOTION:
            shutil.copy(migration, before)
    restore = failing / "202610111131_restore_crm_accounts_after_notion.sql"
    restore.write_text(restore.read_text() + "SELECT abs(-9223372036854775808);\n")
    (failing / NOTION).write_text((failing / NOTION).read_text() + "SELECT migration_observer();\n")
    with closing(open_database()) as database, closing(open_database()) as observer:
        migrate(database, before)
        made = _saved_then(
            database, provider="hubspot", address="maya@northwind.io", name="Maya",
            scopes=("oauth",), now=1, key="4512345:301",
            crm=CrmAccount("4512345", "Northwind", "", "301"),
        )  # fmt: skip
        link_crm(
            database, "person", "p_priya", CrmTwin(made.id, "contact", "5512", True, 1), now=1,
        )  # fmt: skip
        expected = _rows(database)
        observed: list[list[tuple[Any, ...]]] = []
        database.create_function(
            "migration_observer", 0, lambda: observed.append(_rows(observer)) or 0
        )
        with pytest.raises(sqlite3.OperationalError, match="integer overflow"):
            migrate(database, failing)
        assert _rows(database) == expected
        assert observed == [expected]
        applied = {name for (name,) in database.execute("SELECT name FROM applied_migrations")}
        assert (
            not {BEFORE_NOTION, NOTION, "202610111131_restore_crm_accounts_after_notion.sql"}
            & applied
        )
        assert database.execute("PRAGMA foreign_key_check").fetchall() == []
        assert links_of(database, "person", "p_priya")[0].connection_id == made.id
        migrate(database)
        assert _rows(database) == expected


FINANCE = "202610121200_connections_take_finance_providers.sql"


def test_connections_made_before_the_finance_apps_keep_everything_and_every_provider_fits(
    tmp_path: Path,
) -> None:
    before = tmp_path / "migrations"
    before.mkdir()
    for migration in MIGRATIONS.glob("*.sql"):
        if migration.name < FINANCE:
            shutil.copy(migration, before)
    with closing(open_database()) as database:
        migrate(database, before)
        clay = _saved_then(
            database, provider="clay", address="", name="Acme", scopes=(), now=1.0, key="w1:u1"
        )
        database.execute(
            "UPDATE connections SET settings = ? WHERE id = ?",
            ('{"function_id": "t_research"}', clay.id),
        )
        hubspot = _saved_then(
            database,
            provider="hubspot",
            address="maya@northwind.io",
            name="Maya",
            scopes=("crm.objects.contacts.read",),
            now=2.0,
            key="4512345:301",
            crm=CrmAccount("4512345", "northwind.io", "", "301"),
        )
        database.execute(
            "UPDATE connections SET notice = ? WHERE id = ?", ("Read only.", hubspot.id)
        )

        migrate(database)
        kept = list_connections(database)
        made = [
            save_connection(
                database,
                provider=provider,
                address=f"rep@{provider}.test",
                name="Rep",
                scopes=(),
                now=3.0,
            )
            for provider in PROVIDER_NAMES
        ]

    assert kept == [
        replace(clay, settings={"function_id": "t_research"}, account_key="w1:u1"),
        replace(hubspot, notice="Read only.", account_key="4512345:301"),
    ]
    assert [connection.provider for connection in made] == list(PROVIDER_NAMES)
    assert {"stripe", "link", "ramp", "brex", "mercury", "expensify", "navan", "quickbooks",
            "xero"} <= set(PROVIDER_NAMES)  # fmt: skip


CAMPAIGN_APPS = "202610112351_connections_take_campaign_apps.sql"
LINEAR = "202610120001_connections_take_linear.sql"
MORE_APPS = "202610120100_connections_take_more_apps.sql"
APP_LAUNCHES = "202610120200_approvals_take_app_launches.sql"
# The 29 apps of the more-apps spec, by their provider ids (.scratch/more-apps/research.md).
MORE_APP_IDS = (
    "attio", "close", "folk", "streak", "dayai", "affinity", "activecampaign", "copper",
    "nutshell", "hunter", "prospeo", "rocketreach", "anymailfinder", "findymail", "lusha",
    "leadmagic", "dropcontact", "bouncer", "signalhire", "tomba", "icypeas", "fullenrich",
    "zerobounce", "theirstack", "storeleads", "explorium", "coresignal", "smartlead", "n8n",
)  # fmt: skip
# The providers main's rebuilds took before the more apps' (202610120001 to 202610120018).
MAIN_PROVIDERS = ("linear", "figma", "scrapecreators", "youtube", "x_official", "xquik", "reddit")
_NW = CrmAccount("4512345", "northwind.io", "", "301")
# Every provider in the order the table took it, with the CRM account or workspace its row has.
_TOOK: list[tuple[str, CrmAccount | None, Workspace | None]] = [
    ("google", None, None), ("microsoft", None, None),
    ("slack", None, Workspace("T0NW", "Northwind", "northwind.slack.com")),
    ("notion", None, Workspace("w-nw", "Northwind notes", "")),
    ("hubspot", _NW, None), ("salesforce", _NW, None), ("pipedrive", _NW, None),
    ("github", None, None), ("apollo", None, None), ("instantly", None, None), ("clay", None, None),
    *((provider, None, None) for provider in MAIN_PROVIDERS),
]  # fmt: skip


def _one_of_each(database: sqlite3.Connection, *, took: int) -> list[Connection]:
    """A connection to each of the first `took` providers the table took (the campaign apps from
    11, main's providers at 18), saved as the engine saved them then, with the GitHub repositories
    and CRM links that name them."""
    made = [
        _saved_then(database, provider=provider, address="maya@northwind.io", name="Maya",
                    scopes=("s",), now=float(at), key=f"{provider}:maya", crm=crm,
                    workspace=workspace)
        for at, (provider, crm, workspace) in enumerate(_TOOK[:took])
    ]  # fmt: skip
    database.execute(
        "INSERT INTO github_repositories (connection_id, repository_id) VALUES (?, 7)",
        (made[7].id,),
    )
    link_crm(database, "person", "p_priya", CrmTwin(made[4].id, "contact", "5512", True, 1.0),
             now=1.0)  # fmt: skip
    database.commit()
    return made


# Where the more apps' rebuild arrives, by what the profile ran before it and how many providers
# its table took then: in the catch-up that brings the campaign apps, main's providers and the more
# apps at once; on a profile that took the campaign apps, with main's providers; and on one that
# ran every migration of main first, its rebuilds and those named after the more apps' among them,
# so the more apps' arrive alone, later, and name every provider main's last rebuild named.
_ARRIVALS: dict[str, tuple[Callable[[str], bool], int]] = {
    "with the campaign apps": (lambda name: name < CAMPAIGN_APPS, 8),
    "with main's providers": (lambda name: name < LINEAR, 11),
    "after all of main": (
        lambda name: name < FINANCE and name not in (MORE_APPS, APP_LAUNCHES),
        len(_TOOK),
    ),
}


@pytest.mark.no_database
@pytest.mark.parametrize("arrival", list(_ARRIVALS))
def test_every_connection_is_kept_whole_when_the_table_takes_the_more_apps(
    tmp_path: Path, arrival: str
) -> None:
    ran_before, took = _ARRIVALS[arrival]
    before = tmp_path / "migrations"
    before.mkdir()
    for migration in MIGRATIONS.glob("*.sql"):
        if ran_before(migration.name):
            shutil.copy(migration, before)
    with closing(open_database()) as database:
        migrate(database, before)
        made = _one_of_each(database, took=took)
        if took > 8:
            database.execute(
                'UPDATE connections SET settings = \'{"crm_recording": "no"}\','
                " notice = 'Clay couldn''t find your research function.'"
                " WHERE provider IN ('instantly', 'clay', 'youtube', 'scrapecreators')"
            )
            database.commit()
        expected = _rows(database)
        settings = (
            database.execute("SELECT settings, notice FROM connections ORDER BY rowid").fetchall()
            if took > 8
            else [("{}", None)] * len(made)
        )

        assert MORE_APPS in migrate(database)
        kept = _rows(database)
        kept_settings = database.execute(
            "SELECT settings, notice FROM connections ORDER BY rowid"
        ).fetchall()
        dangling = database.execute("PRAGMA foreign_key_check").fetchall()
        repositories = database.execute("SELECT connection_id FROM github_repositories").fetchall()
        apps = [
            save_connection(database, provider=provider, address="maya@northwind.io", name="Maya",
                            scopes=(), now=20.0)
            for provider in (*MAIN_PROVIDERS, *MORE_APP_IDS)
        ]  # fmt: skip
        links = links_of(database, "person", "p_priya")

    assert kept == expected
    assert kept_settings == settings
    assert [row[0] for row in kept] == [connection.id for connection in made]
    assert dangling == []
    assert repositories == [(made[7].id,)]
    assert [link.connection_id for link in links] == [made[4].id]
    assert [connection.provider for connection in apps] == [*MAIN_PROVIDERS, *MORE_APP_IDS]


@pytest.mark.no_database
def test_a_failed_more_apps_rebuild_leaves_every_connection_as_it_was(tmp_path: Path) -> None:
    before = tmp_path / "before"
    failing = tmp_path / "failing"
    before.mkdir()
    shutil.copytree(MIGRATIONS, failing)
    for migration in MIGRATIONS.glob("*.sql"):
        if migration.name < MORE_APPS:
            shutil.copy(migration, before)
    rebuild = failing / MORE_APPS
    rebuild.write_text(rebuild.read_text() + "SELECT abs(-9223372036854775808);\n")
    with closing(open_database()) as database:
        migrate(database, before)
        _one_of_each(database, took=len(_TOOK))
        expected = _rows(database)

        with pytest.raises(sqlite3.OperationalError, match="integer overflow"):
            migrate(database, failing)
        applied = {name for (name,) in database.execute("SELECT name FROM applied_migrations")}
        kept = _rows(database)
        # As the table stands then: a later migration adds the column save_connection fills.
        with pytest.raises(sqlite3.IntegrityError, match="CHECK constraint failed"):
            database.execute(
                "INSERT INTO connections (id, provider, address, account_key, connected_at)"
                " VALUES ('c-hunter', 'hunter', 'maya@northwind.io', '', 20.0)"
            )

    assert kept == expected
    assert MORE_APPS not in applied


VENDOR_MCP_APPS = "202610151300_connections_take_vendor_mcp_apps.sql"
# The 13 apps reached through their own MCP servers (.scratch/vendor-mcp-apps/spec.md).
VENDOR_MCP_APP_IDS = (
    "atlassian", "asana", "monday", "clickup", "todoist", "airtable", "calendly", "fireflies",
    "intercom", "dropbox", "gamma", "canva", "miro",
)  # fmt: skip


@pytest.mark.no_database
def test_connections_made_before_the_vendor_mcp_apps_keep_everything_and_every_provider_fits(
    tmp_path: Path,
) -> None:
    before = tmp_path / "migrations"
    before.mkdir()
    for migration in MIGRATIONS.glob("*.sql"):
        if migration.name < VENDOR_MCP_APPS:
            shutil.copy(migration, before)
    with closing(open_database()) as database:
        migrate(database, before)
        hubspot = _saved_then(
            database,
            provider="hubspot",
            address="maya@northwind.io",
            name="Maya",
            scopes=("crm.objects.contacts.read",),
            now=1.0,
            key="4512345:301",
            crm=_NW,
        )
        ramp = _saved_then(
            database, provider="ramp", address="maya@northwind.io", name="", scopes=(), now=2.0,
            key="u-7",
        )  # fmt: skip
        database.execute(
            "UPDATE connections SET settings = ?, notice = ?, connected_by = ? WHERE id = ?",
            ('{"crm_recording": "no"}', "Read only.", "admin@northwind.io", ramp.id),
        )
        database.commit()
        expected = database.execute(
            f"SELECT {_THEN}, state, problem, settings, notice, connected_by FROM connections"
            " ORDER BY rowid"
        ).fetchall()

        assert VENDOR_MCP_APPS in migrate(database)
        kept = database.execute(
            f"SELECT {_THEN}, state, problem, settings, notice, connected_by FROM connections"
            " ORDER BY rowid"
        ).fetchall()
        made = [
            save_connection(database, provider=provider, address="maya@northwind.io", name="Maya",
                            scopes=(), now=3.0)
            for provider in PROVIDER_NAMES
        ]  # fmt: skip

    assert kept == expected
    assert [row[0] for row in kept] == [hubspot.id, ramp.id]
    assert [connection.provider for connection in made] == list(PROVIDER_NAMES)
    assert set(VENDOR_MCP_APP_IDS) <= set(PROVIDER_NAMES)


def test_the_connections_tables_check_takes_every_provider_the_code_names(
    migrated_database: Path,
) -> None:
    """A provider the code names (a native connector's entry or an app's) that the last rebuild of
    the connections table doesn't take fails here, before any connection to it fails to save."""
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
