"""Each app with events describes how its items look on an Atlas card's about line (app, title,
state, people, link), built from what the app sent; any other app shows its app, title and link."""

from typing import get_args

from atlas.proactive.declared_sources import CAPABILITIES, CRM
from atlas.store import app_items
from atlas.store.observations import Observation, ObservationSource

# Every app Atlas hears events from, as the card-system spec lists them (decision 3).
EVENT_APPS = {
    "gmail",
    "outlook",
    "google_calendar",
    "outlook_calendar",
    "slack",
    "linear",
    "github",
    "notion",
    "figma",
    "hubspot",
    "salesforce",
    "pipedrive",
    "stripe",
    "quickbooks",
    "xero",
    "ramp",
    "brex",
    "mercury",
    "imessage",
    "apple_notes",
}


def observed(source: ObservationSource, resource: str, context: dict[str, object]) -> Observation:
    return Observation(source, "connection-1", resource, "v1", 0.0, context)


def test_every_app_with_events_has_a_description() -> None:
    declared = {c.provider for c in CAPABILITIES if c.provider in CRM or c.finance}
    missing = (EVENT_APPS | declared) - set(app_items.DESCRIPTIONS)
    assert not missing, f"Apps with events and no description of their items: {sorted(missing)}"


def test_every_source_names_its_app() -> None:
    for source in get_args(ObservationSource.__value__):
        assert app_items.app_of(observed(source, "r", {}), "google") is not None or source in (
            app_items.NO_ITEM
        ), source


def test_a_linear_issue_reads_with_its_identifier_state_assignee_and_link() -> None:
    issue = {
        "identifier": "ENG-412",
        "title": "API key for staging",
        "url": "https://linear.app/acme/issue/ENG-412",
        "state": {"name": "In Progress"},
        "assignee": {"name": "Rosa Lima"},
    }
    item = app_items.describe(
        observed("linear.issue", "issue-1", {"current_issue": {"issue": issue}}), "linear", None
    )
    assert item == app_items.AppItem(
        "Linear",
        "ENG-412 · API key for staging",
        "In Progress",
        ("Rosa Lima",),
        "https://linear.app/acme/issue/ENG-412",
        "ENG-412",
    )


def test_a_gmail_thread_reads_with_its_subject_sender_and_link() -> None:
    message = {
        "thread_id": "thread-9",
        "subject": "Pilot PO",
        "sender": {"address": "buyer@customer.com", "name": "Dana Buyer"},
        "to": [{"address": "rep@acme.com", "name": ""}],
        "cc": [],
    }
    item = app_items.describe(
        observed("mail.changed", "m-1", {"provider": "google", "message": message}),
        "google",
        "rep@acme.com",
    )
    assert item is not None
    assert (item.app, item.title, item.people) == ("Gmail", "Pilot PO", ("Dana Buyer",))
    # As a sent Gmail links to its thread (`atlas.item_links.gmail`).
    assert item.link == "https://mail.google.com/mail/?authuser=rep%40acme.com#all/thread-9"


def test_an_email_is_named_on_the_about_line_by_its_subject() -> None:
    """Live 2026-11-25 a card from an invoice email read only "Gmail", as if from no email in
    particular: the about line names an item by its app and short reference (`ref`)."""

    def read(message: dict[str, object]) -> app_items.AppItem | None:
        observation = observed("mail.changed", "m-1", {"provider": "google", "message": message})
        return app_items.describe(observation, "google", "sam@acme.com")

    sender = {"address": "billing@northwind.example", "name": "Northwind Billing"}
    invoice = read({"thread_id": "t-1", "subject": "Your renewal invoice", "sender": sender})
    untitled = read({"thread_id": "t-2", "subject": "", "sender": sender})
    assert invoice is not None and invoice.ref == "Your renewal invoice"
    # An email with no subject is named by who sent it.
    assert untitled is not None and untitled.ref == "Northwind Billing"


def test_a_crm_deal_reads_with_its_stage() -> None:
    deal = {"name": "Acme pilot", "stage": "proposal", "stage_label": "Proposal sent"}
    item = app_items.describe(
        observed(
            "business.changed",
            "crm:deals:42",
            {"provider": "hubspot", "current_record": deal},
        ),
        "hubspot",
        None,
    )
    assert item is not None
    assert (item.app, item.title, item.state) == ("HubSpot", "Acme pilot", "Proposal sent")


def test_a_crm_record_links_where_a_changed_one_does() -> None:
    """The about line's CRM links are the approved card's (`atlas.item_links.crm_record`)."""
    for provider, address, resource, link in [
        ("hubspot", "4421", "crm:deals:42", "https://app.hubspot.com/contacts/4421/deal/42"),
        (
            "salesforce",
            "https://northwind.my.salesforce.com",
            "crm:Lead:00Q1",
            "https://northwind.my.salesforce.com/lightning/r/Lead/00Q1/view",
        ),
        (
            "pipedrive",
            "https://northwind.pipedrive.com",
            "crm:persons:5",
            "https://northwind.pipedrive.com/person/5",
        ),
    ]:
        record = {"name": "Acme pilot"}
        item = app_items.describe(
            observed(
                "business.changed", resource, {"provider": provider, "current_record": record}
            ),
            provider,
            address,
        )
        assert item is not None
        assert item.link == link


def test_an_app_with_no_description_shows_its_app_title_and_link() -> None:
    record = {"name": "Q3 sweep", "url": "https://app.n8n.cloud/workflow/7"}
    item = app_items.describe(
        observed(
            "declared.changed",
            "n8n.execution:7:12",
            {"provider": "n8n", "current_record": record},
        ),
        "n8n",
        None,
    )
    assert item == app_items.AppItem(
        "n8n", "Q3 sweep", None, (), "https://app.n8n.cloud/workflow/7"
    )
