import asyncio
import os
import sqlite3
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import NoReturn, cast

import pytest

from atlas import config, trace_profiles
from atlas.integrations.cloud_computer_answers import CloudComputerError
from atlas.paths import (
    atlas_home,
    config_file,
    database,
    install_log,
    profile_at,
    rolodex_dir,
    service_logs_dir,
)
from atlas.tools import skill_sources
from atlas.tools.registry import ToolContext
from atlas.tools.tool_context import CatalogContext, ServiceContext


def test_atlas_home_is_the_isolated_home_during_tests(isolated_home: Path) -> None:
    assert atlas_home() == isolated_home


def test_atlas_home_defaults_to_dot_atlas_in_the_user_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ATLAS_HOME")
    monkeypatch.setenv("HOME", str(tmp_path))
    assert atlas_home() == tmp_path / ".atlas"


def test_a_profile_at_another_home_holds_while_its_block_runs_and_the_old_one_comes_back(
    isolated_home: Path, tmp_path: Path
) -> None:
    with profile_at(tmp_path / "other"):
        assert atlas_home() == tmp_path / "other"
    assert atlas_home() == isolated_home


def test_a_profile_at_another_home_leaves_atlas_home_unset_when_it_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ATLAS_HOME")
    with profile_at(str(tmp_path)):
        assert atlas_home() == tmp_path
    assert "ATLAS_HOME" not in os.environ


def test_a_profile_at_another_home_comes_back_when_its_block_fails(
    isolated_home: Path, tmp_path: Path
) -> None:
    with pytest.raises(RuntimeError, match="failed"), profile_at(tmp_path):
        raise RuntimeError("failed")
    assert atlas_home() == isolated_home


def test_the_profile_database_is_atlas_db_in_the_profile_home(isolated_home: Path) -> None:
    assert database() == isolated_home / "atlas.db"


def test_the_rolodex_is_a_folder_in_the_profile_home(isolated_home: Path) -> None:
    assert rolodex_dir() == isolated_home / "rolodex"


def test_a_macs_engine_and_chrome_log_where_launchd_writes_them_and_linux_has_no_such_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))

    assert service_logs_dir("darwin") == tmp_path / "Library" / "Logs" / "Atlas"
    assert service_logs_dir("linux") is None


def test_the_installers_log_is_read_only_beside_a_checkout_the_installer_set_up(
    tmp_path: Path,
) -> None:
    code = tmp_path / "atlas" / "code"
    code.mkdir(parents=True)

    assert install_log(code) is None, "a developer's checkout has no installer's log"
    (tmp_path / "atlas" / ".atlas-install").touch()
    assert install_log(code) == tmp_path / "atlas" / "install.log"


def test_a_skill_folder_config_yaml_names_is_under_the_users_home_or_the_profiles(
    isolated_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    config_file().write_text("skills:\n  external_dirs: [~/mine, kept, /elsewhere/skills]\n")

    assert config.skill_roots() == (
        tmp_path / "home" / "mine",
        isolated_home / "kept",
        Path("/elsewhere/skills"),
    )


def test_an_admins_trace_reads_each_profile_under_the_servers_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "profiles"
    for name in ("ed", "dana"):
        (root / name / ".atlas").mkdir(parents=True)
        sqlite3.connect(root / name / ".atlas" / "atlas.db").close()
    (root / "fay").mkdir()

    def settings_in(path: Path | None) -> Path | None:
        return path

    monkeypatch.setattr(trace_profiles, "langfuse_settings", settings_in)

    with trace_profiles.opened(rep=None, every=True, root=root) as every:  # allow-word: rep
        assert [profile.name for profile in every] == ["dana", "ed"]
    with trace_profiles.one("ed", root=root) as database:
        opened_file = database.execute("PRAGMA database_list").fetchone()[2]
        assert Path(opened_file) == root / "ed" / ".atlas" / "atlas.db"
    with pytest.raises(trace_profiles.NoProfile), trace_profiles.one("fay", root=root):
        pass
    assert trace_profiles.langfuse("ed", root=root) == root / "ed" / ".atlas" / "config.yaml"


def test_a_checkouts_skills_are_looked_for_in_its_three_skill_folders(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    searched: list[str] = []

    def search(_computer: object, root: str, *_: object, **__: object) -> NoReturn:
        searched.append(root)
        raise CloudComputerError("no such folder")

    async def ask(_context: object, call: Callable[[object, object], object]) -> object:
        return call(None, None)

    def roots(_context: object) -> list[tuple[str, str]]:
        return [("checkout-1", "/work/repo")]

    def computer(_settings: object) -> object:
        return object()

    monkeypatch.setattr(skill_sources, "authorized_roots", roots)
    monkeypatch.setattr(skill_sources, "whole_cloud_computer", computer)
    monkeypatch.setattr(skill_sources.cloud_computer_files, "search_files", search)
    monkeypatch.setattr(skill_sources, "ask_whole_cloud_computer", ask)
    context = SimpleNamespace(catalog=CatalogContext(), services=ServiceContext())

    asyncio.run(skill_sources.refresh(cast(ToolContext, context)))

    assert searched == [
        "/work/repo/skills",
        "/work/repo/.atlas/skills",
        "/work/repo/.agents/skills",
    ]
