"""A profile's local secrets: 32 random bytes each, made once, never a guessable key."""

from pathlib import Path

import pytest

from atlas.local_secrets import secret


@pytest.mark.parametrize("left", [b"", b"short"])
def test_an_emptied_or_short_secret_is_replaced_not_used(tmp_path: Path, left: bytes) -> None:
    path = tmp_path / "credentials" / "request-keys.key"
    path.parent.mkdir()
    path.write_bytes(left)

    made = secret(path)

    assert len(made) == 32
    assert path.read_bytes() == made
    assert path.stat().st_mode & 0o777 == 0o600
