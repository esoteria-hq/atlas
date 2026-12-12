"""`atlas connect`: the connect code of the Atlas on this computer, which the app on another
computer takes in Settings › Where Atlas runs, with how that computer reaches this engine."""

import base64
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.api.app import create_app
from atlas.cli import main


def _decoded(code: str) -> dict[str, object]:
    assert code.startswith("atlas1_"), code
    body = code.removeprefix("atlas1_")
    return json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))


def _code(said: str) -> str:
    return next(word for word in said.split() if word.startswith("atlas1_"))


def test_connect_prints_the_code_of_the_atlas_on_this_computer(
    capsys: pytest.CaptureFixture[str],
) -> None:
    main(["setup", "--address", "http://127.0.0.1:8711"])
    token = json.loads(paths.client_file().read_text())["token"]
    capsys.readouterr()

    main(["connect"])

    said = capsys.readouterr().out
    assert _decoded(_code(said)) == {"server_url": "http://127.0.0.1:8711", "token": token}
    assert "share it with no one" in said, "the code is a key to the user's Atlas"
    assert "--address" in said, "an address of 127.0.0.1 reaches only this computer"
    client = TestClient(create_app())
    assert client.get("/health", headers={"Authorization": f"Bearer {token}"}).is_success


def test_connect_from_another_computer_names_its_address_and_says_plain_http_is_unencrypted(
    capsys: pytest.CaptureFixture[str],
) -> None:
    main(["setup"])
    capsys.readouterr()

    main(["connect", "--address", "http://192.168.1.20:8700/"])

    said = capsys.readouterr().out
    assert _decoded(_code(said))["server_url"] == "http://192.168.1.20:8700"
    assert "unencrypted" in said and "Tailscale" in said and "HTTPS" in said
    assert "--address" not in said


def test_connect_over_https_needs_no_warning(capsys: pytest.CaptureFixture[str]) -> None:
    main(["setup"])
    capsys.readouterr()

    main(["connect", "--address", "HTTPS://atlas.example.com/"])

    said = capsys.readouterr().out
    assert _decoded(_code(said))["server_url"] == "https://atlas.example.com"
    assert "unencrypted" not in said


@pytest.mark.parametrize(
    "address", ["mac-mini:8700", "ftp://mac-mini", "http://", "http://a b:8700", "http://x:99999"]
)
def test_connect_refuses_what_isnt_a_web_address(
    address: str, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["setup"])
    capsys.readouterr()

    with pytest.raises(SystemExit) as refused:
        main(["connect", "--address", address])

    assert refused.value.code == 2
    said = capsys.readouterr()
    assert "isn't a web address" in said.err
    assert "atlas1_" not in said.out


def test_connect_before_atlas_is_set_up_here_says_to_set_it_up_first(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as refused:
        main(["connect"])

    assert refused.value.code == 1
    said = capsys.readouterr()
    assert "isn't set up on this computer" in said.err
    assert "atlas1_" not in said.out


def test_connect_while_the_app_here_uses_another_computer_gives_this_computers_own_code(
    capsys: pytest.CaptureFixture[str],
) -> None:
    main(["setup", "--address", "http://127.0.0.1:8711"])
    own = json.loads(paths.client_file().read_text())
    paths.client_here_file().write_text(json.dumps(own))
    paths.client_file().write_text(
        json.dumps({"server_url": "http://100.64.0.9:8700", "token": "theirs", "self_hosted": True})
    )
    capsys.readouterr()

    main(["connect"])

    assert _decoded(_code(capsys.readouterr().out)) == {
        "server_url": "http://127.0.0.1:8711",
        "token": own["token"],
    }


def test_connect_refuses_when_the_app_here_uses_another_computer_and_none_is_set_up_here(
    capsys: pytest.CaptureFixture[str],
) -> None:
    paths.client_file().write_text(
        json.dumps({"server_url": "http://100.64.0.9:8700", "token": "theirs", "self_hosted": True})
    )

    with pytest.raises(SystemExit) as refused:
        main(["connect"])

    assert refused.value.code == 1
    said = capsys.readouterr()
    assert "isn't set up on this computer" in said.err
    assert "theirs" not in said.out + said.err


def test_connect_works_after_setup_with_a_lan_address(capsys: pytest.CaptureFixture[str]) -> None:
    main(["setup", "--address", "http://192.168.1.20:8700"])
    token = json.loads(paths.client_file().read_text())["token"]
    capsys.readouterr()

    main(["connect"])

    said = capsys.readouterr().out
    assert _decoded(_code(said)) == {"server_url": "http://192.168.1.20:8700", "token": token}


def test_connect_new_mints_per_device_token(capsys: pytest.CaptureFixture[str]) -> None:
    main(["setup", "--address", "http://127.0.0.1:8700"])
    primary = json.loads(paths.client_file().read_text())["token"]
    capsys.readouterr()

    main(["connect", "--new", "--name", "Work laptop", "--address", "http://100.64.0.9:8700"])
    said = capsys.readouterr().out
    decoded = _decoded(_code(said))
    assert decoded["server_url"] == "http://100.64.0.9:8700"
    assert decoded["token"] != primary
    assert "Work laptop" in said
    assert "atlas token revoke" in said
    client = TestClient(create_app())
    assert client.get("/health", headers={"Authorization": f"Bearer {decoded['token']}"}).is_success


def test_connect_tailscale_and_ssh_helpers(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from atlas import connect_command

    main(["setup", "--address", "http://127.0.0.1:8712"])
    capsys.readouterr()

    monkeypatch.setattr(connect_command, "_tailscale_ipv4", lambda: "100.99.88.77")
    main(["connect", "--tailscale"])
    ts_out = capsys.readouterr().out
    assert _decoded(_code(ts_out))["server_url"] == "http://100.99.88.77:8712"

    main(["connect", "--ssh"])
    ssh_out = capsys.readouterr().out
    assert _decoded(_code(ssh_out))["server_url"] == "http://127.0.0.1:8712"
    assert "ssh -N -L 8712:127.0.0.1:8712" in ssh_out


def test_connect_rejects_conflicting_flags_and_warns_when_listen_is_unset(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    main(["setup", "--address", "http://127.0.0.1:8700"])
    capsys.readouterr()

    with pytest.raises(SystemExit) as exited:
        main(["connect", "--tailscale", "--address", "http://192.168.1.20:8700"])
    assert exited.value.code == 2
    assert "at most one" in capsys.readouterr().err

    monkeypatch.delenv("ATLAS_IN_DOCKER", raising=False)
    monkeypatch.setenv("ATLAS_INSTALL_DIR", str(tmp_path))
    (tmp_path / "settings").write_text("port=8700\nlisten=\n", encoding="utf-8")

    main(["connect", "--address", "http://192.168.1.20:8700"])
    said = capsys.readouterr().out
    assert "127.0.0.1 only" in said
    assert "--listen" in said or "-Listen" in said


def test_connect_pair_generates_a_single_use_code_even_without_client_json(
    capsys: pytest.CaptureFixture[str],
) -> None:
    main(["setup"])
    paths.client_file().unlink()
    capsys.readouterr()
    main(["connect", "--pair", "--address", "https://atlas.example.com"])
    output = capsys.readouterr().out
    assert "atlas1_" not in output
    code = next(word for word in output.split() if word.startswith("atlas_pair1_"))
    body = json.loads(base64.urlsafe_b64decode(code.removeprefix("atlas_pair1_") + "=="))
    assert body["server_url"] == "https://atlas.example.com"
    assert "token" not in body
    client = TestClient(create_app())
    exchange = {"ticket": body["ticket"], "name": "My iPhone"}
    paired = client.post("/pairing/exchange", json=exchange)
    assert paired.status_code == 200
    assert client.post("/pairing/exchange", json=exchange).status_code == 401
    main(["token", "list"])
    listed = capsys.readouterr().out
    assert paired.json()["device_id"] in listed
    assert "My iPhone" in listed
    assert paired.json()["token"] not in listed


def test_pair_refuses_unreachable_or_plain_remote_addresses(
    capsys: pytest.CaptureFixture[str],
) -> None:
    main(["setup"])
    capsys.readouterr()
    for args in ([], ["--new"], ["--ssh"], ["--address", "http://192.168.1.1:8700"]):
        with pytest.raises(SystemExit) as exc:
            main(["connect", "--pair", *args])
        assert exc.value.code == 2
        assert "atlas" not in capsys.readouterr().out
