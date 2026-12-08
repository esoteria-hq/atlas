"""A provider key the user pastes in Settings goes into the profile's key file and is read from
there at once, with no restart; removing it leaves every other line as it was."""

import stat

import pytest

from atlas import paths, provider_keys
from atlas.credential_values import redact_values


def test_a_saved_key_is_read_at_once_and_kept_for_the_profiles_user_only() -> None:
    paths.key_file().write_text("DEEPSEEK_API_KEY=model-key\n")

    provider_keys.save("GROQ_API_KEY", "  gsk_the-users-key  ")

    assert provider_keys.value("GROQ_API_KEY") == "gsk_the-users-key"
    assert paths.key_file().read_text() == (
        "DEEPSEEK_API_KEY=model-key\nGROQ_API_KEY=gsk_the-users-key\n"
    )
    assert stat.S_IMODE(paths.key_file().stat().st_mode) == 0o600
    assert "gsk_the-users-key" not in redact_values("the key gsk_the-users-key")


def test_a_key_saved_again_replaces_the_one_before() -> None:
    provider_keys.save("GROQ_API_KEY", "gsk_first-key")
    provider_keys.save("GROQ_API_KEY", "gsk_second-key")

    assert provider_keys.value("GROQ_API_KEY") == "gsk_second-key"
    assert paths.key_file().read_text() == "GROQ_API_KEY=gsk_second-key\n"


def test_removing_a_key_leaves_the_other_lines() -> None:
    paths.key_file().write_text("DEEPSEEK_API_KEY=model-key\nGROQ_API_KEY=gsk_the-users-key\n")

    provider_keys.remove("GROQ_API_KEY")

    assert provider_keys.value("GROQ_API_KEY") is None
    assert paths.key_file().read_text() == "DEEPSEEK_API_KEY=model-key\n"


def test_removing_a_key_loaded_from_the_key_file_at_boot_clears_it_immediately(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths.key_file().write_text("EXA_API_KEY=exa-boot-key-12345\n")
    monkeypatch.setenv("EXA_API_KEY", "exa-boot-key-12345")

    provider_keys.remove("EXA_API_KEY")

    assert provider_keys.value("EXA_API_KEY") is None
    assert provider_keys.where("EXA_API_KEY") is None


def test_replacing_a_key_loaded_at_boot_updates_the_process_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths.key_file().write_text("EXA_API_KEY=exa-old-key-12345\n")
    monkeypatch.setenv("EXA_API_KEY", "exa-old-key-12345")

    provider_keys.save("EXA_API_KEY", "exa-new-key-67890")

    assert provider_keys.value("EXA_API_KEY") == "exa-new-key-67890"
    assert provider_keys.where("EXA_API_KEY") == "key_file"


def test_a_key_the_engine_started_with_is_read_when_the_file_has_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "gsk_from-the-service")

    assert provider_keys.value("GROQ_API_KEY") == "gsk_from-the-service"
    assert provider_keys.where("GROQ_API_KEY") == "environment"

    provider_keys.save("GROQ_API_KEY", "gsk_pasted-in-settings")

    assert provider_keys.value("GROQ_API_KEY") == "gsk_pasted-in-settings"
    assert provider_keys.where("GROQ_API_KEY") == "key_file"


@pytest.mark.parametrize(
    ("typed", "said"),
    [
        ("", "Paste a key first."),
        ("short", "That key is too short to be a real key."),
        ("two words-in-a-key", "A key has no spaces or line breaks."),
        ("line\nbreak-in-a-key", "A key has no spaces or line breaks."),
    ],
)
def test_a_key_that_cant_be_one_is_refused_before_anything_is_written(
    typed: str, said: str
) -> None:
    with pytest.raises(provider_keys.KeyRefused, match=said):
        provider_keys.save("GROQ_API_KEY", typed)

    assert not paths.key_file().exists()


def test_only_a_providers_key_name_can_be_written() -> None:
    with pytest.raises(ValueError):
        provider_keys.save("PATH", "/usr/bin-and-more")


@pytest.mark.parametrize(
    "bad",
    [
        "sk-live$(id)",
        "sk-live;touch/tmp/x",
        "sk-live`whoami`",
        'sk-live"quoted"',
        "sk-live'single'",
    ],
)
def test_shell_metacharacters_are_refused_in_provider_keys(bad: str) -> None:
    with pytest.raises(provider_keys.KeyRefused, match="cannot have"):
        provider_keys.save("EXA_API_KEY", bad)
    assert not paths.key_file().exists()


def test_key_file_reads_quoted_and_exported_lines() -> None:
    from atlas import key_file

    paths.key_file().write_text(
        "# comment\nexport EXA_API_KEY=\"exa-quoted-12345\"\nTAVILY_API_KEY='tvly-single-67890'\n",
        encoding="utf-8",
    )
    loaded = key_file.values({"EXA_API_KEY", "TAVILY_API_KEY"})
    assert loaded == {
        "EXA_API_KEY": "exa-quoted-12345",
        "TAVILY_API_KEY": "tvly-single-67890",
    }
