"""The user's secrets for the cloud computer's commands, through the engine: Settings saves, lists
(names only) and deletes them; every command carries every saved secret to the cloud computer; a
secret a command prints reaches no model request and no stored row
(docs/adr/2026-11-02-the-cloud-computers-commands-get-the-users-secrets.md)."""

import base64
import json

import pytest

from atlas import paths
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc, RpcError
from tests.api.tool_runs import run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI

STRIPE = "sk_live_51HqStripeValueForCommands"
APIFY = "apify_api_ValueForTheActorRuns99"


@pytest.fixture(autouse=True)
def vault_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())
    name_cloud_computer()


def test_settings_saves_lists_by_name_and_deletes_a_secret(rpc: Rpc) -> None:
    saved = rpc.call("secret.save", {"name": "STRIPE_API_KEY", "value": STRIPE})
    rpc.call("secret.save", {"name": "APIFY_TOKEN", "value": APIFY})

    listed = rpc.call("secret.list", {})

    assert saved["name"] == "STRIPE_API_KEY"
    assert [each["name"] for each in listed["secrets"]] == ["APIFY_TOKEN", "STRIPE_API_KEY"]
    assert STRIPE not in json.dumps([saved, listed])
    assert rpc.call("secret.delete", {"name": "APIFY_TOKEN"}) == {"deleted": "APIFY_TOKEN"}
    assert [each["name"] for each in rpc.call("secret.list", {})["secrets"]] == ["STRIPE_API_KEY"]


def test_a_name_the_cloud_computer_sets_itself_is_refused(rpc: Rpc) -> None:
    with pytest.raises(RpcError, match="set by the cloud computer itself"):
        rpc.call("secret.save", {"name": "PATH", "value": STRIPE})


def test_every_command_carries_every_saved_secret(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    rpc.call("secret.save", {"name": "STRIPE_API_KEY", "value": STRIPE})
    rpc.call("secret.save", {"name": "APIFY_TOKEN", "value": APIFY})
    fake_cloud_computer.command("python report.py", exit_code=0, output="done\n")

    run_tool(fake_openai, rpc, "terminal", {"command": "python report.py"})

    (request,) = [r for r in fake_cloud_computer.asked() if r.path.startswith("/terminal/")]
    assert request.body["secrets"] == {"STRIPE_API_KEY": STRIPE, "APIFY_TOKEN": APIFY}


def test_a_command_with_no_secret_saved_carries_none(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.command("ls", exit_code=0, output="")

    run_tool(fake_openai, rpc, "terminal", {"command": "ls"})

    (request,) = [r for r in fake_cloud_computer.asked() if r.path.startswith("/terminal/")]
    assert "secrets" not in request.body


def test_a_secret_a_command_prints_reaches_no_model_request_or_database(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    rpc.call("secret.save", {"name": "STRIPE_API_KEY", "value": STRIPE})
    fake_cloud_computer.command("env", exit_code=0, output=f"STRIPE_API_KEY={STRIPE}\n")

    called = run_tool(fake_openai, rpc, "terminal", {"command": "env"})

    assert called.result["exit_code"] == 0
    assert STRIPE not in json.dumps(fake_openai.requests)
    stored = b"".join(
        path.read_bytes()
        for path in paths.database().parent.glob(paths.database().name + "*")
        if path.is_file()
    )
    assert STRIPE.encode() not in stored
