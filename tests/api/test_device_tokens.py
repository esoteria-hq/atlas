"""Per-device tokens stored hashed in tokens.json, per-token sign-out closing only that token's
sockets, and `atlas token list / revoke` CLI commands."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from atlas import paths
from atlas.api import auth
from atlas.api.app import create_app
from atlas.cli import main
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI


def test_device_token_sign_out_revokes_only_that_device_and_closes_only_its_sockets(
    isolated_home: Path, fake_openai: FakeOpenAI
) -> None:
    auth.save_token("primary-token")
    laptop, laptop_token = auth.create_device_token("Work laptop")
    ipad, ipad_token = auth.create_device_token("iPad")

    # Plaintext tokens are never written anywhere in ATLAS_HOME.
    for file in isolated_home.rglob("*"):
        if file.is_file():
            raw = file.read_bytes()
            assert laptop_token.encode() not in raw
            assert ipad_token.encode() not in raw

    app = create_app(openai=fake_openai.client())
    with (
        TestClient(app) as client,
        client.websocket_connect(
            "/ws", headers={"Authorization": f"Bearer {laptop_token}"}
        ) as ws_laptop,
        client.websocket_connect(
            "/ws", headers={"Authorization": f"Bearer {ipad_token}"}
        ) as ws_ipad,
    ):
        assert Rpc(ws_laptop).call("ping") == {}
        assert Rpc(ws_ipad).call("ping") == {}

        signed_out = client.post(
            "/account/sign-out", headers={"Authorization": f"Bearer {laptop_token}"}
        )
        assert signed_out.status_code == 200
        assert signed_out.json() == {"signed_out": 1}

        # Laptop socket closes with TOKEN_ENDED; iPad socket stays open and working!
        with pytest.raises(WebSocketDisconnect) as closed:
            ws_laptop.receive_json()
        assert closed.value.code == auth.TOKEN_ENDED

        assert Rpc(ws_ipad).call("ping") == {}
        assert (
            client.get("/health", headers={"Authorization": f"Bearer {laptop_token}"}).status_code
            == 401
        )
        assert (
            client.get("/health", headers={"Authorization": f"Bearer {ipad_token}"}).status_code
            == 200
        )
        assert (
            client.get("/health", headers={"Authorization": "Bearer primary-token"}).status_code
            == 200
        )

    remaining = [t.id for t in auth.list_device_tokens()]
    assert laptop.id not in remaining
    assert ipad.id in remaining


def test_cli_token_list_and_revoke(capsys: pytest.CaptureFixture[str]) -> None:
    auth.save_token("primary-token")
    rec, raw_token = auth.create_device_token("MacBook")
    capsys.readouterr()

    main(["token", "list"])
    listed = capsys.readouterr().out
    assert rec.id in listed
    assert "MacBook" in listed
    assert raw_token not in listed

    main(["token", "revoke", rec.id])
    revoked = capsys.readouterr().out
    assert rec.id in revoked
    assert auth.list_device_tokens() == []
    assert not auth.is_profile_token(raw_token)
    assert auth.is_profile_token("primary-token")
    assert paths.device_tokens().exists()
