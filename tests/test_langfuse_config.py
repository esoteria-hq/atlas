"""`atlas langfuse set-address`: profilectl, as the profile's user, writes where its Traces are
copied into its config.yaml, keeping every other setting and the section's own."""

import pytest

from atlas import paths
from atlas.cli import main
from atlas.langfuse_config import langfuse_settings


def test_setting_the_address_keeps_the_rest_of_the_config(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-lf-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-lf-test")
    paths.config_file().write_text(
        "profile: dana\n# her own words\nlangfuse:\n  address: http://old:3000\n"
        "  environment: demo\ntimezone: Europe/London\n"
    )

    main(["langfuse", "set-address", "http://172.31.9.9:3000"])

    settings = langfuse_settings()
    assert settings is not None
    assert (settings.address, settings.environment) == ("http://172.31.9.9:3000", "demo")
    written = paths.config_file().read_text()
    assert "profile: dana" in written and "timezone: Europe/London" in written
    assert "# her own words" in written


def test_a_profile_with_no_config_gets_one(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-lf-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-lf-test")
    paths.config_file().unlink(missing_ok=True)

    main(["langfuse", "set-address", "http://172.31.9.9:3000/"])

    settings = langfuse_settings()
    assert settings is not None and settings.address == "http://172.31.9.9:3000"


def test_an_address_that_isnt_one_is_refused() -> None:
    with pytest.raises(SystemExit) as refused:
        main(["langfuse", "set-address", "langfuse.internal"])

    assert refused.value.code == 2
