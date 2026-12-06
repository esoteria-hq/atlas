"""On Linux the installer gets the Atlas app as it does on a Mac: the AppImage the Linux feed names
for this computer's chip (the one the app updates itself from), taken only when Esoteria's release
key signed the feed and the AppImage has the feed's SHA-512, put in ~/Applications with an entry in
the apps menu, which uninstall takes out again while the AppImage stays
(docs/adr/2026-12-03-atlas-ships-a-linux-appimage.md,
docs/adr/2026-12-04-linux-updates-are-signed-by-esoterias-release-key.md). The test computer is
install_harness.py's, carrying a throwaway release key."""

import base64
import hashlib
import subprocess
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from tests.scripts.install_harness import EMBEDDED_KEYS, KEYS_PART, Computer, computer

ROOT = Path(__file__).resolve().parents[2]
RELEASE_KEY = Ed25519PrivateKey.generate()

FEEDS = "https://downloads.esoteria.ai/atlas/stable/linux"
NAME = "Atlas-0.5.0-0123456789ab-linux-x64.AppImage"

# A stand-in AppImage: --appimage-extract of its icons writes the 1024px icon where the real one is.
APPIMAGE = """#!/bin/sh
if [ "$1" = --appimage-extract ]; then
  mkdir -p squashfs-root/usr/share/icons/hicolor/1024x1024/apps
  echo icon > squashfs-root/usr/share/icons/hicolor/1024x1024/apps/Atlas.png
fi
"""


def public_pem(key: Ed25519PrivateKey) -> str:
    return (
        key.public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode()
    )


def published(
    linux: Computer,
    tmp_path: Path,
    *,
    name: str = NAME,
    sha512: str = "",
    signed_by: Ed25519PrivateKey | None = RELEASE_KEY,
) -> Path:
    """The feed names `name` with the stand-in AppImage's SHA-512 (or `sha512`), quoted as
    electron-builder's YAML may quote it, and `signed_by` signs it (None: no signature). The
    computer's installer carries the release key's public half; the feed's path comes back."""
    image = tmp_path / "published.AppImage"
    image.write_text(APPIMAGE)
    digest = sha512 or base64.b64encode(hashlib.sha512(image.read_bytes()).digest()).decode()
    feed = tmp_path / "latest-linux.yml"
    feed.write_text(
        f"version: 0.5.0\nfiles:\n  - url: {name}\n    sha512: {digest}\n"
        f"path: {name}\nsha512: '{digest}'\nreleaseDate: '2026-12-03T00:00:00.000Z'\n"
    )
    linux.update_keys = "# The release key.\n" + public_pem(RELEASE_KEY)
    linux.env["LINUX_FEED"] = str(feed)
    linux.env["LINUX_APP"] = str(image)
    if signed_by is not None:
        signature = tmp_path / "latest-linux.yml.sig"
        signature.write_text(base64.b64encode(signed_by.sign(feed.read_bytes())).decode() + "\n")
        linux.env["LINUX_FEED_SIG"] = str(signature)
    return feed


def menu_entry(linux: Computer) -> dict[str, str]:
    entry = linux.home / ".local" / "share" / "applications" / "ai.esoteria.atlas.desktop"
    pairs = (line.split("=", 1) for line in entry.read_text().splitlines() if "=" in line)
    return dict(pairs)


def test_a_linux_install_gets_the_app_its_chip_runs_and_puts_it_in_the_apps_menu(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    published(linux, tmp_path)

    installed = linux.install("--from", str(linux.source))

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert f"download {FEEDS}/x64/latest-linux.yml" in linux.log()
    assert f"download {FEEDS}/x64/{NAME}" in linux.log()
    app = linux.home / "Applications" / "Atlas.AppImage"
    assert app.read_text() == APPIMAGE
    assert app.stat().st_mode & 0o111
    entry = menu_entry(linux)
    assert entry["Name"] == "Atlas"
    assert entry["Exec"] == f'"{app}" %U'
    assert entry["Icon"] == "ai.esoteria.atlas"
    assert entry["StartupWMClass"] == "ai.esoteria.atlas"
    icon = linux.home / ".local/share/icons/hicolor/1024x1024/apps/ai.esoteria.atlas.png"
    assert icon.read_text() == "icon\n"
    assert any(
        "Open Atlas from your apps menu" in line and str(app) in line
        for line in installed.stdout.splitlines()
    ), installed.stdout
    assert "runs on a Mac or Windows" not in installed.stdout


def test_an_arm_computer_gets_the_arm_apps_feed(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    linux.env["FAKE_ARCH"] = "aarch64"
    published(linux, tmp_path, name="Atlas-0.5.0-0123456789ab-linux-arm64.AppImage")

    assert linux.install("--from", str(linux.source)).returncode == 0

    assert f"download {FEEDS}/arm64/latest-linux-arm64.yml" in linux.log()
    assert (linux.home / "Applications" / "Atlas.AppImage").exists()


def not_published_by_esoteria(linux: Computer, installed: subprocess.CompletedProcess[str]) -> None:
    """The installer stopped, saying so plainly, and put no app anywhere."""
    assert installed.returncode == 1, installed.stdout + installed.stderr
    assert "isn't one Esoteria published" in installed.stderr
    assert not (linux.home / "Applications" / "Atlas.AppImage").exists()
    assert not (linux.home / ".local" / "share" / "applications").exists()


def test_an_app_that_isnt_what_the_signed_feed_names_stops_the_install(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    published(linux, tmp_path, sha512=base64.b64encode(b"x" * 64).decode())

    not_published_by_esoteria(linux, linux.install("--from", str(linux.source)))


def test_a_feed_changed_after_it_was_signed_stops_the_install_before_any_app_downloads(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    feed = published(linux, tmp_path)
    other = "#!/bin/sh\necho someone else\n"
    (tmp_path / "published.AppImage").write_text(other)
    digest = base64.b64encode(hashlib.sha512(other.encode()).digest()).decode()
    good = base64.b64encode(hashlib.sha512(APPIMAGE.encode()).digest()).decode()
    feed.write_text(feed.read_text().replace(good, digest))

    not_published_by_esoteria(linux, linux.install("--from", str(linux.source)))
    assert not any(line.endswith(".AppImage") for line in linux.log())


def test_a_feed_another_key_signed_stops_the_install(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    published(linux, tmp_path, signed_by=Ed25519PrivateKey.generate())

    not_published_by_esoteria(linux, linux.install("--from", str(linux.source)))
    assert f"download {FEEDS}/x64/latest-linux.yml.sig" in linux.log()


def test_a_release_from_before_signing_installs_atlas_and_leaves_the_app_for_later(
    tmp_path: Path,
) -> None:
    # The releases before 2026-12-05 published no signature beside their feed.
    linux = computer(tmp_path)
    published(linux, tmp_path, signed_by=None)

    installed = linux.install("--from", str(linux.source))

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert f"download {FEEDS}/x64/latest-linux.yml.sig" in linux.log()
    assert f"download {FEEDS}/x64/{NAME}" not in linux.log()
    assert not (linux.home / "Applications" / "Atlas.AppImage").exists()
    assert "isn't signed yet" in installed.stdout, installed.stdout


def test_an_installer_with_no_key_yet_takes_no_app(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    published(linux, tmp_path)
    linux.update_keys = "# PLACEHOLDER: no key yet.\n"

    not_published_by_esoteria(linux, linux.install("--from", str(linux.source)))


def test_any_key_the_installer_carries_verifies_a_feed(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    new_key = Ed25519PrivateKey.generate()
    published(linux, tmp_path, signed_by=new_key)
    linux.update_keys = f"{linux.update_keys}# The next key.\n{public_pem(new_key)}"

    assert linux.install("--from", str(linux.source)).returncode == 0
    assert (linux.home / "Applications" / "Atlas.AppImage").exists()


def test_a_feed_that_doesnt_download_is_only_a_note(tmp_path: Path) -> None:
    linux = computer(tmp_path)

    installed = linux.install("--from", str(linux.source))

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert not (linux.home / "Applications" / "Atlas.AppImage").exists()
    assert f"{FEEDS}/x64/Atlas-latest.AppImage" in installed.stdout


def test_a_computer_without_openssl_is_told_to_install_it_before_anything_is_set_up(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    published(linux, tmp_path)
    tools = Path(linux.env["PATH"].split(":")[1])
    (tools / "openssl").unlink()

    installed = linux.install("--from", str(linux.source))

    assert installed.returncode == 3, installed.stdout + installed.stderr
    assert "openssl" in installed.stderr
    assert not (linux.home / ".atlas").exists()

    assert linux.install("--from", str(linux.source), "--no-app").returncode == 0


def test_the_installer_carries_the_release_keys_file_as_it_is() -> None:
    [embedded] = EMBEDDED_KEYS.findall(KEYS_PART.read_text())
    assert embedded == (ROOT / "desktop/build/linux-update-keys.pem").read_text(), (
        "Copy desktop/build/linux-update-keys.pem into LINUX_UPDATE_KEYS in"
        " scripts/install-unix/app.sh."
    )


def test_a_feed_naming_a_path_elsewhere_is_not_followed(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    published(linux, tmp_path, name="../../elsewhere/Atlas.AppImage")

    assert linux.install("--from", str(linux.source)).returncode == 0

    assert not any("elsewhere" in line for line in linux.log())
    assert not (linux.home / "Applications" / "Atlas.AppImage").exists()


def test_no_app_or_one_already_there_downloads_nothing(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    published(linux, tmp_path)

    assert linux.install("--from", str(linux.source), "--no-app").returncode == 0
    assert not any(line.startswith(f"download {FEEDS}") for line in linux.log())

    app = linux.home / "Applications" / "Atlas.AppImage"
    app.parent.mkdir()
    app.write_text("the user's own copy")
    app.chmod(0o755)
    installed = linux.install()

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert not any(line.startswith(f"download {FEEDS}") for line in linux.log())
    assert app.read_text() == "the user's own copy"
    assert any("Open Atlas from your apps menu" in line for line in installed.stdout.splitlines())


@pytest.mark.parametrize("data_home", [None, "data"])
def test_uninstall_takes_atlas_out_of_the_apps_menu_and_keeps_the_app(
    tmp_path: Path, data_home: str | None
) -> None:
    linux = computer(tmp_path)
    published(linux, tmp_path)
    shared = linux.home / ".local" / "share"
    if data_home is not None:
        shared = tmp_path / data_home
        linux.env["XDG_DATA_HOME"] = str(shared)
    assert linux.install("--from", str(linux.source)).returncode == 0
    entry = shared / "applications" / "ai.esoteria.atlas.desktop"
    icon = shared / "icons/hicolor/1024x1024/apps/ai.esoteria.atlas.png"
    assert entry.exists() and icon.exists()

    removed = linux.install("--uninstall")

    assert removed.returncode == 0, removed.stdout + removed.stderr
    assert not entry.exists()
    assert not icon.exists()
    assert (linux.home / "Applications" / "Atlas.AppImage").exists()
    assert "delete Atlas.AppImage to remove it" in removed.stdout
