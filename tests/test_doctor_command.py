"""`atlas doctor`: self-hosted installation and runtime diagnostics without leaking secrets."""

import base64
import json
from contextlib import closing

import pytest
from pydantic import SecretStr

from atlas import key_file, paths
from atlas.cli import main
from atlas.store import model_keys
from atlas.store.db import connect


def test_doctor_reports_missing_setup_and_exits_nonzero(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exited:
        main(["doctor"])

    assert exited.value.code == 1
    out = capsys.readouterr().out
    assert "token" in out.lower()


def test_doctor_json_and_healthy_profile_never_leaks_secrets(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    vault_secret = base64.urlsafe_b64encode(bytes(range(32))).decode()
    key_file.replace(("ATLAS_VAULT_KEY",), {"ATLAS_VAULT_KEY": vault_secret})
    monkeypatch.setenv("ATLAS_VAULT_KEY", vault_secret)
    main(["setup", "--address", "http://127.0.0.1:8799"])
    token = json.loads(paths.client_file().read_text())["token"]
    api_key = "sk-doctor-secret-" + "x" * 30
    with closing(connect()) as db:
        model_keys.save(db, "openai", "gpt-5.4", SecretStr(api_key), now=1_780_000_000.0)
    capsys.readouterr()

    main(["doctor", "--json"])
    raw = capsys.readouterr().out
    assert token not in raw
    assert api_key not in raw
    assert vault_secret not in raw
    payload = json.loads(raw)
    by_name = {item["name"]: item for item in payload["checks"]}
    assert by_name["profile"]["status"] == "ok"
    assert by_name["vault_key"]["status"] == "ok"
    assert by_name["model"]["status"] == "ok"
    assert by_name["speech"]["status"] in ("ok", "warn")
