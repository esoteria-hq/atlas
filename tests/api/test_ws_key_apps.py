"""The apps of the apps table the rep connects with a key they paste (Nutshell, Icypeas and
Coresignal), through the chat socket against a fake REST vendor serving each app's committed
catalogue: each tile says where its key is; Atlas tests a key with the free read its entry names,
keeps it only in the key file once that works, and refuses one the app refuses in the app's own
words, keeping nothing; Nutshell's login email travels with its key; each key goes as its app takes
it."""

import base64
import json
from pathlib import Path
from typing import Any

import pytest

from tests.api.apollo_chat import run_tool
from tests.api.rpc import Rpc
from tests.api.slack_cards import card_of, decide, updates_until_settled
from tests.fakes.fake_mcp_vendor import VendorUser
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_rest_vendor import ApiCall, FakeRestVendor
from tests.fakes.rest_vendors import CORESIGNAL_CREDITS

type Json = dict[str, Any]

CORESIGNAL_KEY = "cs0123456789abcdef0123456789abcd"
NUTSHELL_KEY = "0123456789abcdef0123456789abcdef01234567"
ICYPEAS_KEY = "icy-key-0123456789"
PRIYA = VendorUser("priya@acme.com", name="Priya Rao", team="4242")


def add_key(rpc: Rpc, connector: str, key: str, **settings: str) -> Json:
    """Paste `key` in the connector's drawer, with `settings` beside it, and press Connect."""
    given = {"connector": connector, "key": key, "settings": settings}
    return rpc.call("connection.add_key", given)


def listed(rpc: Rpc, connector: str) -> Json:
    """The connector as the Connectors list has it."""
    return next(c for c in rpc.call("connector.list")["connectors"] if c["id"] == connector)


def files_holding(home: Path, secret: bytes) -> list[Path]:
    return [path for path in home.rglob("*") if path.is_file() and secret in path.read_bytes()]


def basic(login: str, key: str) -> str:
    return "Basic " + base64.b64encode(f"{login}:{key}".encode()).decode()


def test_a_good_coresignal_key_connects_after_one_free_search_and_is_kept_only_in_the_key_file(
    rpc: Rpc,
    fake_api_apps: dict[str, FakeRestVendor],
    isolated_home: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    coresignal = fake_api_apps["coresignal"]
    coresignal.give_key(CORESIGNAL_KEY, PRIYA)

    added = add_key(rpc, "coresignal", CORESIGNAL_KEY)

    connection = added["connection"]
    assert added["refused"] is None
    assert (connection["provider"], connection["address"], connection["name"]) == (
        "coresignal",
        "",
        "",
    )
    assert connection["state"] == "connected"
    # A search costs Coresignal's credits nothing.
    assert coresignal.calls == [
        ApiCall("search_base_job_query", {}, {"items_per_page": "1"}, {"query": {"match_all": {}}})
    ]
    [request] = coresignal.requests
    assert request.headers["apikey"] == CORESIGNAL_KEY
    assert "authorization" not in request.headers
    assert listed(rpc, "coresignal")["connections"] == [connection]
    holding = files_holding(isolated_home, CORESIGNAL_KEY.encode())
    assert [path.parent.name for path in holding] == ["credentials"]
    assert CORESIGNAL_KEY not in caplog.text
    assert base64.b64encode(CORESIGNAL_KEY.encode()).decode() not in caplog.text


def test_a_key_coresignal_refuses_is_refused_in_its_words_and_nothing_is_kept(
    rpc: Rpc, fake_api_apps: dict[str, FakeRestVendor], isolated_home: Path
) -> None:
    coresignal = fake_api_apps["coresignal"]
    coresignal.give_key(CORESIGNAL_KEY, PRIYA)

    added = add_key(rpc, "coresignal", "cs-typo-0123456789")

    assert added == {
        "connection": None,
        "refused": "Coresignal didn't accept that key (Invalid API key). Check you copied all of"
        " it, then try again.",
        "guesses": {},
        "setup": None,
    }
    assert listed(rpc, "coresignal")["connections"] == []
    assert not files_holding(isolated_home, b"cs-typo-0123456789")


def test_coresignals_tile_is_on_the_research_shelf_saying_where_its_key_is(rpc: Rpc) -> None:
    coresignal = listed(rpc, "coresignal")

    assert (coresignal["shelf"], coresignal["connects_by"], coresignal["offered"]) == (
        "research",
        "key",
        True,
    )
    assert coresignal["key_help"] == {
        "words": "In Coresignal's dashboard, copy your key from API keys on its home page, and"
        " paste it here.",
        "link": "https://dashboard.coresignal.com",
    }
    assert coresignal["settings"] == []
    assert rpc.call("connection.list")["providers"].count("coresignal") == 0


def test_nutshells_login_email_travels_with_its_key_to_every_call_and_names_the_connection(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_api_apps: dict[str, FakeRestVendor]
) -> None:
    nutshell = fake_api_apps["nutshell"]
    nutshell.give_key(NUTSHELL_KEY, PRIYA)
    nutshell.answer("getListOfLeads", {"meta": {"instanceId": "4242"}, "leads": []})

    added = add_key(rpc, "nutshell", NUTSHELL_KEY, email=" Priya@Acme.com ")
    result, _ = run_tool(
        fake_openai, rpc, "RunAppAction", {"app": "nutshell", "action": "getListOfLeads"}
    )

    connection = added["connection"]
    assert (connection["provider"], connection["address"], connection["name"]) == (
        "nutshell",
        "priya@acme.com",
        "",
    )
    assert connection["settings"] == {"email": "Priya@Acme.com"}
    checked, called = nutshell.requests
    assert str(checked.url) == "https://app.nutshell.com/rest/stagesets"
    assert checked.headers["authorization"] == called.headers["authorization"]
    assert called.headers["authorization"] == basic("Priya@Acme.com", NUTSHELL_KEY)
    assert result["message"] == "Called getListOfLeads in Nutshell (priya@acme.com)."


def test_nutshell_keeps_a_connection_for_each_instance_a_login_connects(
    rpc: Rpc, fake_api_apps: dict[str, FakeRestVendor]
) -> None:
    nutshell = fake_api_apps["nutshell"]
    nutshell.give_key(NUTSHELL_KEY, PRIYA)
    nutshell.give_key("agency-key", VendorUser("priya@acme.com", team="5151"))

    first = add_key(rpc, "nutshell", NUTSHELL_KEY, email="priya@acme.com")["connection"]
    again = add_key(rpc, "nutshell", NUTSHELL_KEY, email="priya@acme.com")["connection"]
    other = add_key(rpc, "nutshell", "agency-key", email="priya@acme.com")["connection"]

    assert again["id"] == first["id"]
    assert other["id"] != first["id"]
    assert len(listed(rpc, "nutshell")["connections"]) == 2


def test_a_nutshell_key_with_another_login_is_refused_in_nutshells_words(
    rpc: Rpc, fake_api_apps: dict[str, FakeRestVendor]
) -> None:
    fake_api_apps["nutshell"].give_key(NUTSHELL_KEY, PRIYA)

    added = add_key(rpc, "nutshell", NUTSHELL_KEY, email="sam@acme.com")

    assert added["refused"] == (
        "Nutshell didn't accept that key with sam@acme.com (Invalid username or API key). Check"
        " both, then try again."
    )
    assert listed(rpc, "nutshell")["connections"] == []


def test_a_nutshell_key_without_its_login_email_is_refused_with_nothing_sent(
    rpc: Rpc, fake_api_apps: dict[str, FakeRestVendor]
) -> None:
    added = add_key(rpc, "nutshell", NUTSHELL_KEY)

    assert added["refused"] == "Fill in Your Nutshell login email."
    assert fake_api_apps["nutshell"].requests == []


def test_nutshells_tile_asks_its_login_email_beside_its_key(rpc: Rpc) -> None:
    nutshell = listed(rpc, "nutshell")

    assert (nutshell["shelf"], nutshell["connects_by"], nutshell["offered"]) == (
        "crm",
        "key",
        True,
    )
    assert nutshell["key_help"]["link"] == "https://app.nutshell.com/setup/api-key"
    assert nutshell["settings"] == [
        {
            "id": "email",
            "label": "Your Nutshell login email",
            "help": "Nutshell takes your key together with the email you sign in with.",
            "kind": "text",
            "choices": [],
            "asked": "with_key",
            "default": None,
            "secret": False,
        }
    ]


@pytest.fixture
def icypeas(rpc: Rpc, fake_api_apps: dict[str, FakeRestVendor]) -> FakeRestVendor:
    """Priya's Icypeas, connected with her key; its requests start empty after."""
    fake = fake_api_apps["icypeas"]
    fake.give_key(ICYPEAS_KEY, PRIYA)
    add_key(rpc, "icypeas", ICYPEAS_KEY)
    fake.requests.clear()
    fake.calls.clear()
    return fake


def proposed(fake_openai: FakeOpenAI, rpc: Rpc, app: str, action: str, arguments: Json) -> Json:
    """The card a chat run proposes when the model calls `action` of `app` with `arguments`."""
    rpc.settle_review_turns()
    call = {"app": app, "action": action, "arguments": arguments}
    fake_openai.reply(ToolCall("RunAppAction", call, call_id="call-1"))
    fake_openai.reply("It's waiting for your approval.")
    session_id = rpc.call("session.create")["session_id"]
    return card_of(rpc.submit(session_id, f"Run {action} in {app}"))


def test_an_icypeas_key_goes_as_the_whole_authorization_header(
    rpc: Rpc, fake_api_apps: dict[str, FakeRestVendor]
) -> None:
    icypeas = fake_api_apps["icypeas"]
    icypeas.give_key(ICYPEAS_KEY, PRIYA)

    added = add_key(rpc, "icypeas", ICYPEAS_KEY)

    assert added["connection"]["provider"] == "icypeas"
    assert icypeas.calls == [ApiCall("readSearches", {}, {}, {"mode": "single", "limit": 1})]
    assert icypeas.requests[0].headers["authorization"] == ICYPEAS_KEY


@pytest.mark.parametrize(
    ("action", "asked", "held"),
    [
        ("findPeople", {"size": 5000}, {"size": 100}),
        ("findPeople", None, {"size": 100}),
        ("findPeople", {"size": 20}, {"size": 20}),
        ("findCompanies", {"size": 200, "token": "page-2"}, {"size": 100, "token": "page-2"}),
    ],
)
def test_an_icypeas_people_or_company_search_is_held_to_a_hundred_rows_before_its_cost_card(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    icypeas: FakeRestVendor,
    action: str,
    asked: Json | None,
    held: Json,
) -> None:
    query = {"currentJobTitle": {"include": ["VP Sales"]}}
    arguments = {"query": query} | ({"pagination": asked} if asked is not None else {})

    card = proposed(fake_openai, rpc, "icypeas", action, arguments)

    assert card["summary"] == f"Run {action} in Icypeas"
    assert {"name": "Pagination", "value": json.dumps(held)} in card["app_action"]["runs_on"]
    assert card["app_action"]["estimated_credits"] == pytest.approx(0.02 * held["size"])
    assert card["app_action"]["up_to"] is True
    # Icypeas's credits are read with the rep's login email, which a key doesn't tell Atlas.
    assert card["app_action"]["balance"] is None
    assert icypeas.called(action) == []


@pytest.fixture
def coresignal(rpc: Rpc, fake_api_apps: dict[str, FakeRestVendor]) -> FakeRestVendor:
    """Priya's Coresignal, connected with her key, 300 of its credits used; its requests start
    empty after."""
    fake = fake_api_apps["coresignal"]
    fake.give_key(CORESIGNAL_KEY, PRIYA)
    add_key(rpc, "coresignal", CORESIGNAL_KEY)
    fake.used = 300
    fake.requests.clear()
    fake.calls.clear()
    return fake


def test_a_coresignal_search_runs_at_once_and_passes_on_where_the_next_page_starts(
    fake_openai: FakeOpenAI, rpc: Rpc, coresignal: FakeRestVendor
) -> None:
    coresignal.answer("search_base_companies", [101, 102])
    search = {"name": "Acme", "items_per_page": 2}

    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "coresignal", "action": "search_base_companies", "arguments": search},
    )

    assert result["message"] == (
        "Called search_base_companies in Coresignal (Your Coresignal account)."
    )
    assert result["response"]["items"] == [101, 102]
    assert result["response"]["credits_remaining"] == "11700"
    assert coresignal.calls == [
        ApiCall("search_base_companies", {}, {"items_per_page": "2"}, {"name": "Acme"})
    ]
    assert coresignal.requests[0].headers["apikey"] == CORESIGNAL_KEY


def test_a_coresignal_company_read_waits_on_a_cost_card_and_its_answer_says_the_credits_left(
    fake_openai: FakeOpenAI, rpc: Rpc, coresignal: FakeRestVendor
) -> None:
    coresignal.answer("read_multi_source_company", {"id": 42, "company_name": "Acme"})
    coresignal.charge("read_multi_source_company", 20)

    card = proposed(fake_openai, rpc, "coresignal", "read_multi_source_company", {"company_id": 42})
    nothing_yet = coresignal.called("read_multi_source_company")
    decide(rpc, card, "approve")
    updates = updates_until_settled(rpc)

    assert (card["kind"], card["summary"]) == (
        "credits.spend",
        "Run read_multi_source_company in Coresignal",
    )
    assert (card["app_action"]["estimated_credits"], card["app_action"]["up_to"]) == (20.0, True)
    assert card["app_action"]["balance"] is None
    assert "Coresignal didn't say how many credits you have left." in card["app_action"]["warnings"]
    assert nothing_yet == []
    [read] = coresignal.called("read_multi_source_company")
    assert read.path == {"company_id": "42"}
    assert updates[-1]["app_action"]["outcome"]["credits_spent"] is None
    assert updates[-1]["app_action"]["outcome"]["balance"] == CORESIGNAL_CREDITS - 320
    # Coresignal has no free read of the balance: a search for it may spend credits itself.
    assert coresignal.called("search_base_job_query") == []


def test_coresignals_next_card_shows_the_credits_the_last_approved_answer_said_as_of_then(
    fake_openai: FakeOpenAI, rpc: Rpc, coresignal: FakeRestVendor
) -> None:
    coresignal.answer("read_multi_source_company", {"id": 42, "company_name": "Acme"})
    coresignal.charge("read_multi_source_company", 20)
    first = proposed(
        fake_openai, rpc, "coresignal", "read_multi_source_company", {"company_id": 42}
    )
    decide(rpc, first, "approve")
    updates_until_settled(rpc)

    card = proposed(fake_openai, rpc, "coresignal", "read_multi_source_company", {"company_id": 7})
    decide(rpc, card, "approve")
    updates = updates_until_settled(rpc)

    assert card["app_action"]["balance"] == CORESIGNAL_CREDITS - 320
    assert card["app_action"]["warnings"] == [
        "That's your Coresignal balance as its answer gave it after the last action you approved"
        " there: it may have changed since."
    ]
    assert updates[-1]["app_action"]["outcome"]["balance"] == CORESIGNAL_CREDITS - 340
    assert coresignal.called("search_base_job_query") == []


def test_a_search_the_rep_ran_since_isnt_counted_as_the_next_approved_actions_spend(
    fake_openai: FakeOpenAI, rpc: Rpc, coresignal: FakeRestVendor
) -> None:
    coresignal.answer("read_multi_source_company", {"id": 42, "company_name": "Acme"})
    coresignal.answer("search_base_companies", [101, 102])
    coresignal.charge("read_multi_source_company", 20)
    # Coresignal deducts credits for a successful search too
    # (docs.coresignal.com/api-introduction/credits), which runs without a card.
    coresignal.charge("search_base_companies", 20)
    first = proposed(
        fake_openai, rpc, "coresignal", "read_multi_source_company", {"company_id": 42}
    )
    decide(rpc, first, "approve")
    updates_until_settled(rpc)
    search = {"app": "coresignal", "action": "search_base_companies", "arguments": {"name": "Acme"}}
    run_tool(fake_openai, rpc, "RunAppAction", search)

    card = proposed(fake_openai, rpc, "coresignal", "read_multi_source_company", {"company_id": 7})
    decide(rpc, card, "approve")
    updates = updates_until_settled(rpc)

    outcome = updates[-1]["app_action"]["outcome"]
    # The drop from the last approved answer's 11,680 is 40: the search's 20 and this read's.
    assert outcome["credits_spent"] is None
    assert "Coresignal didn't say how many credits were spent" in outcome["said"]
    assert outcome["balance"] == CORESIGNAL_CREDITS - 360


def test_after_an_approved_action_that_said_no_balance_coresignals_balance_is_unknown(
    fake_openai: FakeOpenAI, rpc: Rpc, coresignal: FakeRestVendor
) -> None:
    coresignal.answer("read_multi_source_company", {"id": 42, "company_name": "Acme"})
    coresignal.charge("read_multi_source_company", 20)
    first = proposed(
        fake_openai, rpc, "coresignal", "read_multi_source_company", {"company_id": 42}
    )
    decide(rpc, first, "approve")
    updates_until_settled(rpc)
    coresignal.fail("read_multi_source_company", 503)
    cut_off = proposed(
        fake_openai, rpc, "coresignal", "read_multi_source_company", {"company_id": 7}
    )
    decide(rpc, cut_off, "approve")
    updates_until_settled(rpc)

    card = proposed(fake_openai, rpc, "coresignal", "read_multi_source_company", {"company_id": 9})

    # The cut-off read may have spent: 11,680 from before it is no longer the balance.
    assert card["app_action"]["balance"] is None
    assert card["app_action"]["warnings"] == [
        "Coresignal didn't say how many credits you have left."
    ]


@pytest.fixture
def nutshell(rpc: Rpc, fake_api_apps: dict[str, FakeRestVendor]) -> FakeRestVendor:
    """Priya's Nutshell, connected with her key and login email; its requests start empty after."""
    fake = fake_api_apps["nutshell"]
    fake.give_key(NUTSHELL_KEY, PRIYA)
    add_key(rpc, "nutshell", NUTSHELL_KEY, email="priya@acme.com")
    fake.requests.clear()
    fake.calls.clear()
    return fake


def test_renaming_a_nutshell_lead_sends_its_json_patch_at_once_when_the_rep_asks(
    fake_openai: FakeOpenAI, rpc: Rpc, nutshell: FakeRestVendor
) -> None:
    patch = [{"op": "replace", "path": "/leads/0/name", "value": "Acme renewal"}]

    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {
            "app": "nutshell",
            "action": "updateLead",
            "arguments": {"id": "12-leads", "operations": patch},
        },
    )

    assert result["message"] == "Done: updateLead in Nutshell (priya@acme.com)."
    [request] = nutshell.requests
    assert (request.method, str(request.url)) == (
        "PATCH",
        "https://app.nutshell.com/rest/leads/12-leads",
    )
    assert request.headers["content-type"] == "application/json-patch+json"
    assert request.headers["authorization"] == basic("priya@acme.com", NUTSHELL_KEY)
    assert [call.body for call in nutshell.called("updateLead")] == [patch]


def test_a_nutshell_lead_search_sends_its_filter_as_nutshell_reads_one(
    fake_openai: FakeOpenAI, rpc: Rpc, nutshell: FakeRestVendor
) -> None:
    run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {
            "app": "nutshell",
            "action": "getListOfLeads",
            "arguments": {"filter": {"status": "open", "tags": ["vip", "q4"]}, "page[limit]": 5},
        },
    )

    [request] = nutshell.requests
    assert request.url.params.multi_items() == [
        ("filter[status]", "open"),
        ("filter[tags][]", "vip"),
        ("filter[tags][]", "q4"),
        ("page[limit]", "5"),
    ]


def test_nutshell_never_deletes_or_changes_schema_and_nothing_is_sent(
    fake_openai: FakeOpenAI, rpc: Rpc, nutshell: FakeRestVendor
) -> None:
    for action in ("deleteLead", "createLeadsCustomField"):
        result, _ = run_tool(
            fake_openai,
            rpc,
            "RunAppAction",
            {"app": "nutshell", "action": action, "arguments": {"id": "12-leads"}},
        )
        assert result == {
            "error": f"Atlas never runs Nutshell's {action}. Tell the user they can do it in"
            " Nutshell themselves."
        }
    assert nutshell.requests == []


def test_nutshell_owner_directory_is_readable_without_credentials(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    nutshell: FakeRestVendor,
) -> None:
    nutshell.answer(
        "getListOfUsers", {"users": [{"id": "u1", "name": "Rep", "api_key": "private"}]}
    )
    result, step = run_tool(
        fake_openai, rpc, "RunAppAction", {"app": "nutshell", "action": "getListOfUsers"}
    )
    assert step["ok"] is True
    assert result["response"] == {"users": [{"id": "u1", "name": "Rep"}]}
    assert [call.method for call in nutshell.calls] == ["getListOfUsers"]


def test_a_key_coresignal_stops_taking_marks_the_connection_to_reconnect(
    fake_openai: FakeOpenAI, rpc: Rpc, coresignal: FakeRestVendor
) -> None:
    coresignal.take_back(CORESIGNAL_KEY)

    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "coresignal", "action": "search_base_jobs", "arguments": {"title": "AE"}},
    )

    assert "Coresignal no longer accepts the key Atlas has." in result["error"]
    [connection] = listed(rpc, "coresignal")["connections"]
    assert connection["state"] == "needs_reconnect"
    assert (
        connection["problem"] == "Coresignal no longer accepts the key Atlas has. Press Reconnect."
    )


def test_removing_coresignal_forgets_its_key(
    rpc: Rpc, coresignal: FakeRestVendor, isolated_home: Path
) -> None:
    [connection] = listed(rpc, "coresignal")["connections"]

    rpc.call("connection.remove", {"connection_id": connection["id"]})

    assert listed(rpc, "coresignal")["connections"] == []
    assert not files_holding(isolated_home, CORESIGNAL_KEY.encode())
    assert coresignal.requests == []
