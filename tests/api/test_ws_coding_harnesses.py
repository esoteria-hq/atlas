"""WebSocket RPC and end-to-end launch tests for pluggable open-source coding harnesses (Pi and
custom ACP harnesses) across Settings RPCs, local computer (`coding.start` / `coding.check`), and
cloud computer (`/coding/start`)."""

from __future__ import annotations

import base64
import json
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from atlas.store import coding_agent_choices
from atlas.store.db import connect
from atlas.store.frozen_prompts import frozen_system_prompt, frozen_tool_catalog
from tests.api.fake_mac import mac_on_the_line
from tests.api.picked_repository import fake_providers as fake_providers
from tests.api.picked_repository import github as github
from tests.api.picked_repository import picked as picked
from tests.api.rpc import Rpc, RpcError
from tests.api.test_ws_coding_jobs import LAUNCH, coding_agent, output
from tests.api.test_ws_coding_jobs import named as named
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI

type Json = dict[str, Any]


class _DeviceResponder:
    def __init__(self, handler: Any) -> None:
        self._handler = handler

    def answer(self, frame: Json) -> Json:
        result = self._handler(frame["method"], frame["params"])
        return {"type": "answer", "id": frame["id"], "result": result}


def test_coding_harness_rpc_lifecycle_and_device_probe(client: TestClient, rpc: Rpc) -> None:
    def device_handler(method: str, params: Json) -> Json:
        if method == "coding.check":
            cmds = params.get("commands", [])
            return {"installed": {cmd: cmd in ("pi", "goose") for cmd in cmds}}
        raise AssertionError(f"unexpected device method {method}")

    with (
        mac_on_the_line(client, "mac_commands") as mac,
        mac.serving(cast(Any, _DeviceResponder(device_handler))),
    ):
        initial = rpc.call("coding_harness.read")
        assert initial["default_agent"] == "pi"
        assert initial["computer_connected"] is True
        ids = [each["id"] for each in initial["harnesses"]]
        assert ids == ["pi", "atlas"]
        pi_entry = next(each for each in initial["harnesses"] if each["id"] == "pi")
        assert pi_entry["installed"] is True
        assert any(preset["id"] == "goose" for preset in initial["presets"])

        saved = rpc.call(
            "coding_harness.save",
            {
                "id": "goose",
                "name": "Goose",
                "command": "goose",
                "args": ["acp"],
                "state_dirs": [".config/goose"],
                "model": "anthropic/claude-sonnet-4-5",
            },
        )
        goose = next(each for each in saved["harnesses"] if each["id"] == "acp:goose")
        assert goose["kind"] == "acp"
        assert goose["installed"] is True
        assert goose["removable"] is True
        assert goose["args"] == ["acp"]
        assert goose["state_dirs"] == [".config/goose"]

        chosen = rpc.call(
            "coding_harness.set_default",
            {"agent": "acp:goose", "place": "mac"},
        )
        assert chosen["default_agent"] == "acp:goose"
        assert chosen["default_place"] == "mac"

        removed = rpc.call("coding_harness.remove", {"id": "goose"})
        assert removed["default_agent"] == "pi"
        assert all(each["id"] != "acp:goose" for each in removed["harnesses"])


def test_coding_harness_rpc_rejects_protected_state_dirs_and_switched_off_agents(rpc: Rpc) -> None:
    with pytest.raises(RpcError):
        rpc.call(
            "coding_harness.save",
            {
                "id": "bad",
                "name": "Bad",
                "command": "bad",
                "args": [],
                "state_dirs": [".ssh"],
            },
        )
    with pytest.raises(RpcError):
        rpc.call("coding_harness.set_default", {"agent": "claude_code"})


def test_saving_acp_harness_refreshes_frozen_prompt_and_launches_on_cloud_computer(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply("Hello.")
    rpc.submit(session, "Hi.")

    def pinned() -> str:
        with connect() as db:
            [tool] = [
                each for each in frozen_tool_catalog(db, session) if each["name"] == "CodingAgent"
            ]
            return json.dumps(tool) + (frozen_system_prompt(db, session) or "")

    assert "acp:goose" not in pinned()
    rpc.call(
        "coding_harness.save",
        {
            "id": "goose",
            "name": "Goose",
            "command": "goose",
            "args": ["acp"],
            "state_dirs": [".config/goose"],
        },
    )
    rpc.call("coding_harness.set_default", {"agent": "acp:goose", "place": "cloud_computer"})
    fake_openai.reply(coding_agent(LAUNCH, "launch-acp"))
    fake_openai.reply("Launched.")
    rpc.submit(session, "Start the job.")

    assert "acp:goose" in pinned()
    starts = [r.body for r in fake_cloud_computer.requests if r.path == "/coding/start"]
    assert len(starts) == 1
    assert starts[0]["agent"] == "acp"
    assert starts[0]["harness"] == {
        "id": "goose",
        "name": "Goose",
        "command": "goose",
        "args": ["acp"],
        "state_dirs": [".config/goose"],
    }
    told = output(fake_openai, "launch-acp")
    assert told["agent"] == "Goose"


def test_launching_pi_on_mac_sends_wire_agent_pi_and_acp_sends_harness(
    client: TestClient,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
) -> None:
    rpc.call(
        "coding_harness.save",
        {
            "id": "goose",
            "name": "Goose",
            "command": "goose",
            "args": ["acp"],
            "state_dirs": [".config/goose"],
        },
    )
    seen_starts: list[Json] = []

    def mac_handler(method: str, params: Json) -> Json:
        if method == "coding.start":
            seen_starts.append(params)
            return {
                "job_id": params["job_id"],
                "state": "working",
                "folder": f"~/Atlas/coding-jobs/{params['job_id']}",
            }
        raise AssertionError(f"unexpected device call {method}")

    with (
        mac_on_the_line(client, "mac_commands") as mac,
        mac.serving(cast(Any, _DeviceResponder(mac_handler))),
    ):
        computers = rpc.call("mac_execution.list")["computers"]
        rpc.call("mac_execution.set", {"device_id": computers[0]["device_id"], "mode": "always"})
        session = rpc.call("session.create")["session_id"]

        fake_openai.reply(coding_agent({**LAUNCH, "agent": "pi", "where": "mac"}, "launch-pi"))
        fake_openai.reply("Pi started.")
        rpc.submit(session, "Run Pi on my computer.")

        fake_openai.reply(
            coding_agent({**LAUNCH, "agent": "acp:goose", "where": "mac"}, "launch-goose")
        )
        fake_openai.reply("Goose started.")
        rpc.submit(session, "Run Goose on my computer.")

    assert len(seen_starts) == 2
    assert seen_starts[0]["agent"] == "pi"
    assert seen_starts[0].get("harness") is None
    assert seen_starts[1]["agent"] == "acp"
    assert seen_starts[1]["harness"] == {
        "id": "goose",
        "name": "Goose",
        "command": "goose",
        "args": ["acp"],
        "state_dirs": [".config/goose"],
    }
    with connect() as db:
        assert coding_agent_choices.read(db).place("pi") == "mac"
        assert coding_agent_choices.read(db).place("acp:goose") == "mac"
    assert seen_starts[0]["relay"] is not None
    assert seen_starts[0]["relay"]["token"]
    assert seen_starts[1]["relay"] is not None
    assert seen_starts[1]["relay"]["token"]


def test_default_pi_launches_without_asking_where_and_skips_cloud_relay_with_provider_key(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_cloud_computer: FakeCloudComputer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())
    rpc.call("secret.save", {"name": "OPENAI_API_KEY", "value": "sk-proj-user-own-key"})
    rpc.call("secret.save", {"name": "STRIPE_TEST_KEY", "value": "sk_test_non_provider"})
    rpc.call(
        "coding_harness.save",
        {
            "id": "goose",
            "name": "Goose",
            "command": "goose",
            "args": ["acp"],
            "state_dirs": [".config/goose"],
        },
    )
    session = rpc.call("session.create")["session_id"]

    fake_openai.reply(coding_agent(LAUNCH, "launch-default-pi"))
    fake_openai.reply("Default Pi started.")
    rpc.submit(session, "Fix the bug.")
    default_out = output(fake_openai, "launch-default-pi")
    assert "needs" not in default_out
    assert default_out["agent"] == "Pi"

    fake_openai.reply(
        coding_agent(
            {**LAUNCH, "agent": "pi", "secret_names": ["OPENAI_API_KEY"]},
            "launch-pi-ownkey",
        )
    )
    fake_openai.reply("Pi with key started.")
    rpc.submit(session, "Run Pi with my OpenAI key.")

    fake_openai.reply(
        coding_agent(
            {
                **LAUNCH,
                "agent": "acp:goose",
                "where": "cloud_computer",
                "secret_names": ["OPENAI_API_KEY"],
            },
            "launch-goose-ownkey",
        )
    )
    fake_openai.reply("Goose with key started.")
    rpc.submit(session, "Run Goose with my OpenAI key.")

    fake_openai.reply(
        coding_agent(
            {
                **LAUNCH,
                "agent": "acp:goose",
                "where": "cloud_computer",
                "secret_names": ["STRIPE_TEST_KEY"],
            },
            "launch-goose-relay",
        )
    )
    fake_openai.reply("Goose with relay started.")
    rpc.submit(session, "Run Goose with Stripe test key.")

    starts = [r.body for r in fake_cloud_computer.requests if r.path == "/coding/start"]
    assert len(starts) == 4
    assert starts[0]["agent"] == "pi" and "model_relay" in starts[0]
    assert "OPENAI_API_KEY" not in (starts[0].get("secrets") or {})
    assert starts[1]["agent"] == "pi" and "model_relay" not in starts[1]
    assert (starts[1].get("secrets") or {}).get("OPENAI_API_KEY") == "sk-proj-user-own-key"
    assert starts[2]["agent"] == "acp" and "model_relay" not in starts[2]
    assert (starts[2].get("secrets") or {}).get("OPENAI_API_KEY") == "sk-proj-user-own-key"
    assert starts[3]["agent"] == "acp" and "model_relay" in starts[3]
    assert starts[3].get("secrets") == {"STRIPE_TEST_KEY": "sk_test_non_provider"}


def test_mac_pi_skips_relay_when_provider_api_key_secret_passed(
    client: TestClient,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())
    rpc.call("secret.save", {"name": "OPENAI_API_KEY", "value": "sk-proj-user-own-key"})
    session = rpc.call("session.create")["session_id"]
    mac_starts: list[Json] = []

    def mac_handler(method: str, params: Json) -> Json:
        if method == "coding.start":
            mac_starts.append(params)
            return {
                "job_id": params["job_id"],
                "state": "working",
                "folder": f"~/Atlas/coding-jobs/{params['job_id']}",
            }
        raise AssertionError(f"unexpected device call {method}")

    with (
        mac_on_the_line(client, "mac_commands") as mac,
        mac.serving(cast(Any, _DeviceResponder(mac_handler))),
    ):
        computers = rpc.call("mac_execution.list")["computers"]
        rpc.call("mac_execution.set", {"device_id": computers[0]["device_id"], "mode": "always"})
        fake_openai.reply(
            coding_agent(
                {**LAUNCH, "agent": "pi", "where": "mac", "secret_names": ["OPENAI_API_KEY"]},
                "launch-pi-mac-ownkey",
            )
        )
        fake_openai.reply("Pi on Mac with own key.")
        rpc.submit(session, "Run Pi on Mac with my key.")

    assert len(mac_starts) == 1
    assert mac_starts[0]["agent"] == "pi"
    assert mac_starts[0]["relay"] is None


def test_coding_agent_schema_and_models_default_to_pi(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
) -> None:
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply(coding_agent({"action": "models"}, "models-default"))
    fake_openai.reply("Listed models.")
    rpc.submit(session, "Which models are available?")

    assert output(fake_openai, "models-default")["agent"] == "Pi"
    with connect() as db:
        [tool] = [
            each for each in frozen_tool_catalog(db, session) if each["name"] == "CodingAgent"
        ]
    assert "Pi unless they chose another" in tool["description"]
    assert (
        "Pi unless they chose another" in tool["parameters"]["properties"]["agent"]["description"]
    )
