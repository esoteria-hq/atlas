"""Accounts as sign-in, profilectl and the builder keep them: one work email each, a profile
once one is built for it."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from atlas.gateway import accounts as accounts_store
from atlas.gateway.accounts import Accounts, EmailTaken, profile_name_for
from atlas.gateway.plans import PaidPlan, Plan, PlanStatus
from atlas.gateway.registry import PROFILE_NAME


@pytest.fixture
def accounts(tmp_path: Path) -> Accounts:
    store = Accounts(tmp_path / "accounts.db", now=lambda: 1_800_000_000.0)
    store.set_profile_token("priya", "priya-token")
    return store


def test_an_email_finds_its_account_whatever_its_case(accounts: Accounts) -> None:
    made = accounts.make_account(" Priya@Acme.com ")

    found = accounts.account_for_email("priya@acme.COM")

    assert found is not None
    assert (found.id, found.email, found.profile) == (made.id, "priya@acme.com", None)


def test_an_email_another_account_has_is_refused(accounts: Accounts) -> None:
    accounts.make_account("priya@acme.com")
    sam = accounts.make_account("sam@acme.com")

    with pytest.raises(EmailTaken):
        accounts.make_account("PRIYA@acme.com")
    with pytest.raises(EmailTaken):
        accounts.set_email(sam.id, "priya@acme.com")


def test_an_account_made_by_hand_for_a_profile_takes_its_email_later(accounts: Accounts) -> None:
    made = accounts.make_account(None, profile="priya")

    accounts.set_email(made.id, "priya@acme.com")

    found = accounts.account_of_profile("priya")
    assert found is not None and found.email == "priya@acme.com"


def test_a_built_profile_is_its_accounts(accounts: Accounts) -> None:
    made = accounts.make_account("priya@acme.com")

    accounts.give_profile(made.id, "priya")

    found = accounts.account_of_profile("priya")
    assert found is not None and found.id == made.id


def test_forgetting_a_profile_keeps_its_account_with_no_profile(accounts: Accounts) -> None:
    made = accounts.make_account("priya@acme.com", profile="priya")
    _, key = accounts.add_device(made.id, "desktop", "Priya's MacBook")

    accounts.forget_profile("priya")

    found = accounts.account_for_email("priya@acme.com")
    assert found is not None and found.profile is None
    assert accounts.device_for(key) is None


def test_the_gateway_and_the_builder_opening_a_new_store_at_once_both_get_it(
    tmp_path: Path,
) -> None:
    path = tmp_path / "accounts.db"

    with ThreadPoolExecutor(8) as pool:
        opened = [pool.submit(Accounts, path) for _ in range(8)]
        stores = [store.result() for store in opened]

    assert stores[0].make_account("priya@acme.com").email == "priya@acme.com"
    assert stores[-1].account_for_email("priya@acme.com") is not None


def test_a_paid_plan_from_before_own_key_plans_runs_on_atlas_key(tmp_path: Path) -> None:
    path = tmp_path / "accounts.db"
    before = sqlite3.connect(path)
    # A store migrated only through the first schema migration.
    before.executescript(accounts_store._MIGRATIONS[0])  # pyright: ignore[reportPrivateUsage] - an old store
    before.execute("INSERT INTO accounts (id, created_at) VALUES ('acc_1', 1)")
    before.execute(
        "INSERT INTO plans (account, kind, status, until, customer, subscription, started_at)"
        " VALUES ('acc_1', 'paid', 'active', 2, 'cus_1', 'sub_1', 1)"
    )
    before.execute("PRAGMA user_version = 1")
    before.commit()
    before.close()

    plan = Accounts(path).plans.of("acc_1")

    assert plan is not None and (plan.kind, plan.runs_on) == ("paid", "atlas-key")


def test_a_plan_keeps_what_it_runs_on_and_a_free_plan_always_runs_on_atlas_key(
    accounts: Accounts,
) -> None:
    account = accounts.make_account("priya@acme.com").id

    def paid(status: PlanStatus) -> Plan:
        return accounts.plans.set_paid(
            account,
            PaidPlan(
                customer="cus_1",
                subscription="sub_1",
                status=status,
                until=2.0,
                payment_failed_at=None,
                runs_on="own-key",
            ),
        )

    own, renewed = paid("active"), paid("past_due")
    free = accounts.plans.give_free(account, None)

    assert (own.runs_on, renewed.runs_on, free.runs_on) == ("own-key", "own-key", "atlas-key")


@pytest.mark.parametrize(
    ("email", "taken", "name"),
    [
        ("priya@acme.com", set[str](), "priya"),
        ("Priya.Shah+atlas@acme.com", set[str](), "priyashahatlas"),
        ("priya@acme.com", {"priya"}, "priya2"),
        ("priya@acme.com", {"priya", "priya2"}, "priya3"),
        ("9lives@acme.com", set[str](), "user9lives"),
        ("___@acme.com", set[str](), "user"),
        ("a" * 40 + "@acme.com", set[str](), "a" * 22),
    ],
)
def test_a_profile_name_is_made_from_the_email(email: str, taken: set[str], name: str) -> None:
    made = profile_name_for(email, taken.__contains__)

    assert made == name
    assert PROFILE_NAME.fullmatch(made)
