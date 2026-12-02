"""Open-item candidate search recalls one outcome across text, people and source identifiers."""

from typing import Any

from tests.api.open_item_steps import perform
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI


def pending(clock: MovableClock, *, goal: str = "ACME-17-customer-acceptance") -> dict[str, Any]:
    return {
        "action": "add",
        "goal_key": goal,
        "text": "Obtain buyer confirmation on pilot quote ACME-17.",
        "done_when": "Buyer explicitly accepts or declines quote ACME-17.",
        "next": "Check for the buyer's reply.",
        "waiting_on": "them",
        "people": ["buyer@acme.com"],
        "check_at": clock().timestamp() + 86400,
        "source_refs": [
            {
                "source": "linear.issue",
                "connection_id": "acme-linear",
                "resource": "issue-uuid",
                "url": "https://linear.app/acme/issue/ENG-42/pilot",
            }
        ],
        "evidence": "The user asked to track the requested quote acceptance.",
    }


def test_cross_thread_search_recalls_and_resolves_the_same_pending_outcome(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    clock: MovableClock,
) -> None:
    origin = rpc.call("session.create")["session_id"]
    item = perform(fake_openai, rpc, origin, pending(clock))["item"]
    incoming = rpc.call("session.create")["session_id"]
    result = perform(
        fake_openai,
        rpc,
        incoming,
        {
            "action": "search",
            "query": "ACME-17 pilot quote issue-uuid",
        },
    )
    assert [candidate["id"] for candidate in result["items"]] == [item["id"]]
    current = result["items"][0]
    resolved = perform(
        fake_openai,
        rpc,
        incoming,
        {
            "action": "resolve",
            "id": current["id"],
            "expected_revision": current["revision"],
            "resolution": "fulfilled",
            "evidence": "An independent customer reply accepts ACME-17.",
        },
    )["item"]
    assert resolved["id"] == item["id"] and resolved["status"] == "fulfilled"
    assert resolved["revision"] == 2 and resolved["check_at"] is None
    assert (
        perform(fake_openai, rpc, incoming, {"action": "search", "query": "ACME-17"})["total"] == 0
    )
    archived = perform(
        fake_openai,
        rpc,
        incoming,
        {
            "action": "search",
            "query": "ACME-17",
            "include_closed": True,
        },
    )
    assert [candidate["id"] for candidate in archived["items"]] == [item["id"]]
    assert rpc.call("routine.list")["routines"] == []


def test_search_terms_preserve_source_account_filter_bounds_and_candidate_identity(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    clock: MovableClock,
) -> None:
    session = rpc.call("session.create")["session_id"]
    one = perform(fake_openai, rpc, session, pending(clock))["item"]
    # A second item about the same source names a different thing in its heading.
    shipment = {**pending(clock, goal="ACME-17-shipment"), "text": "Ship the ACME-17 pilot."}
    two = perform(fake_openai, rpc, session, shipment)["item"]
    search = {"action": "search", "query": " ACME-17\tBUYER@ACME.COM\nissue-uuid "}
    first = perform(fake_openai, rpc, session, {**search, "limit": 1})
    second = perform(fake_openai, rpc, session, {**search, "offset": 1, "limit": 1})
    assert first["total"] == 2 and first["next_offset"] == 1
    assert {first["items"][0]["id"], second["items"][0]["id"]} == {one["id"], two["id"]}
    assert second["next_offset"] is None
    for query in ["ACME-17 unknown-term", "buyer@other.example ENG-42"]:
        assert perform(fake_openai, rpc, session, {**search, "query": query})["total"] == 0
    for source in [
        {"source": "other.source", "connection_id": "acme-linear", "resource": "issue-uuid"},
        {"source": "linear.issue", "connection_id": "other-account", "resource": "issue-uuid"},
        {"source": "linear.issue", "connection_id": "acme-linear", "resource": "other-issue"},
    ]:
        assert perform(fake_openai, rpc, session, {**search, "source_ref": source})["total"] == 0
    assert "at most 50" in perform(fake_openai, rpc, session, {**search, "limit": 51})["error"]
    assert (
        "bounded query"
        in perform(fake_openai, rpc, session, {**search, "query": "a" * 201})["error"]
    )
    assert (
        perform(fake_openai, rpc, session, {"action": "get", "id": one["id"]})["item"]["revision"]
        == 1
    )


def test_search_reads_decoded_people_and_source_values_never_json_keys(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    clock: MovableClock,
) -> None:
    session = rpc.call("session.create")["session_id"]
    item = perform(fake_openai, rpc, session, {**pending(clock), "people": ["José Núñez"]})["item"]
    # A source is kept as its kind, account and id; its id is searched like the rest.
    for query in ["José", "Núñez issue-uuid"]:
        found = perform(fake_openai, rpc, session, {"action": "search", "query": query})
        assert [candidate["id"] for candidate in found["items"]] == [item["id"]]
    for key in ["connection_id", "resource", "url"]:
        assert perform(fake_openai, rpc, session, {"action": "search", "query": key})["total"] == 0
