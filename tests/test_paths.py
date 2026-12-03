from pathlib import Path

import pytest

from atlas.paths import atlas_home, database, install_log, rolodex_dir, service_logs_dir


def test_atlas_home_is_the_isolated_home_during_tests(isolated_home: Path) -> None:
    assert atlas_home() == isolated_home


def test_atlas_home_defaults_to_dot_atlas_in_the_user_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ATLAS_HOME")
    monkeypatch.setenv("HOME", str(tmp_path))
    assert atlas_home() == tmp_path / ".atlas"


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
