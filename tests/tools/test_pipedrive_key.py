"""Pipedrive connected by the personal API token the user pastes in place of a sign-in: the same
user in the same company account a sign-in connects, asked whose it is before the company's own
address is known, and every later request sent to that address with the token in `x-api-token`,
never as a Bearer; a token Pipedrive doesn't know is refused in plain words and nothing is
kept."""

from typing import Any

import pytest

from atlas.store.rolodex_people import crm_links_of
from tests.api.rpc import Rpc
from tests.crm_week import pipedrive as example_week_pipedrive
from tests.crm_week.pipedrive import JORDAN, MAYA_IN_PIPEDRIVE
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_pipedrive import FakePipedrive
from tests.tools.crm_cards import PRIYA, run_change, tool_output, write_pages


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"rolodex_check_every": 3600.0}


def _add_key(rpc: Rpc, key: str) -> dict[str, Any]:
    return rpc.call("connection.add_key", {"connector": "pipedrive", "key": key, "settings": {}})


def test_a_pipedrive_token_connects_mayas_user_in_northwind_and_changes_go_in_its_own_header(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_pipedrive: FakePipedrive
) -> None:
    fake_pipedrive.user(JORDAN)
    fake_pipedrive.crm.add(*example_week_pipedrive.MAYAS_RECORDS)
    token = fake_pipedrive.api_token(MAYA_IN_PIPEDRIVE)

    connection = _add_key(rpc, token)["connection"]
    write_pages(
        connection["id"], priya="person:5101", dan="person:5102", pilot="deal:2201", crm_stage="3"
    )
    run_change(fake_openai, rpc, {"record": PRIYA, "changes": {"title": "VP of Operations"}})

    assert (connection["address"], connection["crm_account"]) == (
        "maya@northwind.io",
        {"id": "7701", "name": "Northwind"},
    )
    assert tool_output(fake_openai)["message"].startswith(
        "Completed: Change Priya Shah in Pipedrive"
    )
    [write] = fake_pipedrive.writes
    assert (write.url.host, write.url.path) == ("northwind.pipedrive.com", "/api/v2/persons/5101")
    assert (write.headers["x-api-token"], "authorization" in write.headers) == (token, False)
    (link,) = crm_links_of(PRIYA)
    assert link.record_id == "5101"


def test_a_pipedrive_token_pipedrive_doesnt_know_is_refused_and_nothing_is_kept(
    rpc: Rpc, fake_pipedrive: FakePipedrive
) -> None:
    added = _add_key(rpc, "0" * 40)

    assert added["refused"] == (
        "Pipedrive didn't take that token. Copy your personal API token again and paste it here."
    )
    assert rpc.call("connection.list")["connections"] == []
