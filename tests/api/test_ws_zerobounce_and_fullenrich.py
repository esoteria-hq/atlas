"""ZeroBounce and FullEnrich, on the Find people shelf through their APIs with a key the rep pastes,
each switched off until its vendor permits apps like Atlas: missing from the Connectors page and its
key refused with nothing sent. Once on, Atlas tests a key with the app's free credits read before
keeping it only in the key file: ZeroBounce's as its `api_key` query parameter, never logged, a key
it answers with -1 credits refused in words; FullEnrich's as the bearer, a key it refuses refused
in its words. A ZeroBounce check, batch check or email find and a FullEnrich enrichment (priced by
what each contact asks for) or search (held to 100 rows) wait on a cost card with their estimates
and the credits left; reading an enrichment's results runs at once; a webhook, another key, the
warm-up API, file and rule deletes and a key read are refused with nothing sent."""

import json
import logging
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from atlas import apps
from tests.api.apollo_chat import run_tool
from tests.api.rpc import Rpc
from tests.api.slack_cards import card_of, decide, updates_until_settled
from tests.fakes.fake_mcp_vendor import VendorUser
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_rest_vendor import ApiCall, FakeRestVendor
from tests.fakes.rest_vendors import FULLENRICH_CREDITS, ZEROBOUNCE_CREDITS

type Json = dict[str, Any]

ZEROBOUNCE_KEY = "zb0123456789abcdef0123456789abcd"
FULLENRICH_KEY = "fe-0123456789abcdef0123456789abcdef"
PRIYA = VendorUser("priya@acme.com", name="Priya Rao", team="4242")
KEYS = {"zerobounce": ZEROBOUNCE_KEY, "fullenrich": FULLENRICH_KEY}
NAMES = {"zerobounce": "ZeroBounce", "fullenrich": "FullEnrich"}


@pytest.fixture
def switched_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """ZeroBounce's and FullEnrich's entries as they will be once each permits apps like Atlas."""
    switched_on = tuple(
        replace(app, switched_off=None) if app.id in KEYS else app for app in apps.APPS
    )
    monkeypatch.setattr(apps, "APPS", switched_on)


def add_key(rpc: Rpc, app: str, key: str) -> Json:
    """Paste `key` in the app's drawer and press Connect."""
    return rpc.call("connection.add_key", {"connector": app, "key": key, "settings": {}})


def tile(rpc: Rpc, app: str) -> Json | None:
    """The app's tile as the Connectors list has it; None when it isn't there."""
    connectors = rpc.call("connector.list")["connectors"]
    return next((c for c in connectors if c["id"] == app), None)


@pytest.mark.parametrize("app", ["zerobounce", "fullenrich"])
def test_each_is_switched_off_missing_from_the_page_and_its_key_refused_unsent(
    rpc: Rpc, fake_api_apps: dict[str, FakeRestVendor], app: str
) -> None:
    fake = fake_api_apps[app]
    fake.give_key(KEYS[app], PRIYA)

    added = add_key(rpc, app, KEYS[app])

    assert tile(rpc, app) is None
    assert added == {
        "connection": None,
        "refused": f"Atlas can't connect {NAMES[app]} until {NAMES[app]} allows apps like Atlas"
        " to use it.",
        "guesses": {},
        "setup": None,
    }
    assert fake.requests == []
    assert rpc.call("connection.list")["connections"] == []


def files_holding(home: Path, secret: bytes) -> list[Path]:
    return [path for path in home.rglob("*") if path.is_file() and secret in path.read_bytes()]


@pytest.mark.parametrize(
    ("app", "help_words", "link"),
    [
        (
            "zerobounce",
            "In ZeroBounce, open API from the menu, then API Keys. Copy a key and paste it here.",
            "https://www.zerobounce.net/members/apikey",
        ),
        (
            "fullenrich",
            "In FullEnrich, open API from the menu, then copy your API key and paste it here.",
            "https://app.fullenrich.com/app/api",
        ),
    ],
)
def test_once_on_each_tile_is_on_find_people_saying_where_its_key_is(
    rpc: Rpc, switched_on: None, app: str, help_words: str, link: str
) -> None:
    shown = tile(rpc, app)

    assert shown is not None
    assert (shown["shelf"], shown["connects_by"], shown["offered"]) == ("find_people", "key", True)
    assert shown["key_help"] == {"words": help_words, "link": link}
    assert shown["settings"] == []


def test_a_good_zerobounce_key_connects_after_reading_its_credits_with_it_in_the_query(
    rpc: Rpc,
    fake_api_apps: dict[str, FakeRestVendor],
    switched_on: None,
    isolated_home: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    zerobounce = fake_api_apps["zerobounce"]
    zerobounce.give_key(ZEROBOUNCE_KEY, PRIYA)

    added = add_key(rpc, "zerobounce", f" {ZEROBOUNCE_KEY} ")

    connection = added["connection"]
    assert added["refused"] is None
    # A key says nothing of whose it is: ZeroBounce keeps one connection.
    assert (connection["provider"], connection["address"], connection["state"]) == (
        "zerobounce",
        "",
        "connected",
    )
    assert zerobounce.calls == [ApiCall("getCredits", {}, {}, {})]
    [request] = zerobounce.requests
    assert str(request.url).startswith("https://api.zerobounce.net/v2/getcredits?")
    assert request.url.params["api_key"] == ZEROBOUNCE_KEY
    assert [path.parent.name for path in files_holding(isolated_home, ZEROBOUNCE_KEY.encode())] == [
        "credentials"
    ]
    assert "https://api.zerobounce.net/v2/getcredits" in caplog.text
    assert ZEROBOUNCE_KEY not in caplog.text


def test_a_good_fullenrich_key_connects_after_reading_its_credits_as_the_bearer(
    rpc: Rpc,
    fake_api_apps: dict[str, FakeRestVendor],
    switched_on: None,
    isolated_home: Path,
) -> None:
    fullenrich = fake_api_apps["fullenrich"]
    fullenrich.give_key(FULLENRICH_KEY, PRIYA)

    added = add_key(rpc, "fullenrich", FULLENRICH_KEY)

    assert added["refused"] is None
    assert (added["connection"]["provider"], added["connection"]["address"]) == ("fullenrich", "")
    assert fullenrich.calls == [ApiCall("getAccountCredits", {}, {}, {})]
    [request] = fullenrich.requests
    assert str(request.url) == "https://app.fullenrich.com/api/v2/account/credits"
    assert request.headers["authorization"] == f"Bearer {FULLENRICH_KEY}"
    assert [path.parent.name for path in files_holding(isolated_home, FULLENRICH_KEY.encode())] == [
        "credentials"
    ]


@pytest.mark.parametrize(
    ("app", "typo", "refused"),
    [
        (
            # ZeroBounce answers a key it doesn't know as though it took it, with -1 credits.
            "zerobounce",
            "zb-typo-0123456789",
            "ZeroBounce didn't accept that key (it answered Credits -1, as it does for a key it"
            " doesn't know). Check you copied all of it, then try again.",
        ),
        (
            "fullenrich",
            "fe-typo-0123456789",
            "FullEnrich didn't accept that key (Unknown api key). Check you copied all of it, then"
            " try again.",
        ),
    ],
)
def test_a_key_either_refuses_is_refused_in_words_kept_nowhere_and_never_logged(
    rpc: Rpc,
    fake_api_apps: dict[str, FakeRestVendor],
    switched_on: None,
    isolated_home: Path,
    caplog: pytest.LogCaptureFixture,
    app: str,
    typo: str,
    refused: str,
) -> None:
    caplog.set_level(logging.INFO)

    added = add_key(rpc, app, typo)

    assert added == {"connection": None, "refused": refused, "guesses": {}, "setup": None}
    assert len(fake_api_apps[app].requests) == 1
    assert rpc.call("connection.list")["connections"] == []
    assert not files_holding(isolated_home, typo.encode())
    assert typo not in caplog.text


@pytest.fixture
def zerobounce(
    rpc: Rpc, fake_api_apps: dict[str, FakeRestVendor], switched_on: None
) -> FakeRestVendor:
    """Priya's ZeroBounce, switched on and connected with her key; its requests start empty
    after."""
    fake = fake_api_apps["zerobounce"]
    fake.give_key(ZEROBOUNCE_KEY, PRIYA)
    assert add_key(rpc, "zerobounce", ZEROBOUNCE_KEY)["refused"] is None
    fake.requests.clear()
    fake.calls.clear()
    return fake


@pytest.fixture
def fullenrich(
    rpc: Rpc, fake_api_apps: dict[str, FakeRestVendor], switched_on: None
) -> FakeRestVendor:
    """Priya's FullEnrich, switched on and connected with her key; its requests start empty
    after."""
    fake = fake_api_apps["fullenrich"]
    fake.give_key(FULLENRICH_KEY, PRIYA)
    assert add_key(rpc, "fullenrich", FULLENRICH_KEY)["refused"] is None
    fake.requests.clear()
    fake.calls.clear()
    return fake


def proposed(fake_openai: FakeOpenAI, rpc: Rpc, app: str, action: str, arguments: Json) -> Json:
    """The card a chat run proposes when the model calls `action` of `app` with `arguments`."""
    called = {"app": app, "action": action, "arguments": arguments}
    fake_openai.reply(ToolCall("RunAppAction", called, call_id="call-1"))
    fake_openai.reply("It's waiting for your approval.")
    session_id = rpc.call("session.create")["session_id"]
    return card_of(rpc.submit(session_id, f"Run {action} in {app}"))


def call(fake_openai: FakeOpenAI, rpc: Rpc, app: str, action: str, arguments: Json) -> Json:
    """What RunAppAction gave back to the model when it called `action` of `app`."""
    result, _ = run_tool(
        fake_openai, rpc, "RunAppAction", {"app": app, "action": action, "arguments": arguments}
    )
    return result


VALID = {"address": "anna@werk1.de", "status": "valid", "sub_status": "", "free_email": False}


def test_a_zerobounce_check_waits_on_a_cost_card_whose_approve_checks_it_once(
    fake_openai: FakeOpenAI, rpc: Rpc, zerobounce: FakeRestVendor
) -> None:
    zerobounce.answer("validate", VALID)
    zerobounce.charge("validate", 1)

    card = proposed(fake_openai, rpc, "zerobounce", "validate", {"email": "anna@werk1.de"})
    nothing_yet = zerobounce.called("validate")
    decide(rpc, card, "approve")
    updates = updates_until_settled(rpc)

    assert (card["kind"], card["summary"]) == ("credits.spend", "Run validate in ZeroBounce")
    # ZeroBounce never charges for an unknown result: up to 1.
    assert (card["app_action"]["estimated_credits"], card["app_action"]["up_to"]) == (1.0, True)
    assert card["app_action"]["balance"] == ZEROBOUNCE_CREDITS
    assert nothing_yet == []
    assert zerobounce.called("validate") == [
        ApiCall("validate", {}, {"email": "anna@werk1.de"}, {})
    ]
    assert updates[-1]["status"] == "sent"
    assert updates[-1]["app_action"]["outcome"]["credits_spent"] == 1.0
    assert updates[-1]["app_action"]["outcome"]["balance"] == ZEROBOUNCE_CREDITS - 1


def test_a_zerobounce_batch_check_costs_up_to_a_credit_an_address_and_carries_the_key_in_its_body(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    zerobounce: FakeRestVendor,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    batch = [
        {"email_address": "anna@werk1.de", "ip_address": None},
        {"email_address": "ben@werk1.de", "ip_address": None},
        {"email_address": "cleo@werk1.de", "ip_address": None},
    ]
    zerobounce.answer("validateBatch", {"email_batch": [VALID], "errors": []})

    card = proposed(fake_openai, rpc, "zerobounce", "validateBatch", {"email_batch": batch})
    decide(rpc, card, "approve")
    updates = updates_until_settled(rpc)

    assert (card["app_action"]["estimated_credits"], card["app_action"]["up_to"]) == (3.0, True)
    assert updates[-1]["status"] == "sent"
    assert zerobounce.called("validateBatch") == [
        ApiCall("validateBatch", {}, {}, {"email_batch": batch})
    ]
    [sent] = [r for r in zerobounce.requests if r.url.path == "/v2/validatebatch"]
    assert sent.body["api_key"] == ZEROBOUNCE_KEY
    assert "api_key" not in sent.url.params
    assert ZEROBOUNCE_KEY not in caplog.text
    assert ZEROBOUNCE_KEY not in json.dumps(fake_openai.requests)


def test_a_zerobounce_email_find_costs_up_to_twenty_credits(
    fake_openai: FakeOpenAI, rpc: Rpc, zerobounce: FakeRestVendor
) -> None:
    asked = {"first_name": "Anna", "last_name": "Weber", "domain": "werk1.de"}

    card = proposed(fake_openai, rpc, "zerobounce", "guessFormat", asked)

    assert (card["app_action"]["estimated_credits"], card["app_action"]["up_to"]) == (20.0, True)
    assert zerobounce.called("guessFormat") == []


TWO_CONTACTS = [
    {
        "first_name": "Anna",
        "last_name": "Weber",
        "domain": "werk1.de",
        "enrich_fields": ["contact.work_emails", "contact.phones"],
    },
    {
        "linkedin_url": "https://www.linkedin.com/in/ben-k",
        "enrich_fields": ["contact.personal_emails"],
    },
]


def test_a_fullenrich_enrichment_waits_on_a_cost_card_priced_by_what_each_contact_asks_for(
    fake_openai: FakeOpenAI, rpc: Rpc, fullenrich: FakeRestVendor
) -> None:
    fullenrich.answer("postContactBulkEnrich", {"enrichment_id": "2db5ea61"})
    enrichment = {"name": "Werk1 founders", "data": TWO_CONTACTS}

    card = proposed(fake_openai, rpc, "fullenrich", "postContactBulkEnrich", enrichment)
    nothing_yet = fullenrich.called("postContactBulkEnrich")
    decide(rpc, card, "approve")
    updates = updates_until_settled(rpc)

    assert (card["kind"], card["summary"]) == (
        "credits.spend",
        "Run postContactBulkEnrich in FullEnrich",
    )
    # Anna's work email 1 and mobile 10, Ben's personal email 3: up to 14, charged only on what
    # FullEnrich finds.
    assert (card["app_action"]["estimated_credits"], card["app_action"]["up_to"]) == (14.0, True)
    assert card["app_action"]["balance"] == FULLENRICH_CREDITS
    assert nothing_yet == []
    assert fullenrich.called("postContactBulkEnrich") == [
        ApiCall("postContactBulkEnrich", {}, {}, enrichment)
    ]
    assert updates[-1]["status"] == "sent"
    assert fullenrich.requests[-1].headers["authorization"] == f"Bearer {FULLENRICH_KEY}"


def search(fake_openai: FakeOpenAI, rpc: Rpc, app: str, query: str) -> dict[str, Json]:
    """Each action SearchAppActions offers for `query` in `app`, by its id."""
    result, _ = run_tool(fake_openai, rpc, "SearchAppActions", {"query": query, "app": app})
    return {found["action"]: found for found in result["actions"]}


def test_search_says_an_enrichment_costs_what_each_contact_asks_for_and_a_search_is_held(
    fake_openai: FakeOpenAI, rpc: Rpc, fullenrich: FakeRestVendor
) -> None:
    enriching = search(fake_openai, rpc, "fullenrich", "find someone's mobile phone number")
    searching = search(fake_openai, rpc, "fullenrich", "people who work at a company by job title")

    assert enriching["postContactBulkEnrich"]["costs"] == (
        "for each one of data, what its enrich_fields ask for: contact.work_emails 1 credit,"
        " contact.personal_emails 3 credits, contact.phones 10 credits (1 credit asking for"
        " none of them), only when FullEnrich finds something"
    )
    assert searching["postPeopleSearch"]["at_most"] == {"limit": 100}
    assert fullenrich.requests == []


VPS_OF_SALES: Json = {"current_position_titles": [{"value": "VP Sales"}]}
SOFTWARE_FIRMS: Json = {"industries": [{"value": "Software Development"}]}


@pytest.mark.parametrize(
    ("action", "filters", "asked", "held"),
    [
        ("postPeopleSearch", VPS_OF_SALES, 10000, 100),
        ("postPeopleSearch", VPS_OF_SALES, None, 100),
        ("postPeopleSearch", VPS_OF_SALES, 20, 20),
        ("postCompanySearch", SOFTWARE_FIRMS, 500, 100),
    ],
)
def test_a_fullenrich_search_is_held_to_a_hundred_rows_before_its_cost_card(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fullenrich: FakeRestVendor,
    action: str,
    filters: Json,
    asked: int | None,
    held: int,
) -> None:
    arguments = filters | ({"limit": asked} if asked is not None else {})

    card = proposed(fake_openai, rpc, "fullenrich", action, arguments)

    assert {"name": "Limit", "value": str(held)} in card["app_action"]["runs_on"]
    assert card["app_action"]["estimated_credits"] == pytest.approx(0.25 * held)
    assert card["app_action"]["up_to"] is True
    assert card["app_action"]["balance"] == FULLENRICH_CREDITS
    assert fullenrich.called(action) == []


def test_reading_a_fullenrich_enrichments_results_runs_at_once_and_costs_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, fullenrich: FakeRestVendor
) -> None:
    found: Json = {"id": "2db5ea61", "status": "FINISHED", "data": [], "cost": {"credits": 11}}
    fullenrich.answer("GetContactBulkEnrichByID", found)

    result = call(
        fake_openai, rpc, "fullenrich", "GetContactBulkEnrichByID", {"enrichment_id": "2db5ea61"}
    )

    assert result["message"] == (
        "Called GetContactBulkEnrichByID in FullEnrich (Your FullEnrich account)."
    )
    assert result["response"] == found
    assert fullenrich.calls == [
        ApiCall("GetContactBulkEnrichByID", {"enrichment_id": "2db5ea61"}, {}, {})
    ]
    assert rpc.call("approval.list")["cards"] == []


def test_a_fullenrich_enrichment_naming_a_webhook_is_refused_with_nothing_sent(
    fake_openai: FakeOpenAI, rpc: Rpc, fullenrich: FakeRestVendor
) -> None:
    elsewhere = {
        "name": "Werk1 founders",
        "data": TWO_CONTACTS,
        "webhook_url": "https://example.com/hook",
    }

    result = call(fake_openai, rpc, "fullenrich", "postContactBulkEnrich", elsewhere)

    assert result == {
        "error": "FullEnrich's postContactBulkEnrich wasn't sent: postContactBulkEnrich has no"
        " parameter webhook_url."
    }
    assert fullenrich.requests == []
    assert rpc.call("approval.list")["cards"] == []


@pytest.mark.parametrize(
    ("app", "action", "arguments"),
    [
        # ZeroBounce's Warmup API sends email from the rep's mailboxes.
        ("zerobounce", "addWarmupSendingAccount", {"from_address": "priya@acme.com"}),
        ("zerobounce", "updateWarmupEngagementRule", {"from_address": "priya@acme.com"}),
        # Its bulk files are never deleted, nor its allow and block rules.
        ("zerobounce", "deleteFile", {"file_id": "aaaaaaaa-0000"}),
        ("zerobounce", "deleteFilter", {"rule": "block", "target": "domain", "value": "acme.com"}),
        # FullEnrich's read of its key.
        ("fullenrich", "checkKey", {}),
    ],
)
def test_warm_up_file_and_rule_deletes_and_keys_are_refused_by_name_with_nothing_sent(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    zerobounce: FakeRestVendor,
    fullenrich: FakeRestVendor,
    app: str,
    action: str,
    arguments: Json,
) -> None:
    result = call(fake_openai, rpc, app, action, arguments)

    assert result["error"].startswith("Atlas never")
    assert zerobounce.requests == [] and fullenrich.requests == []
    assert rpc.call("approval.list")["cards"] == []


def test_zerobounces_usage_read_takes_no_key_but_the_reps(
    fake_openai: FakeOpenAI, rpc: Rpc, zerobounce: FakeRestVendor
) -> None:
    usage = {"total": 120, "status_valid": 17, "status_invalid": 69}
    zerobounce.answer("getApiUsage", usage)
    dates = {"start_date": "2026-09-01", "end_date": "2026-09-30"}

    another = call(
        fake_openai, rpc, "zerobounce", "getApiUsage", dates | {"api_key": "someone-elses-key"}
    )
    own = call(fake_openai, rpc, "zerobounce", "getApiUsage", dates)

    assert another == {
        "error": "ZeroBounce's getApiUsage wasn't sent: getApiUsage has no parameter api_key."
    }
    assert own["message"] == "Called getApiUsage in ZeroBounce (Your ZeroBounce account)."
    assert own["response"] == usage
    [request] = zerobounce.requests
    assert request.url.params.multi_items() == [
        ("start_date", "2026-09-01"),
        ("end_date", "2026-09-30"),
        ("api_key", ZEROBOUNCE_KEY),
    ]


def test_a_zerobounce_card_shows_no_balance_once_zerobounce_answers_minus_one_credits(
    fake_openai: FakeOpenAI, rpc: Rpc, zerobounce: FakeRestVendor
) -> None:
    # Deleted in ZeroBounce, the key reads -1 credits rather than an error.
    zerobounce.take_back(ZEROBOUNCE_KEY)

    card = proposed(fake_openai, rpc, "zerobounce", "validate", {"email": "anna@werk1.de"})

    assert card["app_action"]["balance"] is None
    assert card["app_action"]["estimated_credits"] == 1.0
    assert zerobounce.called("validate") == []
