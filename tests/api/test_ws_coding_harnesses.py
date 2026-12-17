"""WebSocket RPC and end-to-end launch tests for pluggable open-source coding harnesses (Pi and
custom ACP harnesses) across Settings RPCs, local computer (`coding.start` / `coding.check`), and
cloud computer (`/coding/start`)."""

from __future__ import annotations

import base64
import json
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from atlas.coding_agent_kinds import (
    OPEN_SOURCE_ACP_PRESETS,
    AcpHarness,
    validate_acp_harness,
)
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
    assert starts[1]["secrets"]["OPENAI_API_KEY"] == "sk-proj-user-own-key"
    assert starts[2]["agent"] == "acp" and "model_relay" not in starts[2]
    assert starts[2]["secrets"]["OPENAI_API_KEY"] == "sk-proj-user-own-key"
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


def _save_preset(rpc: Rpc, presets_by_id: dict[str, Json], preset_id: str, **extra: Any) -> Json:
    preset = presets_by_id[preset_id]
    return rpc.call(
        "coding_harness.save",
        {
            "id": preset["id"],
            "name": preset["name"],
            "command": preset["command"],
            "args": preset["args"],
            "state_dirs": preset["state_dirs"],
            **extra,
        },
    )


def test_acp_preset_catalog_validation_hints_and_single_probe(
    client: TestClient,
    rpc: Rpc,
) -> None:
    expected_order = [
        "opencode",
        "openhands",
        "qwen",
        "hermes",
        "kimi",
        "goose",
        "cline",
        "gemini",
        "claude-acp",
        "codex-acp",
        "amp",
    ]
    initial = rpc.call("coding_harness.read")
    presets_by_id = {each["id"]: each for each in initial["presets"]}
    _save_preset(rpc, presets_by_id, "openhands")
    _save_preset(rpc, presets_by_id, "qwen")
    rpc.call(
        "coding_harness.save",
        {
            "id": "custom-acp",
            "name": "Custom ACP",
            "command": "custom-cli",
            "args": ["acp"],
            "state_dirs": [".custom-acp"],
        },
    )

    disconnected = rpc.call("coding_harness.read")
    assert disconnected["computer_connected"] is False
    assert [each["id"] for each in disconnected["presets"]] == expected_order
    assert [each.id for each in OPEN_SOURCE_ACP_PRESETS] == expected_order
    for preset in disconnected["presets"]:
        spec = AcpHarness(
            id=preset["id"],
            name=preset["name"],
            command=preset["command"],
            args=tuple(preset["args"]),
            state_dirs=tuple(preset["state_dirs"]),
        )
        assert validate_acp_harness(spec) is None
        assert isinstance(preset["install_hint"], str) and preset["install_hint"].strip()
        assert preset["installed"] is None
    disconnected_items = {each["id"]: each for each in disconnected["harnesses"]}
    assert disconnected_items["acp:openhands"]["installed"] is None
    assert disconnected_items["acp:openhands"]["install_hint"]
    assert disconnected_items["acp:qwen"]["installed"] is None
    assert disconnected_items["acp:custom-acp"]["installed"] is None
    assert disconnected_items["acp:custom-acp"]["install_hint"] is None

    installed_cmds = {"opencode", "openhands", "goose", "custom-cli"}
    check_calls: list[list[str]] = []

    def device_handler(method: str, params: Json) -> Json:
        if method == "coding.check":
            cmds = list(params.get("commands", []))
            check_calls.append(cmds)
            return {"installed": {cmd: cmd in installed_cmds for cmd in cmds}}
        raise AssertionError(f"unexpected device method {method}")

    with (
        mac_on_the_line(client, "mac_commands") as mac,
        mac.serving(cast(Any, _DeviceResponder(device_handler))),
    ):
        connected = rpc.call("coding_harness.read")

    assert connected["computer_connected"] is True
    assert len(check_calls) == 1
    assert set(check_calls[0]) == {
        "opencode",
        "openhands",
        "qwen",
        "hermes",
        "kimi",
        "goose",
        "cline",
        "gemini",
        "npx",
        "amp",
        "custom-cli",
    }
    for preset in connected["presets"]:
        assert preset["installed"] is (preset["command"] in installed_cmds)
    connected_items = {each["id"]: each for each in connected["harnesses"]}
    assert connected_items["acp:openhands"]["installed"] is True
    assert connected_items["acp:qwen"]["installed"] is False
    assert connected_items["acp:custom-acp"]["installed"] is True


def test_new_acp_presets_cloud_computer_relay_without_leaking_vault_keys(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_cloud_computer: FakeCloudComputer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())
    for name, value in (
        ("OPENAI_API_KEY", "sk-openai-vault"),
        ("LLM_API_KEY", "sk-llm-vault"),
        ("DASHSCOPE_API_KEY", "sk-dashscope-vault"),
        ("MOONSHOT_API_KEY", "sk-moonshot-vault"),
        ("STRIPE_TEST_KEY", "sk_test_unrelated"),
    ):
        rpc.call("secret.save", {"name": name, "value": value})

    presets_by_id = {each["id"]: each for each in rpc.call("coding_harness.read")["presets"]}
    preset_ids = ("openhands", "qwen", "hermes", "opencode")
    for preset_id in preset_ids:
        _save_preset(rpc, presets_by_id, preset_id)

    session = rpc.call("session.create")["session_id"]
    for preset_id in preset_ids:
        fake_openai.reply(
            coding_agent(
                {**LAUNCH, "agent": f"acp:{preset_id}", "where": "cloud_computer"},
                f"launch-cloud-{preset_id}",
            )
        )
        fake_openai.reply(f"{preset_id} started.")
        rpc.submit(session, f"Run {preset_id} on the cloud computer.")

    starts = [r.body for r in fake_cloud_computer.requests if r.path == "/coding/start"]
    assert len(starts) == len(preset_ids)
    for preset_id, body in zip(preset_ids, starts, strict=True):
        preset = presets_by_id[preset_id]
        assert body["agent"] == "acp"
        assert "model_relay" in body
        assert body["harness"] == {
            "id": preset["id"],
            "name": preset["name"],
            "command": preset["command"],
            "args": preset["args"],
            "state_dirs": preset["state_dirs"],
        }
        assert body.get("secrets") == {}


def test_new_acp_presets_cloud_computer_explicit_provider_keys_skip_relay(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_cloud_computer: FakeCloudComputer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())
    cases = (
        ("openhands", "LLM_API_KEY", "sk-llm-user-key"),
        ("qwen", "DASHSCOPE_API_KEY", "sk-dashscope-user-key"),
        ("hermes", "MOONSHOT_API_KEY", "sk-moonshot-user-key"),
    )
    for _, key_name, key_value in cases:
        rpc.call("secret.save", {"name": key_name, "value": key_value})
    rpc.call("secret.save", {"name": "STRIPE_TEST_KEY", "value": "sk_test_unrelated"})

    presets_by_id = {each["id"]: each for each in rpc.call("coding_harness.read")["presets"]}
    for preset_id, _, _ in cases:
        _save_preset(rpc, presets_by_id, preset_id)

    session = rpc.call("session.create")["session_id"]
    for preset_id, key_name, _ in cases:
        fake_openai.reply(
            coding_agent(
                {
                    **LAUNCH,
                    "agent": f"acp:{preset_id}",
                    "where": "cloud_computer",
                    "secret_names": [key_name],
                },
                f"launch-key-{preset_id}",
            )
        )
        fake_openai.reply(f"{preset_id} started with key.")
        rpc.submit(session, f"Run {preset_id} with {key_name}.")

    starts = [r.body for r in fake_cloud_computer.requests if r.path == "/coding/start"]
    assert len(starts) == len(cases)
    for (preset_id, key_name, key_value), body in zip(cases, starts, strict=True):
        assert body["agent"] == "acp"
        assert body["harness"]["id"] == preset_id
        assert "model_relay" not in body
        assert body["secrets"][key_name] == key_value
        assert "STRIPE_TEST_KEY" not in body["secrets"]


def test_launching_openhands_and_opencode_on_mac_sends_exact_harness_and_relay(
    client: TestClient,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
) -> None:
    presets_by_id = {each["id"]: each for each in rpc.call("coding_harness.read")["presets"]}
    _save_preset(rpc, presets_by_id, "openhands", model="anthropic/claude-sonnet-4-5")
    _save_preset(rpc, presets_by_id, "opencode")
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

        fake_openai.reply(
            coding_agent({**LAUNCH, "agent": "acp:openhands", "where": "mac"}, "launch-openhands")
        )
        fake_openai.reply("OpenHands started.")
        rpc.submit(session, "Run OpenHands on my computer.")

        fake_openai.reply(
            coding_agent({**LAUNCH, "agent": "acp:opencode", "where": "mac"}, "launch-opencode")
        )
        fake_openai.reply("OpenCode started.")
        rpc.submit(session, "Run OpenCode on my computer.")

    assert len(seen_starts) == 2
    assert seen_starts[0]["agent"] == "acp"
    assert seen_starts[0]["harness"] == {
        "id": "openhands",
        "name": "OpenHands",
        "command": "openhands",
        "args": ["acp"],
        "state_dirs": [".openhands"],
    }
    assert seen_starts[0]["model"] == "anthropic/claude-sonnet-4-5"
    assert seen_starts[0]["relay"] is not None
    assert seen_starts[0]["relay"]["token"]

    assert seen_starts[1]["agent"] == "acp"
    assert seen_starts[1]["harness"] == {
        "id": "opencode",
        "name": "OpenCode",
        "command": "opencode",
        "args": ["acp"],
        "state_dirs": [],
    }
    assert seen_starts[1]["model"] is None
    assert seen_starts[1]["relay"] is not None
    assert seen_starts[1]["relay"]["token"]
