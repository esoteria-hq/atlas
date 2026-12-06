"""The folders the engine reads itself where no Mac app answers for files, and the places it never
opens there, as data per platform."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from atlas import config, config_profile, paths
from atlas.devices import local_folders

OFF_A_MAC = ["linux", "win32"]


@pytest.mark.parametrize("platform", OFF_A_MAC)
def test_off_a_mac_the_engine_reads_the_home_folders_and_the_mounted_documents(
    tmp_path: Path, platform: str
) -> None:
    folders = local_folders.of(platform, tmp_path)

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
    assert local_folders.owns_files_here("win32")
    assert not local_folders.owns_files_here("darwin")

    config.serve_as("dana")

    assert not local_folders.owns_files_here("linux")
    assert not local_folders.owns_files_here("win32")


def _config(text: str) -> None:
    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    paths.config_file().write_text(text)


@pytest.mark.parametrize("platform", OFF_A_MAC)
def test_each_folder_is_on_until_config_yaml_switches_it_off(tmp_path: Path, platform: str) -> None:
    folders = local_folders.of(platform, tmp_path)
    assert folders is not None
    assert [f.key for f in local_folders.switched_on(folders)] == [
        "desktop",
        "documents",
        "downloads",
        "mounted",
    ]

    _config("files:\n  downloads: off\n  mounted: false\n")

    assert [f.key for f in local_folders.switched_on(folders)] == ["desktop", "documents"]


@pytest.mark.parametrize("platform", OFF_A_MAC)
def test_files_false_switches_every_folder_off(tmp_path: Path, platform: str) -> None:
    folders = local_folders.of(platform, tmp_path)
    assert folders is not None
    _config("files: false\n")

    assert local_folders.switched_on(folders) == ()


@pytest.fixture(params=OFF_A_MAC)
def off_limits(tmp_path: Path, request: pytest.FixtureRequest) -> local_folders.OffLimits:
    home = tmp_path / "home"
    (paths.atlas_home() / "documents").mkdir(parents=True)
    return local_folders.OffLimits.of(request.param, home, account_home=tmp_path / "account")


@pytest.mark.parametrize(
    "where",
    [
        "home/.ssh/config",
        "home/.gnupg/pubring.kbx",
        "home/.aws/credentials",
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
        "home/snap/chromium/common/Downloads/report.pdf",
        "home/snap/project/common/chromium/notes.md",
        "atlas-home/documents/project/.atlas/notes.md",
    ],
)
def test_names_like_a_secret_place_below_an_open_folder_are_not_off_limits(
    off_limits: local_folders.OffLimits, tmp_path: Path, where: str
) -> None:
    assert not off_limits(str(tmp_path / where))


@pytest.mark.parametrize(
    "where",
    [
        "home/.mozilla/firefox/profile/logins.json",
        "home/.config/google-chrome/Default/Login Data",
        "home/.local/share/keyrings/login.keyring",
        "home/Documents/copy/.mozilla/firefox/profile/logins.json",
        "home/Documents/copy/.config/BraveSoftware/Default/Login Data",
        "home/Documents/copy/.config/Bitwarden/data.json",
        "home/Documents/copy/.local/share/keyrings/login.keyring",
        "home/.local/share/kwalletd/kdewallet.kwl",
        "home/.thunderbird/profile/logins.json",
        "home/Documents/copy/.pki/nssdb/key4.db",
        "home/.local/share/pki/nssdb/key4.db",
        "home/.config/mozilla/firefox/profile/logins.json",
        "home/Documents/old-laptop/.local/share/pki/nssdb/key4.db",
        "home/Desktop/.config/autostart/notes.desktop",
        "home/snap/chromium/common/chromium/Default/Cookies",
        "home/snap/firefox/common/.mozilla/firefox/profile/logins.json",
        "home/.var/app/com.google.Chrome/config/google-chrome/Default/Login Data",
        "home/.var/app/org.chromium.Chromium/config/chromium/Default/Cookies",
        "home/.var/app/com.brave.Browser/config/BraveSoftware/Brave-Browser/Default/Login Data",
        "home/.var/app/com.microsoft.Edge/config/microsoft-edge/Default/Login Data",
        "home/.var/app/com.vivaldi.Vivaldi/config/vivaldi/Default/Login Data",
        "home/.var/app/com.opera.Opera/config/opera/Login Data",
        "home/.var/app/com.github.Eloston.UngoogledChromium/config/chromium/Default/Cookies",
        "home/.var/app/io.github.ungoogled_software.ungoogled_chromium/config/chromium/Local State",
        "home/.var/app/com.bitwarden.desktop/config/Bitwarden/data.json",
        "home/.var/app/org.keepassxc.KeePassXC/config/keepassxc/keepassxc.ini",
        "home/.var/app/org.mozilla.firefox/.mozilla/firefox/profile/logins.json",
        "home/Documents/old-laptop/.var/app/com.google.Chrome/config/google-chrome/Local State",
    ],
)
def test_on_linux_where_its_browsers_and_keyring_keep_sign_ins_is_off_limits(
    tmp_path: Path, where: str
) -> None:
    off_limits = local_folders.OffLimits.of("linux", tmp_path / "home", account_home=tmp_path)

    assert off_limits(str(tmp_path / where))


@pytest.mark.parametrize(
    "where",
    [
        "home/.var/app/org.gnome.TextEditor/config/notes.txt",
        "home/.var/app/org.libreoffice.LibreOffice/config/libreoffice/4/user/registrymodifications.xcu",
        "home/Documents/site/config/chromium/flags.json",
    ],
)
def test_on_linux_other_flatpak_apps_files_are_not_off_limits(tmp_path: Path, where: str) -> None:
    off_limits = local_folders.OffLimits.of("linux", tmp_path / "home", account_home=tmp_path)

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


@pytest.mark.parametrize("platform", OFF_A_MAC)
def test_a_mounted_documents_folder_that_is_a_link_into_atlas_own_opens_nothing_there(
    tmp_path: Path, platform: str
) -> None:
    home = paths.atlas_home()
    home.mkdir(parents=True, exist_ok=True)
    (home / "documents").symlink_to(home)

    off_limits = local_folders.OffLimits.of(platform, tmp_path / "home", account_home=tmp_path)

    assert off_limits(str(home / "keys.env"))


@pytest.mark.parametrize("platform", OFF_A_MAC)
def test_documents_mounted_in_atlas_own_folder_under_the_home_folder_are_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, platform: str
) -> None:
    home = tmp_path / "home"
    monkeypatch.setenv("ATLAS_HOME", str(home / ".atlas"))
    (home / ".atlas" / "documents").mkdir(parents=True)

    off_limits = local_folders.OffLimits.of(platform, home, account_home=home)

    assert not off_limits(str(home / ".atlas" / "documents" / "Acme notes.md"))
    assert off_limits(str(home / ".atlas" / "keys.env"))
    assert off_limits(str(home / ".atlas" / "documents" / ".env"))


def test_the_mounted_documents_are_named_from_the_home_folder_where_they_are_under_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("ATLAS_HOME", str(home / ".atlas"))
    assert local_folders.shown("mounted") == "~/.atlas/documents"

    monkeypatch.setenv("ATLAS_HOME", "/data/atlas")
    assert local_folders.shown("mounted") == str(Path("/data/atlas/documents"))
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
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "service"))
    assert local_folders.home() == tmp_path / "service"

    _config(f"files:\n  home: {tmp_path / 'dana'}\n  downloads: off\n")

    assert local_folders.home() == tmp_path / "dana"
    folders = local_folders.of("linux", local_folders.home())
    assert folders is not None
    on = [f.key for f in local_folders.switched_on(folders)]
    assert on == ["desktop", "documents", "mounted"]


def test_on_windows_the_engine_reads_the_folders_where_windows_keeps_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "dana"
    onedrive = home / "OneDrive" / "Documents"
    windows = {"documents": onedrive}
    monkeypatch.setattr(local_folders, "account_home", lambda: home)
    monkeypatch.setitem(
        local_folders.PLATFORMS,
        "win32",
        replace(local_folders.PLATFORMS["win32"], located=windows.get),
    )

    folders = local_folders.of("win32", home)

    assert folders is not None
    assert [(f.key, f.path) for f in folders][:3] == [
        ("desktop", home / "Desktop"),
        ("documents", onedrive),
        ("downloads", home / "Downloads"),
    ]


def test_a_stand_in_home_on_windows_reads_its_own_folders(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    elsewhere = dict.fromkeys(("desktop", "documents", "downloads"), tmp_path / "elsewhere")
    monkeypatch.setitem(
        local_folders.PLATFORMS,
        "win32",
        replace(local_folders.PLATFORMS["win32"], located=elsewhere.get),
    )

    folders = local_folders.of("win32", tmp_path / "stand-in")

    assert folders is not None
    assert folders[1].path == tmp_path / "stand-in" / "Documents"


@pytest.fixture
def windows_off_limits(tmp_path: Path) -> local_folders.OffLimits:
    (paths.atlas_home() / "documents").mkdir(parents=True)
    return local_folders.OffLimits.of("win32", tmp_path / "home", account_home=tmp_path / "home")


@pytest.mark.parametrize(
    "where",
    [
        "home/AppData/Local/Google/Chrome/User Data/Default/Login Data",
        "home/AppData/Local/Microsoft/Edge/User Data/Default/Cookies",
        "home/AppData/Roaming/Mozilla/Firefox/Profiles/x.default/logins.json",
        "home/AppData/Local/BraveSoftware/Brave-Browser/User Data/Default/Login Data",
        "home/AppData/Roaming/Microsoft/Protect/S-1-5-21-1/1b2c",
        "home/AppData/Roaming/Microsoft/Credentials/DFBE70A7",
        "home/AppData/Local/Microsoft/Credentials/DFBE70A7",
        "home/AppData/Local/1Password/data/1password.sqlite",
        "home/AppData/Roaming/Bitwarden/data.json",
        "home/AppData/Roaming/KeePassXC/keepassxc.ini",
        "home/AppData/Local/atlas/code/atlas/paths.py",
        "home/appdata/roaming/microsoft/PROTECT/S-1-5-21-1/1b2c",
        "home/.SSH/id_ed25519.pub",
        "home/Documents/ID_RSA",
        "home/Documents/old pc/AppData/Local/Google/Chrome/User Data/Default/Login Data",
    ],
)
def test_on_windows_where_keys_and_sign_ins_are_kept_is_off_limits_in_any_case(
    windows_off_limits: local_folders.OffLimits, tmp_path: Path, where: str
) -> None:
    assert windows_off_limits(str(tmp_path / where))


def test_on_windows_atlas_own_folder_is_off_limits_in_any_case(
    windows_off_limits: local_folders.OffLimits,
) -> None:
    assert windows_off_limits(str(paths.atlas_home() / "keys.env").upper())


@pytest.mark.parametrize(
    "where",
    ["home/Documents/Acme notes.md", "home/OneDrive/Documents/MSA.docx", "home/Downloads/x.pdf"],
)
def test_on_windows_the_users_documents_are_not_off_limits(
    windows_off_limits: local_folders.OffLimits, tmp_path: Path, where: str
) -> None:
    assert not windows_off_limits(str(tmp_path / where))


def test_case_counts_in_a_name_on_linux_alone(tmp_path: Path) -> None:
    home = tmp_path / "home"

    on_linux = local_folders.OffLimits.of("linux", home, account_home=home)

    assert not on_linux(str(home / ".SSH" / "config"))


@pytest.mark.parametrize(
    "listed", [".ssh", [".ssh", 1], None], ids=["a string", "a number", "none"]
)
def test_a_shared_list_of_any_other_shape_is_refused_as_it_loads(listed: object) -> None:
    with pytest.raises(ValueError, match="off_limits.json"):
        local_folders.names_listed(listed)
