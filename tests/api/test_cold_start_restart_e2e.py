"""Real-process cold-start restart persistence and vault-key refusal checks."""

from __future__ import annotations

import json
import signal
from pathlib import Path
from typing import cast

import pytest

from atlas.vault_key_needed import NO_VAULT_KEY
from tests.api.cold_start_helpers import (
    VAULT_KEY_A,
    VAULT_KEY_B,
    Json,
    free_port,
    live_engine,
    live_ws,
    run_atlas,
    setup_profile,
)
from tests.waits import HANG_GUARD

pytestmark = pytest.mark.no_database


def test_cold_start_vault_sealing_and_routine_survive_clean_restart_and_bad_keys(
    tmp_path: Path,
) -> None:
    home = tmp_path / "restart-home"
    port = free_port()
    token = setup_profile(home, port)

    with live_engine(home, port, token, vault_key=VAULT_KEY_A) as first_proc:
        with live_ws(port, token) as ws:
            status_before = ws.call("vault.status")
            assert status_before["available"] is True
            assert status_before["sealed_entries"] == 0

            saved_login = ws.call(
                "vault.save_login",
                {
                    "login": {
                        "sites": ["https://acme.example"],
                        "username": "dana",
                        "password": "correct-horse-9",
                    }
                },
            )
            login_id = str(saved_login["id"])

            status_after = ws.call("vault.status")
            assert status_after["sealed_entries"] == 1

            saved_routine = ws.call(
                "routine.save",
                {
                    "name": "Monday check",
                    "instruction": "Review open renewal deals and summarize changes.",
                    "trigger": {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"},
                },
            )
            routine_id = str(saved_routine["routine"]["id"])

        first_proc.send_signal(signal.SIGTERM)
        exit_code = first_proc.wait(timeout=HANG_GUARD)
        assert exit_code in (0, -signal.SIGTERM)

    missing_key = run_atlas(
        home, ["serve", "--host", "127.0.0.1", "--port", str(free_port())], vault_key=None
    )
    assert missing_key.returncode == NO_VAULT_KEY
    assert "Vault key is missing" in missing_key.stderr
    assert (home / "engine-cant-start.txt").is_file()

    wrong_key = run_atlas(
        home, ["serve", "--host", "127.0.0.1", "--port", str(free_port())], vault_key=VAULT_KEY_B
    )
    assert wrong_key.returncode == NO_VAULT_KEY
    assert "doesn't match" in wrong_key.stderr
    assert (home / "engine-cant-start.txt").is_file()

    second_port = free_port()
    with live_engine(home, second_port, token, vault_key=VAULT_KEY_A):
        assert not (home / "engine-cant-start.txt").exists()
        with live_ws(second_port, token) as ws:
            status_restarted = ws.call("vault.status")
            assert status_restarted["available"] is True
            assert status_restarted["sealed_entries"] == 1

            entries = cast(list[Json], ws.call("vault.list")["entries"])
            assert [entry["id"] for entry in entries] == [login_id]
            assert "correct-horse-9" not in json.dumps(entries)

            routines = cast(list[Json], ws.call("routine.list")["routines"])
            assert any(r["id"] == routine_id and r["name"] == "Monday check" for r in routines)
