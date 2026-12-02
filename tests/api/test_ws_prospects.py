"""Finding people in Apollo from chat: `FindApolloProspects` searches Apollo's people (free) page by
page into a named prospect list, `ReadProspectList` pages through it and lists the rep's lists, and
`EditProspectList` drops or keeps rows; people the rep left out are never kept."""

from contextlib import closing
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from atlas.store.db import connect
from atlas.store.frozen_prompts import frozen_tool_catalog
from atlas.store.left_out import leave_out
from tests.api.apollo_chat import connect_apollo, run_tool
from tests.api.rpc import Rpc
from tests.fakes.fake_apollo import PEOPLE_SEARCH, ApolloPerson, ApolloUser, FakeApollo
from tests.fakes.fake_openai import FakeOpenAI

type Json = dict[str, Any]

VIVEK = ApolloUser("u-vivek", "vivek@esoteria.ai", name="Vivek K", team_id="t-esoteria")
FIND = {
    "name": "Sustainability heads, German manufacturers",
    "ask": "find heads of sustainability at manufacturers in Germany, 200 to 2,000 staff",
    "titles": ["head of sustainability"],
    "company_locations": ["Germany"],
    "employees_min": 200,
    "employees_max": 2000,
    "keywords": "manufacturing",
}


def head(n: int, **given: Any) -> ApolloPerson:
    fields: Json = {
        "person_id": f"ap-{n}",
        "first_name": f"Anna{n}",
        "last_name": "Weber",
        "title": "Head of Sustainability",
        "company": f"Werk {n} GmbH",
        "domain": f"werk{n}.de",
        "employees": 800,
        "city": "Munich",
        "state": "Bavaria",
        "country": "Germany",
        "industry": "Manufacturing",
    }
    return ApolloPerson(**{**fields, **given})


def searches(fake_apollo: FakeApollo) -> list[Json]:
    return [arguments for tool, arguments in fake_apollo.tool_calls if tool == PEOPLE_SEARCH]


def test_finding_people_searches_apollo_for_free_and_keeps_them_as_a_named_list(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_apollo: FakeApollo
) -> None:
    connect_apollo(rpc, browser, fake_apollo, VIVEK)
    fake_apollo.add_people(
        head(1),
        head(2, employees=5000),
        head(3, title="Sustainability Manager"),
        head(4, first_name="Jonas", last_name="Braun", country="Austria", city="Vienna"),
        head(5, first_name="Max", last_name="Kraus", city="Berlin", state="Berlin"),
    )

    result, step = run_tool(fake_openai, rpc, "FindApolloProspects", FIND)

    assert searches(fake_apollo) == [
        {
            "person_titles": ["head of sustainability"],
            "organization_locations": ["Germany"],
            "organization_num_employees_ranges": ["200,2000"],
            "q_keywords": "manufacturing",
            "page": 1,
            "per_page": 100,
        }
    ]
    called = {tool for tool, _ in fake_apollo.tool_calls}
    assert called == {"apollo_users_api_profile", PEOPLE_SEARCH}
    assert result["list"] == "Sustainability heads, German manufacturers"
    assert result["list_id"].startswith("pl_")
    assert (result["found"], result["in_apollo"], result["left_out"]) == (2, 2, 0)
    assert result["rows"] == [
        {
            "row": 1,
            "name": "Anna1 We***r",
            "title": "Head of Sustainability",
            "company": "Werk 1 GmbH",
        },
        {
            "row": 2,
            "name": "Max Kr***s",
            "title": "Head of Sustainability",
            "company": "Werk 5 GmbH",
        },
    ]
    assert step["ok"] is True
    assert step["summary"] == result["message"]
    assert result["message"].startswith(
        "Found 2 people in Apollo (free: no credits spent) and kept them as the list"
        " “Sustainability heads, German manufacturers”."
    )


def test_a_company_size_with_no_top_is_sent_as_a_range_apollo_reads(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_apollo: FakeApollo
) -> None:
    connect_apollo(rpc, browser, fake_apollo, VIVEK)
    fake_apollo.add_people(head(1, employees=50), head(2, employees=800), head(3, employees=90000))
    at_least = {name: value for name, value in FIND.items() if name != "employees_max"}

    result, _ = run_tool(fake_openai, rpc, "FindApolloProspects", at_least)

    [search] = searches(fake_apollo)
    assert search["organization_num_employees_ranges"] == ["200,1000000"]
    assert [row["company"] for row in result["rows"]] == ["Werk 2 GmbH", "Werk 3 GmbH"]


def test_a_find_pages_through_apollo_until_it_has_as_many_as_asked(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_apollo: FakeApollo
) -> None:
    connect_apollo(rpc, browser, fake_apollo, VIVEK)
    fake_apollo.add_people(*(head(n) for n in range(1, 261)))

    result, _ = run_tool(fake_openai, rpc, "FindApolloProspects", {**FIND, "count": 250})

    assert [(s["page"], s["per_page"]) for s in searches(fake_apollo)] == [
        (1, 100),
        (2, 100),
        (3, 100),
    ]
    assert (result["found"], result["in_apollo"]) == (250, 260)
    assert [row["row"] for row in result["rows"]] == list(range(1, 26))
    assert result["message"].endswith(
        "Apollo has 260 matching; the list holds the first 250 (a list holds at most 1,000)."
        " Showing rows 1–25; read on with ReadProspectList."
    )


def test_a_list_holds_at_most_the_configured_number_and_is_read_a_page_at_a_time(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_apollo: FakeApollo,
    isolated_home: Path,
) -> None:
    (isolated_home / "config.yaml").write_text("prospects:\n  max_per_list: 150\n  page: 40\n")
    connect_apollo(rpc, browser, fake_apollo, VIVEK)
    fake_apollo.add_people(*(head(n) for n in range(1, 401)))
    found, _ = run_tool(fake_openai, rpc, "FindApolloProspects", {**FIND, "count": 5000})

    read, step = run_tool(
        fake_openai, rpc, "ReadProspectList", {"list": found["list_id"], "page": 4}
    )

    assert [(s["page"], s["per_page"]) for s in searches(fake_apollo)] == [(1, 100), (2, 100)]
    assert found["found"] == 150
    assert len(found["rows"]) == 40
    assert read["list"] == FIND["name"]
    assert (read["size"], read["kept"], read["page"], read["pages"]) == (150, 150, 4, 4)
    assert [row["row"] for row in read["rows"]] == list(range(121, 151))
    assert read["rows"][0]["name"] == "Anna121 We***r"
    assert (
        step["summary"]
        == "Rows 121–150 of the 150 kept on “Sustainability heads, German manufacturers”."
    )


def test_the_reps_lists_are_named_newest_first_and_one_is_read_by_its_name(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_apollo: FakeApollo
) -> None:
    connect_apollo(rpc, browser, fake_apollo, VIVEK)
    fake_apollo.add_people(head(1), head(2, title="CFO", country="Austria", city="Vienna"))
    first, _ = run_tool(fake_openai, rpc, "FindApolloProspects", FIND)
    second, _ = run_tool(
        fake_openai, rpc, "FindApolloProspects", {"name": "CFOs in Austria", "titles": ["cfo"]}
    )

    lists, _ = run_tool(fake_openai, rpc, "ReadProspectList", {})
    read, _ = run_tool(fake_openai, rpc, "ReadProspectList", {"list": "cfos in austria"})
    unknown, step = run_tool(fake_openai, rpc, "ReadProspectList", {"list": "Plumbers"})

    assert lists["lists"] == [
        {"list_id": second["list_id"], "list": "CFOs in Austria", "size": 1, "kept": 1,
         "made": "2026-10-09"},
        {"list_id": first["list_id"], "list": FIND["name"], "size": 1, "kept": 1,
         "made": "2026-10-09"},
    ]  # fmt: skip
    assert [row["name"] for row in read["rows"]] == ["Anna2 We***r"]
    assert unknown["error"] == (
        "No prospect list is called Plumbers. The user's lists: “CFOs in Austria”,"
        " “Sustainability heads, German manufacturers”."
    )
    assert step["ok"] is False


def test_finding_people_without_apollo_connected_says_to_connect_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_apollo: FakeApollo
) -> None:
    result, step = run_tool(fake_openai, rpc, "FindApolloProspects", FIND)

    assert result["error"] == (
        "Apollo isn't connected. Ask the user to connect Apollo on the Connectors page, signing in"
        " with the user's own Apollo account."
    )
    assert step["summary"] == (
        "Apollo isn't connected. Connect Apollo on the Connectors page, signing in with your own"
        " Apollo account."
    )
    assert step["ok"] is False
    assert fake_apollo.tool_calls == []


def test_rows_are_dropped_by_a_rule_and_kept_again_by_name_with_no_card(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_apollo: FakeApollo
) -> None:
    connect_apollo(rpc, browser, fake_apollo, VIVEK)
    fake_apollo.add_people(
        head(1),
        head(2, first_name="Jonas", last_name="Braun", title="Head of Sustainability Assistant"),
        head(3, first_name="Lena", last_name="Vogel", title="Assistant, Head of Sustainability"),
        head(4),
    )
    found, _ = run_tool(fake_openai, rpc, "FindApolloProspects", FIND)
    named = found["list"]

    dropped, step = run_tool(
        fake_openai,
        rpc,
        "EditProspectList",
        {"list": named, "action": "drop", "title_has": ["assistant"]},
    )
    kept, _ = run_tool(
        fake_openai,
        rpc,
        "EditProspectList",
        {"list": named, "action": "keep", "names": ["Jonas Braun"]},
    )
    read, _ = run_tool(fake_openai, rpc, "ReadProspectList", {"list": named, "rows": "all"})

    assert (dropped["matched"], dropped["changed"], dropped["kept"]) == (2, 2, 2)
    assert step == {**step, "ok": True, "summary": f"Dropped 2 rows: 2 of 4 kept on “{named}”."}
    assert kept["message"] == f"Kept 1 row: 3 of 4 kept on “{named}”."
    assert [(row["row"], row.get("kept", True)) for row in read["rows"]] == [
        (1, True),
        (2, True),
        (3, False),
        (4, True),
    ]
    assert rpc.call("approval.list")["cards"] == []


def test_keeping_only_some_rows_drops_the_rest_and_a_choice_of_nothing_is_refused(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_apollo: FakeApollo
) -> None:
    connect_apollo(rpc, browser, fake_apollo, VIVEK)
    fake_apollo.add_people(*(head(n) for n in range(1, 6)))
    found, _ = run_tool(fake_openai, rpc, "FindApolloProspects", FIND)

    only, _ = run_tool(
        fake_openai,
        rpc,
        "EditProspectList",
        {"list": found["list_id"], "action": "keep_only", "rows": [2, 4]},
    )
    nothing, _ = run_tool(
        fake_openai, rpc, "EditProspectList", {"list": found["list_id"], "action": "drop"}
    )

    assert only["message"] == f"Kept only 2 rows: 2 of 5 kept on “{found['list']}”."
    assert nothing["error"] == (
        "Say which rows: by number (rows), by name (names) or by a rule (title_has, company_has,"
        " place_has, has_email, answer_is)."
    )


def test_someone_the_rep_left_out_is_never_put_on_a_list_and_the_answer_says_so(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_apollo: FakeApollo
) -> None:
    connect_apollo(rpc, browser, fake_apollo, VIVEK)
    fake_apollo.add_people(
        head(1, first_name="Jonas", last_name="Braun"),
        head(2),
        head(3),
    )
    with closing(connect()) as database:
        leave_out(database, name="Jonas Braun", company="Werk 1 GmbH", now=1.0)

    result, _ = run_tool(fake_openai, rpc, "FindApolloProspects", FIND)

    assert (result["found"], result["left_out"]) == (2, 1)
    assert [row["name"] for row in result["rows"]] == ["Anna2 We***r", "Anna3 We***r"]
    assert result["message"] == (
        "Found 3 people in Apollo (free: no credits spent) and kept 2 as the list"
        f" “{FIND['name']}”: 1 of them is someone the user left out."
    )


def test_apollo_refusing_the_search_is_answered_in_its_words_and_makes_no_list(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_apollo: FakeApollo
) -> None:
    connect_apollo(rpc, browser, fake_apollo, VIVEK)
    fake_apollo.fail(PEOPLE_SEARCH, "Your plan doesn't include API access.")

    result, step = run_tool(fake_openai, rpc, "FindApolloProspects", FIND)
    lists, _ = run_tool(fake_openai, rpc, "ReadProspectList", {})

    assert result["error"] == "Apollo said: Your plan doesn't include API access."
    assert step["ok"] is False
    assert lists["lists"] == []


def test_compose_reads_prospect_lists_and_only_chat_changes_them(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Hi.")
    fake_openai.reply("Hi.")
    rpc.call("compose.submit", {"instruction": "who is on my list?", "screen": {"app": "Mail"}})
    compose_events = rpc.events_until_complete()
    chat_session = rpc.call("session.create")["session_id"]
    rpc.submit(chat_session, "Hi")

    with closing(connect()) as database:
        pressed = {
            tool["name"] for tool in frozen_tool_catalog(database, compose_events[-1]["session_id"])
        }
        chatted = {tool["name"] for tool in frozen_tool_catalog(database, chat_session)}
    assert {"FindApolloProspects", "ReadProspectList", "EditProspectList"} <= chatted
    assert "ReadProspectList" in pressed
    assert not {"FindApolloProspects", "EditProspectList"} & pressed
