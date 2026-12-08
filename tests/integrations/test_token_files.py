"""Two writers saving one connection's tokens at once (a reconnect and a refresh) each write a whole
file: neither fails, and what is read is one or the other, never a mix."""

import logging
from concurrent.futures import ThreadPoolExecutor

import pytest

from atlas import credential_values, paths
from atlas.integrations import tokens
from atlas.integrations.tokens import Tokens, load_tokens, save_tokens

CONNECTION = "concurrent"


def _saves(serial: int) -> None:
    for _ in range(200):
        save_tokens(CONNECTION, Tokens(f"access-{serial}" * 200, f"refresh-{serial}", None, ()))


def test_tokens_saved_at_once_never_fail_or_mix() -> None:
    with ThreadPoolExecutor(2) as pool:
        for done in [pool.submit(_saves, serial) for serial in (1, 2)]:
            done.result()

    stored = load_tokens(CONNECTION)
    assert stored is not None
    serial = stored.refresh_token.removeprefix("refresh-")
    assert stored.access_token == f"access-{serial}" * 200


def test_prime_credentials_skips_binary_keys_and_remembers_deepgram(
    caplog: pytest.LogCaptureFixture,
) -> None:
    folder = paths.credentials_dir()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Raw 32-byte non-UTF-8 binary key (like request-keys.key).
    (folder / "binary-hmac.key").write_bytes(b"\xff\xfe\x00\x81" * 8)
    tokens.write_private(folder / "speech-keys.json", {"deepgram": "dg-primed-secret-999"})

    caplog.set_level(logging.WARNING, logger="atlas.integrations.tokens")
    tokens.prime_credentials()

    assert "dg-primed-secret-999" not in credential_values.redact_values(
        "token=dg-primed-secret-999"
    )
    assert not any("unused private credential key" in rec.message for rec in caplog.records)
