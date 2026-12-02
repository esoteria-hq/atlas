"""Connecting Clay with a key: the Connectors list says where the key is, how to build the Atlas
research function and what Atlas asks beside the key; Atlas tests the key with one read of who it
is and keeps it only when it works, refusing a wrong key in plain words; the Clay workspace and
user are the account; the research function's id and credits per company are the connection's
settings, and a function Clay can't find is said on the tile without refusing the key; and
removing it forgets the key."""

from pathlib import Path
from typing import Any

import pytest

from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_clay import FakeClay

type Json = dict[str, Any]

KEY = "clay-key-acme-0123456789"
FUNCTION = "t_atlas_research"


@pytest.fixture
def acme(fake_clay: FakeClay) -> FakeClay:
    """Priya's Clay workspace, Acme Research, with her key and the research function she built."""
    fake_clay.add_workspace("ws-acme", "Acme Research", key=KEY, user="u-priya")
    fake_clay.add_function("ws-acme", FUNCTION)
    return fake_clay


def add_key(rpc: Rpc, key: str = KEY, **settings: str) -> Json:
    given = {"function_id": FUNCTION, **settings}
    return rpc.call("connection.add_key", {"connector": "clay", "key": key, "settings": given})


def clay(rpc: Rpc) -> Json:
    connectors = rpc.call("connector.list")["connectors"]
    return next(c for c in connectors if c["id"] == "clay")


def test_clay_is_on_the_research_shelf_connected_by_a_key_asking_for_its_function(
    rpc: Rpc,
) -> None:
    listed = clay(rpc)

    assert listed["name"] == "Clay"
    assert (listed["shelf"], listed["connects_by"], listed["offered"]) == ("research", "key", True)
    assert listed["key_help"] == {
        "words": (
            "In Clay, open Settings, then Account, then API keys. Create a key and paste it here."
            " Research needs a paid Clay plan: Launch, Growth or Enterprise."
        ),
        "link": "https://app.clay.com/workspaces/~/settings/account?accountTab=api-keys-beta",
    }
    function, credits = listed["settings"]
    assert (function["id"], function["kind"], function["asked"], function["default"]) == (
        "function_id",
        "text",
        "with_key",
        None,
    )
    assert "company_name, company_domain and question" in function["help"]
    assert "turn on API access" in function["help"]
    assert (credits["id"], credits["kind"], credits["asked"], credits["default"]) == (
        "credits_per_company",
        "number",
        "with_key",
        "1",
    )
    assert (listed["reads"], listed["may_draft"]) == (
        "your research function's answers and your credit balance",
        "Research runs, which spend your credits",
    )
    assert listed["connections"] == []


def test_a_good_key_connects_the_workspace_after_one_read_of_who_it_is(
    rpc: Rpc, acme: FakeClay
) -> None:
    added = add_key(rpc)

    assert (added["refused"], added["guesses"]) == (None, {})
    connection = added["connection"]
    assert (connection["provider"], connection["address"], connection["name"]) == (
        "clay",
        "",
        "Acme Research",
    )
    assert (connection["state"], connection["problem"], connection["notice"]) == (
        "connected",
        None,
        None,
    )
    assert connection["settings"] == {"function_id": FUNCTION, "credits_per_company": "1"}
    first, *_ = acme.requests
    assert (first.method, first.path, first.key) == ("GET", "/me", KEY)
    assert {request.key for request in acme.requests} == {KEY}
    # Nothing was run, so nothing was spent.
    assert acme.runs == {}
    assert clay(rpc)["connections"] == [connection]


def test_the_research_function_is_checked_without_running_it(rpc: Rpc, acme: FakeClay) -> None:
    add_key(rpc)

    checked = [request for request in acme.requests if request.method == "POST"]
    assert [(request.path, request.key) for request in checked] == [
        (f"/routines/function:{FUNCTION}/run-batch/upload-url", KEY)
    ]
    assert acme.runs == {}


@pytest.mark.parametrize("function", ["t_nobody_built", "t_closed"])
def test_a_function_clay_cant_find_connects_the_key_and_says_so_on_the_tile(
    rpc: Rpc, acme: FakeClay, function: str
) -> None:
    acme.add_function("ws-acme", "t_closed", api=False)

    added = add_key(rpc, function_id=function)

    assert added["refused"] is None
    connection = added["connection"]
    assert connection["state"] == "connected"
    assert connection["settings"]["function_id"] == function
    assert connection["notice"] == (
        "Clay can't find that research function, or its API access is off. Check its id and"
        " that API access is on in its Details, then connect again with it."
    )
    assert clay(rpc)["connections"][0]["notice"] == connection["notice"]


def test_a_function_check_clay_refuses_connects_the_key_saying_why_in_clays_words(
    rpc: Rpc, acme: FakeClay
) -> None:
    acme.fail(
        "POST",
        f"/routines/function:{FUNCTION}/run-batch/upload-url",
        403,
        "Your role can't run functions through the API.",
    )

    added = add_key(rpc)

    assert added["connection"]["state"] == "connected"
    assert added["connection"]["notice"] == (
        "Atlas couldn't check your research function: Clay didn't allow this: Your role can't run"
        " functions through the API."
    )


def test_connecting_again_with_the_right_function_clears_what_the_tile_said(
    rpc: Rpc, acme: FakeClay
) -> None:
    first = add_key(rpc, function_id="t_typo")["connection"]

    again = add_key(rpc)["connection"]

    assert again["id"] == first["id"]
    assert (again["notice"], again["settings"]["function_id"]) == (None, FUNCTION)
    assert len(clay(rpc)["connections"]) == 1


def test_the_id_as_clay_shows_it_with_function_in_front_is_taken_as_it_is(
    rpc: Rpc, acme: FakeClay
) -> None:
    added = add_key(rpc, function_id=f"function:{FUNCTION}")

    assert added["connection"]["notice"] is None
    assert acme.requests[-1].path == f"/routines/function:{FUNCTION}/run-batch/upload-url"


def test_a_wrong_key_is_refused_in_plain_words_and_nothing_is_stored(
    rpc: Rpc, acme: FakeClay, isolated_home: Path
) -> None:
    added = add_key(rpc, "clay-key-typo")

    assert added == {
        "connection": None,
        "refused": "Clay didn't accept that key. Check you copied all of it, then try again.",
        "guesses": {},
        "setup": None,
    }
    assert clay(rpc)["connections"] == []
    assert not _files_holding(isolated_home, b"clay-key-typo")


def test_a_key_clay_shuts_out_of_who_it_is_is_refused_in_clays_words(
    rpc: Rpc, acme: FakeClay
) -> None:
    acme.shut_out(KEY)

    added = add_key(rpc)

    assert added["refused"] == (
        "Clay didn't let that key in (You no longer have access to this workspace). Make a new"
        " key in Clay's settings, then paste it here."
    )
    assert clay(rpc)["connections"] == []


@pytest.mark.parametrize(
    ("settings", "words"),
    [
        ({"function_id": ""}, "Fill in Your Atlas research function's id."),
        ({"credits_per_company": "0"}, "Credits it costs per company takes a number above 0."),
    ],
)
def test_a_research_function_left_out_or_credits_that_arent_a_number_are_refused(
    rpc: Rpc, acme: FakeClay, settings: dict[str, str], words: str
) -> None:
    added = add_key(rpc, **settings)

    assert added["refused"] == words
    assert acme.requests == []
    assert clay(rpc)["connections"] == []


def test_credits_per_company_given_with_the_key_are_kept(rpc: Rpc, acme: FakeClay) -> None:
    added = add_key(rpc, credits_per_company="3")

    assert added["connection"]["settings"]["credits_per_company"] == "3"


def test_the_key_lives_only_in_a_file_only_the_profile_can_read(
    rpc: Rpc, acme: FakeClay, isolated_home: Path
) -> None:
    listed = str(add_key(rpc)) + str(rpc.call("connector.list"))

    holding = _files_holding(isolated_home, KEY.encode())
    assert [path.parent.name for path in holding] == ["credentials"]
    assert all(path.stat().st_mode & 0o777 == 0o600 for path in holding)
    assert KEY not in listed


def test_removing_it_forgets_the_key(rpc: Rpc, acme: FakeClay, isolated_home: Path) -> None:
    connection = add_key(rpc)["connection"]

    rpc.call("connection.remove", {"connection_id": connection["id"]})

    assert clay(rpc)["connections"] == []
    assert not _files_holding(isolated_home, KEY.encode())


def test_clay_is_never_started_as_a_sign_in(rpc: Rpc) -> None:
    with pytest.raises(RpcError):
        rpc.call("connection.start", {"provider": "clay"})

    assert "clay" not in rpc.call("connection.list")["providers"]


def _files_holding(home: Path, secret: bytes) -> list[Path]:
    return [path for path in home.rglob("*") if path.is_file() and secret in path.read_bytes()]
