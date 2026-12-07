"""Remembered credential values are masked in every form they travel in, however many there are."""

import base64
import re
import secrets
import time
from urllib.parse import quote

import pytest

from atlas import credential_values
from atlas.credential_values import redact_values, remember


def test_a_remembered_value_is_masked_in_each_form_it_travels_in() -> None:
    token = "ya29.a0Af+H/kQ=secret"
    remember(token)
    encoded = base64.b64encode(token.encode()).decode()
    text = f"plain {token}; url {quote(token, safe='')}; hex {token.encode().hex()}; b64 {encoded}"

    assert redact_values(text) == (
        "plain [REDACTED]; url [REDACTED]; hex [REDACTED]; b64 [REDACTED]"
    )


def test_a_value_inside_a_longer_remembered_one_masks_the_longer_whole() -> None:
    remember("sk-live-abcdefgh")
    remember("sk-live-abcdefgh-rotated")

    assert redact_values("old sk-live-abcdefgh, new sk-live-abcdefgh-rotated.") == (
        "old [REDACTED], new [REDACTED]."
    )


def test_masking_a_long_text_stays_quick_with_every_value_a_process_keeps_remembered(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    built = 0
    build = credential_values._compile  # pyright: ignore[reportPrivateUsage] - counts the matcher's builds

    def counted(forms: set[str]) -> re.Pattern[str]:
        nonlocal built
        built += 1
        return build(forms)

    monkeypatch.setattr(credential_values, "_compile", counted)
    tokens = [secrets.token_urlsafe(24) for _ in range(8192)]
    for token in tokens:
        remember(token)
    text = "Renew 40 seats for Acme and send the quote by Friday. " * 2000 + tokens[-1]
    masked = redact_values(text)
    start = time.perf_counter()
    for _ in range(5):
        redact_values(text)
    took = time.perf_counter() - start
    remember(secrets.token_urlsafe(24))
    redact_values(text)

    assert masked.endswith("Friday. [REDACTED]")
    assert built == 2, f"the matcher was built {built} times: once per change to the values"
    assert took < 2, (
        f"five masks took {took:.1f} s: one pattern shaped as a trie takes well under a second a"
        " text, a flat alternation of 8192 values' forms tens of seconds"
    )
