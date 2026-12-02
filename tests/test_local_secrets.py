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


def test_a_secret_is_read_from_disk_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "credentials" / "request-keys.key"
    reads: list[Path] = []
    read_bytes = Path.read_bytes

    def counted(self: Path) -> bytes:
        reads.append(self)
        return read_bytes(self)

    monkeypatch.setattr(Path, "read_bytes", counted)

    first = [secret(path) for _ in range(3)]

    assert len(set(first)) == 1
    assert reads == [path]
