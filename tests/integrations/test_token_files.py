"""Two writers saving one connection's tokens at once (a reconnect and a refresh) each write a whole
file: neither fails, and what is read is one or the other, never a mix."""

from concurrent.futures import ThreadPoolExecutor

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
