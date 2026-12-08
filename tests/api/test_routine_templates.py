"""Routines to start from, on the engine (routine.templates)."""

from contextlib import closing
from typing import Any

from atlas.store.connections import save_connection
from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.store.rolodex_page_records import company, keep
from tests.store.test_routine_suggestions import client, deal

# Every template, in the order the composer lists them.
EVERY = [
    "replies-i-owe",
    "meeting-prep",
    "week-ahead",
    "pipeline-recap",
    "deals-gone-quiet",
    "customer-check-ins",
    "overnight-prospecting",
    "account-news",
    "manager-one-on-one-prep",
    "companies-to-contact",
    "open-pull-requests",
    "linear-triage",
]


def connect_app(provider: str) -> None:
    with closing(connect()) as database:
        save_connection(
            database, provider=provider, address="maya@northwind.io", name="Maya", scopes=(), now=0
        )
        database.commit()


def templates(rpc: Rpc) -> dict[str, dict[str, Any]]:
    return {t["id"]: t for t in rpc.call("routine.templates")["templates"]}


def fitting(rpc: Rpc) -> list[str]:
    return [t["id"] for t in rpc.call("routine.templates")["templates"] if t["fits"]]


def test_a_template_fits_once_every_app_it_needs_is_connected(rpc: Rpc) -> None:
    assert list(templates(rpc)) == EVERY
    assert fitting(rpc) == ["account-news", "companies-to-contact"]

    connect_app("google")
    assert fitting(rpc) == [
        t for t in EVERY if t not in {"pipeline-recap", "open-pull-requests", "linear-triage"}
    ]

    connect_app("hubspot")
    assert fitting(rpc) == [t for t in EVERY if t not in {"open-pull-requests", "linear-triage"}]

    connect_app("github")
    connect_app("linear")
    assert fitting(rpc) == EVERY


def test_each_template_says_what_it_needs(rpc: Rpc) -> None:
    assert {id_: t["needs"] for id_, t in templates(rpc).items()} == {
        "replies-i-owe": ["email"],
        "meeting-prep": ["calendar", "email"],
        "week-ahead": ["calendar"],
        "pipeline-recap": ["crm"],
        "deals-gone-quiet": ["email"],
        "customer-check-ins": ["email"],
        "overnight-prospecting": ["email"],
        "account-news": [],
        "manager-one-on-one-prep": ["calendar"],
        "companies-to-contact": [],
        "open-pull-requests": ["github"],
        "linear-triage": ["linear"],
    }


def uses(rpc: Rpc) -> dict[str, Any]:
    every = templates(rpc)
    return {id_: every[id_]["uses"] for id_ in ("meeting-prep", "pipeline-recap", "account-news")}


def test_uses_names_the_connected_app_serving_each_need(rpc: Rpc) -> None:
    assert uses(rpc) == {
        "meeting-prep": "Calendar, Email",
        "pipeline-recap": "CRM",
        "account-news": None,
    }

    connect_app("microsoft")
    connect_app("hubspot")

    assert uses(rpc) == {
        "meeting-prep": "Calendar, Outlook",
        "pipeline-recap": "HubSpot",
        "account-news": None,
    }


def test_gmail_serves_the_mail_a_template_uses(rpc: Rpc) -> None:
    connect_app("google")

    assert templates(rpc)["meeting-prep"]["uses"] == "Calendar, Gmail"


def test_a_template_carries_its_suggestion_while_that_holds(rpc: Rpc) -> None:
    every = templates(rpc)
    assert (every["account-news"]["suggestion"], every["meeting-prep"]["suggestion"]) == (
        None,
        None,
    )

    keep(company("Fabrikam", relationship="client"))

    suggestion = templates(rpc)["account-news"]["suggestion"]
    assert (suggestion["id"], suggestion["evidence"]) == (
        "account-news",
        "You have open deals or clients at Fabrikam.",
    )


def test_a_template_atlas_also_suggests_says_its_instruction_with_when_it_runs_in_front(
    rpc: Rpc,
) -> None:
    keep(company("Fabrikam", relationship="client"))

    news = templates(rpc)["account-news"]
    suggestion = news["suggestion"]
    said = " ".join(suggestion["instruction"].split())

    assert (news["name"], news["schedule"]) == (suggestion["name"], suggestion["schedule"])
    assert news["instruction"] == f"Every Monday at 7 am, {said[0].lower()}{said[1:]}"
    assert news["instruction"].startswith(
        "Every Monday at 7 am, check my key accounts, the companies where I have an open deal"
    )


def test_each_template_says_when_it_runs_and_what_you_get(rpc: Rpc) -> None:
    recap = templates(rpc)["pipeline-recap"]

    assert (recap["name"], recap["schedule"], recap["description"]) == (
        "Pipeline recap",
        "0 8 * * 1",
        "Mondays at 8 am, what changed in your pipeline last week: deals moved, won or lost, and"
        " the ones that slipped.",
    )
    assert recap["instruction"].startswith("Every Monday at 8 am, recap last week's pipeline")


def test_deals_gone_quiet_carries_deals_gone_colds_suggestion_while_that_holds(rpc: Rpc) -> None:
    assert templates(rpc)["deals-gone-quiet"]["suggestion"] is None

    keep(
        client("Elena Ruiz", 14),
        company("Contoso", deals=[deal("Contoso renewal", "replied", "people/elena-ruiz")]),
    )

    suggestion = templates(rpc)["deals-gone-quiet"]["suggestion"]
    assert (suggestion["id"], suggestion["name"]) == ("deals-gone-cold", "Deals gone cold")


def test_meeting_prep_names_the_pre_meeting_brief_as_doing_its_work(rpc: Rpc) -> None:
    every = templates(rpc)

    assert {id_ for id_, t in every.items() if t.get("done_by")} == {"meeting-prep"}
    assert every["meeting-prep"]["done_by"] == "brief:pre"
