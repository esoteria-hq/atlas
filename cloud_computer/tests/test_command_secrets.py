"""The user's secrets for commands: each command gets the secrets its request carries as
environment variables, with `ATLAS_SECRET_NAMES` naming them, as Grok Bot's box secrets reach its
commands; the machine keeps none (a background command's receipt holds no value), and a name the
runtime sets itself is refused
(docs/adr/2026-11-02-the-cloud-computers-commands-get-the-users-secrets.md)."""

import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cloud_computer.command_secrets import checked
from tests.conftest import service_on

TASK = {"session_id": "a", "trigger": "chat", "task_id": "deploy"}
SECRETS = {"STRIPE_API_KEY": "sk_live_stripe_value_1", "OPENAI_API_KEY": "sk-openai-value-22"}


def _run(service: TestClient, command: str, secrets: dict[str, str] | None = None) -> str:
    ran = service.post(
        "/terminal/run",
        json={
            "command": command,
            "timeout": 30,
            **TASK,
            **({"secrets": secrets} if secrets else {}),
        },
    )
    assert ran.status_code == 200, ran.text
    return str(ran.json()["output"])


def test_a_command_gets_each_secret_and_their_names(tmp_path: Path) -> None:
    with service_on(tmp_path) as service:
        output = _run(service, 'printf "%s|%s" "$STRIPE_API_KEY" "$ATLAS_SECRET_NAMES"', SECRETS)

    assert output == "sk_live_stripe_value_1|OPENAI_API_KEY,STRIPE_API_KEY"


def test_a_command_carrying_none_sees_none(tmp_path: Path) -> None:
    with service_on(tmp_path) as service:
        _run(service, "true", SECRETS)

        output = _run(service, 'printf "%s|%s" "${STRIPE_API_KEY:-none}" "${ATLAS_SECRET_NAMES:-}"')

    assert output == "none|"


def test_a_background_command_gets_them_and_its_receipt_keeps_no_value(tmp_path: Path) -> None:
    with service_on(tmp_path) as service:
        started = service.post(
            "/terminal/start",
            json={
                "command": 'printf "%s" "${#OPENAI_API_KEY}"',
                "timeout": 30,
                "command_id": "length-of-key",
                "secrets": SECRETS,
                **TASK,
            },
        )
        assert started.status_code == 200, started.text
        deadline = time.monotonic() + 30
        while True:
            status = service.post(
                "/terminal/status", json={"command_id": "length-of-key", **TASK}
            ).json()
            if status["status"] != "running" or time.monotonic() > deadline:
                break
            time.sleep(0.1)

    assert status["output"] == str(len(SECRETS["OPENAI_API_KEY"]))
    kept = b"".join(path.read_bytes() for path in tmp_path.rglob("*") if path.is_file())
    assert all(value.encode() not in kept for value in SECRETS.values())


def test_a_name_the_runtime_sets_itself_is_refused(tmp_path: Path) -> None:
    with service_on(tmp_path) as service:
        for name in ("PATH", "HOME", "LD_PRELOAD", "XDG_CONFIG_HOME", "ATLAS_SECRET_NAMES", "A-B"):
            refused = service.post(
                "/terminal/run",
                json={"command": "true", "timeout": 30, "secrets": {name: "value"}, **TASK},
            )
            assert refused.status_code == 422, (name, refused.text)


def test_a_value_too_short_to_mask_is_refused(tmp_path: Path) -> None:
    with service_on(tmp_path) as service:
        refused = service.post(
            "/terminal/run",
            json={"command": "true", "timeout": 30, "secrets": {"PIN": "1234567"}, **TASK},
        )

    assert refused.status_code == 422, refused.text
    assert "at least 8 characters" in refused.text


def test_a_secret_a_background_command_prints_is_kept_out_of_its_private_receipt(
    tmp_path: Path,
) -> None:
    with service_on(tmp_path) as service:
        started = service.post(
            "/terminal/start",
            json={
                # Still running while it is polled, so the receipt is saved mid-way too.
                "command": 'printf "Bearer %s" "$STRIPE_API_KEY"; sleep 1',
                "timeout": 30,
                "command_id": "prints-the-key",
                "secrets": SECRETS,
                **TASK,
            },
        )
        assert started.status_code == 200, started.text
        deadline = time.monotonic() + 30
        printed_while_running = False
        while True:
            status = service.post(
                "/terminal/status", json={"command_id": "prints-the-key", **TASK}
            ).json()
            receipts = list((tmp_path / "commands").glob("*.json"))
            if status["status"] == "running" and status["output"]:
                printed_while_running = True
                held = b"".join(path.read_bytes() for path in receipts)
                assert SECRETS["STRIPE_API_KEY"].encode() not in held
            if status["status"] != "running" or time.monotonic() > deadline:
                break
            time.sleep(0.1)

    assert printed_while_running
    assert status["output"] == "Bearer [REDACTED]"
    receipts = list((tmp_path / "commands").glob("*.json"))
    assert receipts
    kept = b"".join(path.read_bytes() for path in tmp_path.rglob("*") if path.is_file())
    assert all(value.encode() not in kept for value in SECRETS.values())
    assert all(path.stat().st_mode & 0o077 == 0 for path in receipts)


@pytest.mark.parametrize(
    ("values", "problem"),
    [
        ({"TOKEN": "é" * 16385}, "too long"),
        ({f"TOKEN_{i}": "é" * 16384 for i in range(3)}, "96 KiB"),
    ],
)
def test_limits_count_utf8_bytes(values: dict[str, str], problem: str) -> None:
    with pytest.raises(ValueError, match=problem):
        checked(values)
