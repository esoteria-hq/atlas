"""The LLM wiki's settings in the profile's config.yaml, each with its default, and its effort in
models.yaml; the long-task guards' numbers under execution:; and config.yaml parsed again only
once it changes."""

import getpass
import os
import time
from pathlib import Path
from typing import Any

import pytest
import yaml

from atlas import config, config_profile, paths


def test_long_tasks_are_guarded_by_hermess_numbers_unless_config_yaml_turns_them_down() -> None:
    policy = config.execution_policy()
    assert (
        policy.check_in_calls,
        policy.subagent_calls,
        policy.repeat_warn_after,
        policy.repeat_refuse_after,
        policy.tool_failure_warn_after,
        policy.tool_failure_stop_after,
        policy.web_searches_per_run,
    ) == (500, 250, 2, 5, 3, 8, 50)

    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    paths.config_file().write_text("execution:\n  iterations: 5\n  check_in_calls: 10\n")
    turned_down = config.execution_policy()

    assert (turned_down.iterations, turned_down.check_in_calls, turned_down.subagent_calls) == (
        5,
        10,
        250,
    )


def test_a_check_in_never_set_to_zero_calls() -> None:
    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    paths.config_file().write_text("execution:\n  check_in_calls: 0\n")

    with pytest.raises(ValueError, match="check_in_calls"):
        config.execution_policy()


def test_a_config_from_before_atlas_stopped_checking_apps_still_loads() -> None:
    from atlas import config, paths

    paths.config_file().write_text("proactivity:\n  check_seconds: 900\n  catchup_days: 3\n")

    assert config.proactivity_settings().catchup_days == 3


def test_a_config_from_before_rounds_still_loads_and_its_end_of_day_hour_does_nothing() -> None:
    from atlas import config, paths

    paths.config_file().write_text("proactivity:\n  end_of_day_hour: 18\n  catchup_days: 3\n")

    settings = config.proactivity_settings()
    assert settings.catchup_days == 3
    assert "end_of_day_hour" not in settings.model_dump()


@pytest.mark.parametrize(
    "section,key", [("rolodex", "ai_concurrency"), ("llm_wiki", "concurrency")]
)
def _settled_config(text: str) -> None:
    """config.yaml holding `text`, last written a minute ago, as a profile's usually was."""
    file = paths.config_file()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text)
    a_minute_ago = time.time() - 60
    os.utime(file, (a_minute_ago, a_minute_ago))


@pytest.fixture
def parses(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Each text config parses as YAML, in order."""
    parsed: list[str] = []
    parse = yaml.safe_load

    def counted(text: str) -> Any:
        parsed.append(text)
        return parse(text)

    monkeypatch.setattr(yaml, "safe_load", counted)
    return parsed


def test_a_settled_config_is_parsed_once_however_often_it_is_read(parses: list[str]) -> None:
    _settled_config("rep_name: Dana\n")

    names = {config.rep_name() for _ in range(50)}

    assert (names, len(parses)) == ({"Dana"}, 1)


def test_a_change_to_a_settled_config_is_read_at_once() -> None:
    _settled_config("rep_name: Dana\n")
    assert config.rep_name() == "Dana"

    config.save_rep_name("Rosa")

    assert config.rep_name() == "Rosa"


def test_a_same_size_rewrite_in_place_that_keeps_the_old_time_is_still_read() -> None:
    _settled_config("rep_name: Dana\n")
    assert config.rep_name() == "Dana"
    before = paths.config_file().stat()
    # File times move in coarse ticks (a few ms on Linux): an edit comes at least a tick after
    # the write before it, so its status change time differs. On a fast runner the rewrite
    # landed in the same tick and nothing could tell it apart.
    time.sleep(0.05)

    with paths.config_file().open("r+") as file:
        file.write("rep_name: Rosa\n")
    os.utime(paths.config_file(), ns=(before.st_atime_ns, before.st_mtime_ns))

    assert config.rep_name() == "Rosa"


def test_a_setting_that_would_leave_config_yaml_unreadable_is_never_written() -> None:
    # Live 2026-11-13 (verify run 2026-11-13-05-25-28-90): a U+FFFF typed into Settings › Name
    # was written into config.yaml as typed. YAML refuses that character, so every read of the
    # settings after it failed, and every request with them ("Atlas hit an internal error").
    config.save_rep_name("Dana")
    before = paths.config_file().read_text()

    with pytest.raises(ValueError, match="config.yaml"):
        config.save_line("rep_name", '"Dana ￿"')

    assert paths.config_file().read_text() == before
    assert config.rep_name() == "Dana"


def test_a_config_written_just_now_is_parsed_every_time(parses: list[str]) -> None:
    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    paths.config_file().write_text("rep_name: Dana\n")

    config.rep_name()
    config.rep_name()

    assert len(parses) == 2


def test_a_self_hosted_atlas_reads_with_no_spending_limit_unless_the_user_sets_one() -> None:
    assert config.rolodex_settings() == config.RolodexSettings("21:00", None, None)

    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    paths.config_file().write_text("rolodex:\n  daily_usd: 2\n")
    assert config.rolodex_settings() == config.RolodexSettings("21:00", None, 2.0)


def test_the_rolodexs_readings_have_their_time_and_limits_and_refuse_bad_ones() -> None:
    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    paths.config_file().write_text("profile: dana\n")
    assert config.rolodex_settings() == config.RolodexSettings("21:00", 100.0, 5.0)

    paths.config_file().write_text(
        "profile: dana\nrolodex:\n  reading_time: '22:30'\n  daily_usd: 2\n"
    )
    assert config.rolodex_settings() == config.RolodexSettings("22:30", 100.0, 2.0)

    paths.config_file().write_text("rolodex:\n  first_fill_usd: lots\n")
    with pytest.raises(ValueError, match="rolodex.first_fill_usd"):
        config.rolodex_settings()
    paths.config_file().write_text("rolodex:\n  reading_time: tonight\n")
    with pytest.raises(ValueError, match="rolodex.reading_time"):
        config.rolodex_settings()


def test_a_server_profile_is_named_as_its_units_name_it_not_by_its_linux_user(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The server runs profile dana as Linux user atlas-dana, with ATLAS_HOME <homes>/dana/.atlas
    # and `--profile dana` (infra/server/systemd/atlas-serve@.service); config.yaml names none.
    homes = tmp_path / "profiles"
    monkeypatch.setattr(paths, "PROFILE_HOMES", homes)
    monkeypatch.setenv("ATLAS_HOME", str(homes / "dana" / ".atlas"))

    assert config.profile_name() == "dana"

    paths.config_file().parent.mkdir(parents=True)
    paths.config_file().write_text("profile: dana-test\n")
    assert config.profile_name() == "dana-test"


def test_off_the_server_a_profile_without_a_name_is_named_by_its_os_user() -> None:
    assert config.profile_name() == getpass.getuser()


def test_a_link_names_the_profile_the_gateway_routes_or_nobody(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(config_profile, "_served_as", None)

    assert (config.routed_name(), config.link_name()) == (None, "atlas")
    assert config.profile_name() == getpass.getuser()
    config.serve_as("verify")
    assert (config.routed_name(), config.link_name()) == ("verify", "verify")


def test_an_atlas_no_gateway_serves_is_self_hosted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config_profile, "_served_as", None)
    assert config.self_hosted()

    config.serve_as("verify")

    assert not config.self_hosted()


def test_the_engine_is_named_as_atlas_serve_profile_names_it_wherever_its_home_is(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A share link names the profile the gateway routes to: the engine's `--profile` (live
    # 2026-11-07, a website run's link named the Mac's user and opened "This link expired").
    monkeypatch.setattr(config_profile, "_served_as", None)
    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    paths.config_file().write_text("profile: from-config\n")

    config.serve_as("verify")

    assert config.profile_name() == "verify"


def test_hacker_news_is_on_until_the_user_switches_it_off() -> None:
    # Search tools that need no account (weather, places, flights) have no user switch; Hacker
    # News needs no account either.
    assert config.public_research_enabled("hacker_news")
    assert not config.public_research_enabled("polymarket")

    config.save_public_research("hacker_news", False)
    assert not config.public_research_enabled("hacker_news")
