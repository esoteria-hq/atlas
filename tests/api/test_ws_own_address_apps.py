"""n8n, an app at the rep's own address: its tile on the Automation shelf asks for the address
before the sign-in, says an admin must switch on its MCP access and make workflows available;
the address is refused in words, with nothing sent, unless it is https on a public host (a name
pointing inside a private network too); the sign-in, and every call after it, go to the MCP
server at that address, registered for that address alone; and the desktop is told the one host
its sign-in page is on."""

from datetime import timedelta
from typing import Any
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

from atlas.api.contracts.rpc import RpcErrorCode
from tests.api.apollo_chat import run_tool
from tests.api.app_sign_ins import query
from tests.api.rpc import Rpc, RpcError
from tests.api.source_observations import expected_source
from tests.fakes.clock import MovableClock
from tests.fakes.fake_mcp_vendor import FakeMcpVendor, VendorUser
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.mcp_own_address_vendors import N8N_ACME, N8N_GLOBEX, serve_n8n_tools

type Json = dict[str, Any]

INVALID_PARAMS = RpcErrorCode.INVALID_PARAMS
PRIYA = VendorUser("priya@acme.com", name="Priya Rao")


def _tile(rpc: Rpc, app: str) -> Json:
    return next(c for c in rpc.call("connector.list")["connectors"] if c["id"] == app)


def test_n8n_sits_on_the_automation_shelf_asking_its_address_before_the_sign_in(rpc: Rpc) -> None:
    n8n = _tile(rpc, "n8n")

    assert (n8n["name"], n8n["shelf"], n8n["connects_by"], n8n["offered"]) == (
        "n8n",
        "automation",
        "sign_in",
        True,
    )
    [address] = n8n["settings"]
    assert (address["id"], address["kind"], address["asked"]) == (
        "address",
        "text",
        "before_sign_in",
    )
    assert address["label"] == "Your n8n address"
    assert "https://acme.app.n8n.cloud" in address["help"]
    # Nothing shows unless an admin switched on n8n's MCP access and made the workflow available.
    assert n8n["reads"].endswith(
        "(an n8n admin must switch on MCP access, then make each workflow available in MCP)"
    )
    assert n8n["may_draft"] == "Workflows you ask Atlas to run, build or change"


def _start(rpc: Rpc, address: str | None, app: str = "n8n") -> Json:
    """Connect on the app's tile, its address typed first: `connection.start`'s answer."""
    settings = {} if address is None else {"address": address}
    return rpc.call("connection.start", {"provider": app, "settings": settings})


def _sent(fake_n8n: dict[str, FakeMcpVendor]) -> list[str]:
    return [str(request.url) for fake in fake_n8n.values() for request in fake.requests]


def test_connect_without_the_address_asks_for_it_first(
    rpc: Rpc, fake_n8n: dict[str, FakeMcpVendor]
) -> None:
    with pytest.raises(RpcError) as refused:
        _start(rpc, None)

    assert refused.value.code == INVALID_PARAMS
    assert refused.value.message == "Type your n8n address first."
    assert _sent(fake_n8n) == []


@pytest.mark.parametrize(
    ("address", "why"),
    [
        ("http://acme.app.n8n.cloud", "it must start with https://."),
        (
            "https://priya:secret@acme.app.n8n.cloud",
            "leave any name or password out of it: you sign in on the app's own page.",
        ),
        ("https://acme.app.n8n.cloud/?token=abc", "leave anything after a ? or # out of it."),
        ("https://acme.app.n8n.cloud/#workflows", "leave anything after a ? or # out of it."),
        (
            "https://localhost:5678",
            "localhost is on a private or local network, and Atlas reaches only public addresses.",
        ),
        (
            "https://n8n",
            "n8n is on a private or local network, and Atlas reaches only public addresses.",
        ),
        (
            "https://10.20.0.5",
            "10.20.0.5 is on a private or local network, and Atlas reaches only public addresses.",
        ),
        (
            # The cloud's metadata address, where the server's own credentials are.
            "https://169.254.169.254",
            "169.254.169.254 is on a private or local network, and Atlas reaches only public"
            " addresses.",
        ),
        (
            "https://[::1]:5678",
            "::1 is on a private or local network, and Atlas reaches only public addresses.",
        ),
    ],
)
def test_an_address_that_isnt_https_on_a_public_host_is_refused_in_words_with_nothing_sent(
    rpc: Rpc, fake_n8n: dict[str, FakeMcpVendor], address: str, why: str
) -> None:
    with pytest.raises(RpcError) as refused:
        _start(rpc, address)

    assert refused.value.code == INVALID_PARAMS
    assert refused.value.message == f"Atlas can't sign in to n8n at {address}: {why}"
    assert _sent(fake_n8n) == []


@pytest.mark.parametrize(
    ("address", "host"),
    [
        # A name pointing inside a private network, and one answering a loopback address beside
        # a public one.
        ("https://n8n.inside.acme.com", "n8n.inside.acme.com"),
        ("https://n8n.sneaky.example", "n8n.sneaky.example"),
    ],
)
def test_a_name_pointing_inside_a_private_network_is_refused_in_words_with_nothing_sent(
    rpc: Rpc, fake_n8n: dict[str, FakeMcpVendor], address: str, host: str
) -> None:
    with pytest.raises(RpcError) as refused:
        _start(rpc, address)

    assert refused.value.code == INVALID_PARAMS
    assert refused.value.message == (
        f"Atlas can't sign in to n8n at {address}: {host} is on a private or local network, and"
        " Atlas reaches only public addresses."
    )
    assert _sent(fake_n8n) == []


def test_an_app_that_asks_nothing_before_its_sign_in_takes_no_settings(
    rpc: Rpc, fake_hunter: FakeMcpVendor
) -> None:
    with pytest.raises(RpcError) as refused:
        _start(rpc, N8N_ACME, app="hunter")

    assert refused.value.code == INVALID_PARAMS
    assert refused.value.message == "Hunter asks nothing before its sign-in."
    assert fake_hunter.requests == []


def _connect(rpc: Rpc, browser: TestClient, fake: FakeMcpVendor, typed: str) -> tuple[Json, str]:
    """Priya connects her n8n at the address she `typed`: `connection.start`'s answer, and the
    page her browser comes back to."""
    started = _start(rpc, typed, app=fake.vendor.app)
    code = fake.sign_in(started["url"], PRIYA)
    state = query(started["url"])["state"]
    return started, browser.get("/oauth/callback", params={"code": code, "state": state}).text


def test_n8n_signs_in_at_the_reps_own_address_and_keeps_it(
    rpc: Rpc, browser: TestClient, fake_n8n: dict[str, FakeMcpVendor]
) -> None:
    acme, globex = fake_n8n[N8N_ACME], fake_n8n[N8N_GLOBEX]

    # As she copied it from her browser: no https, a closing slash.
    started, page = _connect(rpc, browser, acme, "acme.app.n8n.cloud/")

    parts = urlsplit(str(started["url"]))
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == f"{N8N_ACME}/mcp-oauth/authorize"
    assert query(started["url"])["resource"] == f"{N8N_ACME}/mcp-server/http"
    assert "scope" not in query(started["url"])
    # The one host the desktop opens for this sign-in.
    assert started["sign_in_host"] == "acme.app.n8n.cloud"
    assert len(acme.registrations) == 1
    assert globex.requests == []
    assert "acme.app.n8n.cloud is connected" in page
    [connection] = rpc.call("connection.list")["connections"]
    assert (connection["provider"], connection["state"]) == ("n8n", "connected")
    assert (connection["address"], connection["name"]) == ("acme.app.n8n.cloud", "")
    assert connection["settings"] == {"address": N8N_ACME}


def test_the_whole_mcp_server_address_pasted_signs_in_at_the_instance_too(
    rpc: Rpc, browser: TestClient, fake_n8n: dict[str, FakeMcpVendor]
) -> None:
    _connect(rpc, browser, fake_n8n[N8N_ACME], f"{N8N_ACME}/mcp-server/http")

    [connection] = rpc.call("connection.list")["connections"]
    assert connection["settings"] == {"address": N8N_ACME}


def test_two_n8n_instances_are_two_connections_each_registered_and_refreshed_at_its_own(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_n8n: dict[str, FakeMcpVendor],
    clock: MovableClock,
) -> None:
    acme, globex = fake_n8n[N8N_ACME], fake_n8n[N8N_GLOBEX]
    serve_n8n_tools(acme)
    serve_n8n_tools(globex)
    _connect(rpc, browser, acme, N8N_ACME)
    _connect(rpc, browser, globex, N8N_GLOBEX)
    # Signing in to the first again is its registration's second sign-in, and the same
    # connection.
    _connect(rpc, browser, acme, N8N_ACME)

    clock.now += timedelta(hours=2)
    result, _ = run_tool(
        fake_openai, rpc, "SearchAppActions", {"query": "search workflows", "app": "n8n"}
    )

    assert (len(acme.registrations), len(globex.registrations)) == (1, 1)
    connections = rpc.call("connection.list")["connections"]
    assert [c["address"] for c in connections] == ["acme.app.n8n.cloud", "n8n.globex.com"]
    assert [c["account"] for c in result["connections"]["n8n"]] == [
        "acme.app.n8n.cloud",
        "n8n.globex.com",
    ]
    # Each instance's sign-in refreshed at its own sign-in server, and its tools read there.
    assert (len(acme.refreshes), len(globex.refreshes)) == (1, 1)
    assert (len(acme.list_requests), len(globex.list_requests)) == (1, 1)


@pytest.fixture
def acme(rpc: Rpc, browser: TestClient, fake_n8n: dict[str, FakeMcpVendor]) -> FakeMcpVendor:
    """Priya's n8n on n8n's cloud, connected, its server listing some of n8n's tools; its requests
    start empty after."""
    fake = fake_n8n[N8N_ACME]
    serve_n8n_tools(fake)
    _connect(rpc, browser, fake, N8N_ACME)
    fake.requests.clear()
    return fake


def test_running_a_workflow_the_rep_asked_for_runs_at_once_at_their_own_n8n(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeMcpVendor, fake_n8n: dict[str, FakeMcpVendor]
) -> None:
    run = {"app": "n8n", "action": "execute_workflow", "arguments": {"workflowId": "wf_7"}}

    result, step = run_tool(fake_openai, rpc, "RunAppAction", run)

    # It ran on its receipt: what the app answered comes back with the receipt's own fields.
    assert {key: result[key] for key in ("message", "source", "response")} == {
        "message": "Done: execute_workflow in n8n (acme.app.n8n.cloud).",
        "source": expected_source(rpc, "n8n", "acme.app.n8n.cloud", "execute_workflow"),
        "response": {"executionId": "ex_311", "workflowId": "wf_7"},
    }
    assert acme.tool_calls == [("execute_workflow", {"workflowId": "wf_7"})]
    assert {str(request.url) for request in acme.mcp_requests} == {f"{N8N_ACME}/mcp-server/http"}
    assert fake_n8n[N8N_GLOBEX].requests == []
    assert step["ok"] is True


def test_n8ns_reads_run_at_once_its_runs_when_asked_and_its_archive_never_shows(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeMcpVendor
) -> None:
    result, _ = run_tool(
        fake_openai, rpc, "SearchAppActions", {"query": "workflow credentials", "app": "n8n"}
    )

    assert {found["action"]: found["runs"] for found in result["actions"]} == {
        "search_workflows": "at once",
        "get_workflow_details": "at once",
        "execute_workflow": (
            "requested connected sales preparation runs after scope verification; "
            "other changes retain exact review"
        ),
        # The credentials' names, never their secrets.
        "list_credentials": "at once",
    }


# n8n's archive (its documented tools' only way to lose a workflow), and what its never-list names
# that a tool n8n adds later would do: deleting workflows, executions, users or projects, and
# creating, changing or deleting credentials.
@pytest.mark.parametrize(
    "action",
    [
        "archive_workflow",
        "delete_workflow",
        "delete_execution",
        "delete_user",
        "archive_project",
        "create_credential",
        "update_credential",
        "delete_credential",
        "update_agent_integration",
    ],
)
def test_n8ns_archives_deletes_and_credential_changes_are_refused_by_name_with_nothing_sent(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeMcpVendor, action: str
) -> None:
    result, step = run_tool(fake_openai, rpc, "RunAppAction", {"app": "n8n", "action": action})

    assert result["error"].startswith("Atlas never ")
    assert result["error"].endswith(
        f" n8n's {action}. Tell the user they can do it in n8n themselves."
    )
    assert step["ok"] is False
    assert acme.requests == []


def test_the_address_a_connection_signed_in_at_cant_be_changed_after(
    rpc: Rpc, acme: FakeMcpVendor
) -> None:
    [connection] = rpc.call("connection.list")["connections"]

    with pytest.raises(RpcError) as refused:
        rpc.call(
            "connection.update",
            {"connection_id": connection["id"], "settings": {"address": N8N_GLOBEX}},
        )

    assert refused.value.code == INVALID_PARAMS
    assert refused.value.message == (
        "Your n8n address is where Atlas signed in: to use another, connect it as another account."
    )
    [kept] = rpc.call("connection.list")["connections"]
    assert kept["settings"] == {"address": N8N_ACME}


def test_removing_n8n_signs_atlas_out_at_the_reps_own_address(
    rpc: Rpc, acme: FakeMcpVendor
) -> None:
    [connection] = rpc.call("connection.list")["connections"]

    rpc.call("connection.remove", {"connection_id": connection["id"]})

    assert [(r.method, str(r.url)) for r in acme.requests] == [
        ("POST", f"{N8N_ACME}/mcp-oauth/revoke")
    ]
    assert rpc.call("connection.list")["connections"] == []
