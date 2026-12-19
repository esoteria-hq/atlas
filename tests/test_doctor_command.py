"""`atlas doctor`: self-hosted installation and runtime diagnostics without leaking secrets."""

import base64
import json
from contextlib import closing
from pathlib import Path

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


def test_doctor_fails_when_vault_key_is_malformed_or_cannot_open_sealed_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import base64
    import secrets

    from atlas import doctor_command, paths
    from atlas.integrations import tokens

    monkeypatch.setenv("ATLAS_VAULT_KEY", "not-a-valid-key")
    by_name = {item.name: item for item in doctor_command.collect_checks()}
    assert by_name["vault_key"].status == "fail"
    assert "32-byte" in by_name["vault_key"].detail

    good_key = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
    other_key = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
    monkeypatch.setenv("ATLAS_VAULT_KEY", good_key)
    tokens.write_private(paths.credentials_dir() / "speech-keys.json", {"deepgram": "dg-secret"})

    monkeypatch.setenv("ATLAS_VAULT_KEY", other_key)
    by_name_wrong = {item.name: item for item in doctor_command.collect_checks()}
    assert by_name_wrong["vault_key"].status == "fail"
    assert "speech-keys.json" in by_name_wrong["vault_key"].detail


def test_doctor_checks_typescript_atlas_chrome_client_here_and_darwin_sealed_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import secrets
    import sys

    from atlas import browsing_place, doctor_command, key_file, paths
    from atlas.integrations import tokens

    # Canvas compiler check looks for typescript (not esbuild).
    fake_checkout = tmp_path / "checkout"
    (fake_checkout / "desktop" / "node_modules" / "typescript").mkdir(parents=True)
    monkeypatch.setattr(paths, "checkout", lambda: fake_checkout)
    checks = {item.name: item for item in doctor_command.collect_checks()}
    assert checks["canvas_compiler"].status == "ok"

    # Browser check accepts configured Atlas's Chrome and rejects snap Chromium on Linux.
    monkeypatch.setattr(browsing_place, "atlas_chrome_address", lambda: "http://127.0.0.1:8791")
    checks = {item.name: item for item in doctor_command.collect_checks()}
    assert checks["browser"].status == "ok"
    assert "8791" in checks["browser"].detail

    monkeypatch.setattr(browsing_place, "atlas_chrome_address", lambda: None)

    def fake_which(name: str) -> str | None:
        return "/snap/bin/chromium" if name == "chromium" else None

    monkeypatch.setattr("shutil.which", fake_which)
    if sys.platform == "linux":
        checks = {item.name: item for item in doctor_command.collect_checks()}
        assert checks["browser"].status == "warn"

    # Sealed profile with no Vault key fails even on darwin.
    good_key = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
    monkeypatch.setenv("ATLAS_VAULT_KEY", good_key)
    tokens.write_private(paths.credentials_dir() / "speech-keys.json", {"deepgram": "dg-secret"})
    monkeypatch.delenv("ATLAS_VAULT_KEY", raising=False)
    monkeypatch.setattr(key_file, "os_keychain_vault_key", lambda: None)
    monkeypatch.setattr(sys, "platform", "darwin")
    checks = {item.name: item for item in doctor_command.collect_checks()}
    assert checks["vault_key"].status == "fail"


def test_doctor_probes_configured_cloud_computer_without_leaking_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from atlas import doctor_command
    from atlas.integrations.cloud_computer_config import save_cloud_computer

    cc_secret = "cc-super-secret-" + "z" * 24
    save_cloud_computer("http://127.0.0.1:18799", cc_secret)

    class _FakeResp:
        status = 200

        def __enter__(self) -> "_FakeResp":
            return self

        def __exit__(self, *_args: object) -> None:
            return None

    seen_headers: list[str] = []

    def fake_urlopen(req: object, timeout: float = 1.5) -> _FakeResp:
        del timeout
        headers = getattr(req, "headers", {})
        seen_headers.append(str(headers.get("Authorization", "")))
        return _FakeResp()

    monkeypatch.setattr(doctor_command, "urlopen", fake_urlopen)
    checks = {item.name: item for item in doctor_command.collect_checks()}
    assert checks["browser"].status == "ok"
    assert "18799" in checks["browser"].detail
    assert cc_secret not in checks["browser"].detail
    assert seen_headers == [f"Bearer {cc_secret}"]

    paths.cloud_computer_key().unlink()
    missing_key_checks = {item.name: item for item in doctor_command.collect_checks()}
    assert missing_key_checks["browser"].status == "warn"
    assert "key file is missing" in missing_key_checks["browser"].detail
