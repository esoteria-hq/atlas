"""What the machine broker hands each booting cloud computer for Web Bot Auth: Atlas's signing
key and the address of its key directory, only while signing is switched on and the server has
both a key and a public https address."""

from pathlib import Path

from atlas.web_bot_auth import for_machines

KEY = "n4Ni-HpISpVObnQMW0wOhCKROaIKqKtW_2ZYb2p9KcU"


def test_switched_on_with_a_key_and_an_address_machines_sign(tmp_path: Path) -> None:
    server_url = tmp_path / "server-url"
    server_url.write_text("https://atlas.esoteria.ai\n")

    signing = for_machines(True, {"WEB_BOT_AUTH_KEY": KEY}, server_url)

    assert signing == {"key": KEY, "agent": "https://atlas.esoteria.ai"}


def test_machines_sign_nothing_until_everything_is_there(tmp_path: Path) -> None:
    server_url = tmp_path / "server-url"
    keys = {"WEB_BOT_AUTH_KEY": KEY}

    assert for_machines(True, keys, server_url) is None  # no public address yet
    server_url.write_text("https://atlas.esoteria.ai\n")
    assert for_machines(False, keys, server_url) is None  # switched off (before registering)
    assert for_machines(True, {}, server_url) is None
    assert for_machines(True, {"WEB_BOT_AUTH_KEY": "not-a-key"}, server_url) is None
    server_url.write_text("http://10.0.0.5\n")
    assert for_machines(True, keys, server_url) is None  # a directory is read over https only
