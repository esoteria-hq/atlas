"""The folders the engine reads itself where no Mac app answers for files, and the places it never
opens there, as data per platform."""

import json
from pathlib import Path

import pytest

from atlas import config, config_profile, paths
from atlas.devices import local_folders


def test_on_linux_the_engine_reads_the_home_folders_and_the_mounted_documents(
    tmp_path: Path,
) -> None:
    folders = local_folders.of("linux", tmp_path)

    assert folders is not None
    assert [(f.key, f.name, f.path) for f in folders] == [
        ("desktop", "Desktop", tmp_path / "Desktop"),
        ("documents", "Documents", tmp_path / "Documents"),
        ("downloads", "Downloads", tmp_path / "Downloads"),
        ("mounted", "Mounted documents", paths.atlas_home() / "documents"),
    ]


def test_on_a_mac_the_engine_reads_no_folder_itself(tmp_path: Path) -> None:
    assert local_folders.of("darwin", tmp_path) is None


def test_only_a_self_hosted_engine_off_a_mac_owns_the_files_of_its_computer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(config_profile, "_served_as", None)
    assert local_folders.owns_files_here("linux")
    assert not local_folders.owns_files_here("darwin")

    config.serve_as("dana")

    assert not local_folders.owns_files_here("linux")


def _config(text: str) -> None:
    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    paths.config_file().write_text(text)


def test_each_folder_is_on_until_config_yaml_switches_it_off(tmp_path: Path) -> None:
    folders = local_folders.of("linux", tmp_path)
    assert folders is not None
    assert [f.key for f in local_folders.switched_on(folders)] == [
        "desktop",
        "documents",
        "downloads",
        "mounted",
    ]

    _config("files:\n  downloads: off\n  mounted: false\n")

    assert [f.key for f in local_folders.switched_on(folders)] == ["desktop", "documents"]


def test_files_false_switches_every_folder_off(tmp_path: Path) -> None:
    folders = local_folders.of("linux", tmp_path)
    assert folders is not None
    _config("files: false\n")

    assert local_folders.switched_on(folders) == ()


@pytest.fixture
def off_limits(tmp_path: Path) -> local_folders.OffLimits:
    home = tmp_path / "home"
    (paths.atlas_home() / "documents").mkdir(parents=True)
    return local_folders.OffLimits.of("linux", home, account_home=tmp_path / "account")


@pytest.mark.parametrize(
    "where",
    [
        "home/.ssh/config",
        "home/.gnupg/pubring.kbx",
        "home/.aws/credentials",
        "home/.mozilla/firefox/profile/logins.json",
        "home/.config/google-chrome/Default/Login Data",
        "home/.local/share/keyrings/login.keyring",
        "home/.password-store/bank.gpg",
        "home/.bashrc",
        "account/.ssh/id_ed25519.pub",
        "home/Documents/id_rsa",
        "home/Documents/old keys/ID_ED25519.bak",
        "home/Desktop/server.pem",
        "home/Downloads/.env.local",
    ],
)
def test_where_keys_and_sign_ins_are_kept_is_off_limits(
    off_limits: local_folders.OffLimits, tmp_path: Path, where: str
) -> None:
    assert off_limits(str(tmp_path / where))


@pytest.mark.parametrize(
    "where",
    [
        "home/Documents/project/.ssh/config",
        "home/Documents/backup/.aws/credentials",
        "home/Desktop/old laptop/.gnupg/pubring.kbx",
        "home/Downloads/copy/.git-credentials",
        "home/Documents/copy/.netrc",
        "home/Documents/copy/.password-store/bank.gpg",
        "home/Documents/copy/.kube/config",
        "home/Documents/copy/.azure/accessTokens.json",
        "home/Documents/copy/.docker/config.json",
        "home/Documents/copy/.config/gcloud/credentials.db",
        "home/Documents/copy/.config/gh/hosts.yml",
        "home/Documents/copy/.config/git/credentials",
        "home/Documents/copy/.mozilla/firefox/profile/logins.json",
        "home/Documents/copy/.config/BraveSoftware/Default/Login Data",
        "home/Documents/copy/.config/Bitwarden/data.json",
        "home/Documents/copy/.local/share/keyrings/login.keyring",
        "atlas-home/documents/.ssh/server-notes.txt",
        "atlas-home/documents/home/.aws/credentials",
    ],
)
def test_where_keys_and_sign_ins_are_kept_is_off_limits_at_any_depth_of_an_open_folder(
    off_limits: local_folders.OffLimits, tmp_path: Path, where: str
) -> None:
    assert off_limits(str(tmp_path / where))


@pytest.mark.parametrize(
    "where",
    [
        "home/Documents/.bashrc",
        "home/Documents/.atlas/keys.env",
        "home/Documents/.docker/buildx/instances",
        "home/Desktop/.config/autostart/notes.desktop",
        "atlas-home/documents/.profile",
        "atlas-home/documents/.atlas/keys.env",
    ],
)
def test_the_places_off_limits_at_home_are_off_limits_at_each_open_folder_too(
    off_limits: local_folders.OffLimits, tmp_path: Path, where: str
) -> None:
    assert off_limits(str(tmp_path / where))


SHARED = json.loads(
    (Path(__file__).parents[2] / "atlas" / "devices" / "off_limits.json").read_text()
)


@pytest.mark.parametrize("name", SHARED["secrets"])
def test_each_name_the_mac_app_shares_is_off_limits_at_any_depth(
    off_limits: local_folders.OffLimits, tmp_path: Path, name: str
) -> None:
    # The Mac app's Files reads the same list (desktop/tests/main/mac-files-secrets.test.ts).
    assert off_limits(str(tmp_path / "home" / name))
    assert off_limits(str(tmp_path / "home" / "Documents" / "project" / name / "inside"))


@pytest.mark.parametrize("name", SHARED["at_roots"])
def test_each_name_the_mac_app_shares_at_a_root_is_off_limits_only_there(
    off_limits: local_folders.OffLimits, tmp_path: Path, name: str
) -> None:
    assert off_limits(str(tmp_path / "home" / name))
    assert off_limits(str(tmp_path / "home" / "Documents" / name))
    assert not off_limits(str(tmp_path / "home" / "Documents" / "project" / name))


@pytest.mark.parametrize(
    "where",
    [
        "home/Documents/ssh-notes/plan.md",
        "home/Documents/aws/credentials.md",
        "home/Documents/dotfiles/.bashrc",
        "home/Documents/project/.docker/Dockerfile",
        "home/Documents/project/.config/app.yaml",
        "atlas-home/documents/project/.atlas/notes.md",
    ],
)
def test_names_like_a_secret_place_below_an_open_folder_are_not_off_limits(
    off_limits: local_folders.OffLimits, tmp_path: Path, where: str
) -> None:
    assert not off_limits(str(tmp_path / where))


def test_atlas_own_folder_is_off_limits_but_the_documents_mounted_in_it(
    off_limits: local_folders.OffLimits,
) -> None:
    home = paths.atlas_home()

    assert off_limits(str(home / "keys.env"))
    assert off_limits(str(home / "config.yaml"))
    assert not off_limits(str(home / "documents" / "Acme notes.md"))


@pytest.mark.parametrize(
    "where",
    ["home/Documents/Acme notes.md", "home/Desktop/keynote.key", "home/Downloads/MSA.pdf"],
)
def test_the_users_documents_are_not_off_limits(
    off_limits: local_folders.OffLimits, tmp_path: Path, where: str
) -> None:
    assert not off_limits(str(tmp_path / where))


def test_a_mounted_documents_folder_that_is_a_link_into_atlas_own_opens_nothing_there(
    tmp_path: Path,
) -> None:
    home = paths.atlas_home()
    home.mkdir(parents=True, exist_ok=True)
    (home / "documents").symlink_to(home)

    off_limits = local_folders.OffLimits.of("linux", tmp_path / "home", account_home=tmp_path)

    assert off_limits(str(home / "keys.env"))


def test_documents_mounted_in_atlas_own_folder_under_the_home_folder_are_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    monkeypatch.setenv("ATLAS_HOME", str(home / ".atlas"))
    (home / ".atlas" / "documents").mkdir(parents=True)

    off_limits = local_folders.OffLimits.of("linux", home, account_home=home)

    assert not off_limits(str(home / ".atlas" / "documents" / "Acme notes.md"))
    assert off_limits(str(home / ".atlas" / "keys.env"))
    assert off_limits(str(home / ".atlas" / "documents" / ".env"))


def test_the_mounted_documents_are_named_from_the_home_folder_where_they_are_under_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("ATLAS_HOME", str(home / ".atlas"))
    assert local_folders.shown("mounted") == "~/.atlas/documents"

    monkeypatch.setenv("ATLAS_HOME", "/data/atlas")
    assert local_folders.shown("mounted") == "/data/atlas/documents"
    assert local_folders.shown("documents") == "~/Documents"


def test_the_mounted_documents_are_where_atlas_documents_names_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", "/data")
    monkeypatch.setenv("ATLAS_HOME", "/data/atlas")
    monkeypatch.setenv("ATLAS_DOCUMENTS", "/documents")

    folders = local_folders.of("linux", tmp_path)

    assert folders is not None and folders[-1].path == Path("/documents")
    assert local_folders.shown("mounted") == "/documents"
    off_limits = local_folders.OffLimits.of("linux", Path("/data"), account_home=Path("/data"))
    assert not off_limits("/documents/Acme notes.md")
    assert off_limits("/data/atlas/keys.env")


def test_files_home_in_config_yaml_names_the_home_folder_files_reads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "service"))
    assert local_folders.home() == tmp_path / "service"

    _config(f"files:\n  home: {tmp_path / 'dana'}\n  downloads: off\n")

    assert local_folders.home() == tmp_path / "dana"
    folders = local_folders.of("linux", local_folders.home())
    assert folders is not None
    on = [f.key for f in local_folders.switched_on(folders)]
    assert on == ["desktop", "documents", "mounted"]


@pytest.mark.parametrize(
    "listed", [".ssh", [".ssh", 1], None], ids=["a string", "a number", "none"]
)
def test_a_shared_list_of_any_other_shape_is_refused_as_it_loads(listed: object) -> None:
    with pytest.raises(ValueError, match="off_limits.json"):
        local_folders.names_listed(listed)
