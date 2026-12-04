"""`atlas langfuse set` and `off`: the user copies this profile's Traces to their own Langfuse,
its address in config.yaml and its two keys in the profile's key file, every other line of both
kept as it was; switched off, the address and keys go and nothing is copied."""

import io
import stat

import pytest

from atlas import paths
from atlas.cli import main
from atlas.langfuse_config import langfuse_settings

PUBLIC = "pk-lf-1a2b3c4d-0000-4000-8000-000000000001"
SECRET = "sk-lf-1a2b3c4d-0000-4000-8000-000000000002"
OTHER_KEYS = b"ATLAS_VAULT_KEY=c2VjcmV0LXZhdWx0LWtleQ==\n# kept as written\nOPENAI_API_KEY=sk-own\n"


@pytest.fixture(autouse=True)
def no_keys_in_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)


def _langfuse(monkeypatch: pytest.MonkeyPatch, *argv: str, keys: str = "") -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO(keys))
    main(["langfuse", *argv])


def test_set_saves_the_address_and_both_keys_and_keeps_every_other_line(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    paths.config_file().write_text(
        "profile: dana\n# her own words\nlangfuse:\n  environment: demo\ntimezone: Europe/London\n"
    )
    paths.key_file().write_bytes(OTHER_KEYS + b"LANGFUSE_PUBLIC_KEY=pk-lf-old\n")

    _langfuse(monkeypatch, "set", "https://cloud.langfuse.com/", keys=f"{PUBLIC}\n{SECRET}\n")

    settings = langfuse_settings()
    assert settings is not None
    assert (settings.address, settings.public_key, settings.secret_key, settings.environment) == (
        "https://cloud.langfuse.com",
        PUBLIC,
        SECRET,
        "demo",
    )
    assert paths.key_file().read_bytes() == (
        OTHER_KEYS + f"LANGFUSE_PUBLIC_KEY={PUBLIC}\nLANGFUSE_SECRET_KEY={SECRET}\n".encode()
    )
    assert stat.S_IMODE(paths.key_file().stat().st_mode) == 0o600
    config = paths.config_file().read_text()
    assert config.startswith("profile: dana\n# her own words\n")
    assert config.endswith("timezone: Europe/London\n")
    assert "https://cloud.langfuse.com" in capsys.readouterr().out


def test_a_profile_with_no_config_or_key_file_gets_both(monkeypatch: pytest.MonkeyPatch) -> None:
    paths.config_file().unlink(missing_ok=True)
    paths.key_file().unlink(missing_ok=True)

    _langfuse(monkeypatch, "set", "http://127.0.0.1:3000", keys=f"{PUBLIC}\n{SECRET}\n")

    settings = langfuse_settings()
    assert settings is not None and settings.address == "http://127.0.0.1:3000"
    assert stat.S_IMODE(paths.key_file().stat().st_mode) == 0o600


def test_the_key_files_keys_count_over_the_ones_the_engine_started_with(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-lf-from-the-start")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-lf-from-the-start")

    _langfuse(monkeypatch, "set", "https://us.cloud.langfuse.com", keys=f"{PUBLIC}\n{SECRET}\n")

    settings = langfuse_settings()
    assert settings is not None and (settings.public_key, settings.secret_key) == (PUBLIC, SECRET)


@pytest.mark.parametrize(
    ("address", "keys"),
    [
        ("cloud.langfuse.com", f"{PUBLIC}\n{SECRET}\n"),
        ("ftp://cloud.langfuse.com", f"{PUBLIC}\n{SECRET}\n"),
        ("https://cloud.langfuse.com", f"{SECRET}\n{PUBLIC}\n"),
        ("https://cloud.langfuse.com", f"{PUBLIC}\n"),
        ("https://cloud.langfuse.com", f"{PUBLIC}\nsk-lf-a b$(reboot)\n"),
    ],
)
def test_a_wrong_address_or_key_is_refused_and_nothing_written(
    monkeypatch: pytest.MonkeyPatch, address: str, keys: str
) -> None:
    paths.config_file().write_text("profile: dana\n")
    paths.key_file().write_bytes(OTHER_KEYS)

    with pytest.raises(SystemExit) as refused:
        _langfuse(monkeypatch, "set", address, keys=keys)

    assert refused.value.code == 2
    assert paths.config_file().read_text() == "profile: dana\n"
    assert paths.key_file().read_bytes() == OTHER_KEYS
    assert langfuse_settings() is None


def test_off_removes_the_address_and_keys_and_keeps_every_other_line(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths.config_file().write_text("profile: dana\n")
    paths.key_file().write_bytes(OTHER_KEYS)
    _langfuse(monkeypatch, "set", "https://cloud.langfuse.com", keys=f"{PUBLIC}\n{SECRET}\n")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", PUBLIC)
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", SECRET)

    _langfuse(monkeypatch, "off")

    assert langfuse_settings() is None
    assert paths.key_file().read_bytes() == OTHER_KEYS
    assert "langfuse.com" not in paths.config_file().read_text()
    assert "profile: dana\n" in paths.config_file().read_text()


def test_off_with_nothing_set_up_changes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    paths.config_file().write_text("profile: dana\n")
    paths.key_file().write_bytes(OTHER_KEYS)

    _langfuse(monkeypatch, "off")

    assert paths.config_file().read_text() == "profile: dana\n"
    assert paths.key_file().read_bytes() == OTHER_KEYS
