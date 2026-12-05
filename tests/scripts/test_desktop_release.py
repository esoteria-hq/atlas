"""A desktop promotion rejects partial builds, corrupt payloads and Linux feeds Esoteria's release
key didn't sign before publishing anything, and writes each always-newest download (the Mac's DMG,
each Linux AppImage, Windows's installer) last, to the release bucket or to a folder laid out as
the bucket is."""

import base64
import hashlib
import json
from pathlib import Path

import pytest
import yaml
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts import publish_desktop
from scripts.publish_desktop import TARGETS, plan_release, sign_feeds

COMMIT = "a" * 40
# A throwaway release key, which the release's key file names in every test here.
RELEASE_KEY = Ed25519PrivateKey.generate()


def public_pem(key: Ed25519PrivateKey) -> str:
    return (
        key.public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode()
    )


@pytest.fixture(autouse=True)
def release_keys(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    keys = tmp_path / "linux-update-keys.pem"
    keys.write_text("# The release's keys.\n" + public_pem(RELEASE_KEY))
    monkeypatch.setattr(publish_desktop, "KEYS_FILE", keys)
    return keys


# A notarized DMG's bytes: Apple's ticket is stapled into it after the build.
STAPLED = b"notarized-and-stapled-dmg"


def sha512(content: bytes) -> str:
    return base64.b64encode(hashlib.sha512(content).digest()).decode()


def staged(root: Path) -> None:
    """A release as the build leaves it: each update payload in its channel manifest with its
    blockmap, and the Mac's DMG, stapled after the build, named with its digest in release.json.
    The Linux AppImages are release builds with no code signature, as Linux has none; the Windows
    installer is signed."""
    for target in TARGETS.values():
        platform, arch = target.platform, target.arch
        directory = root / f"{platform}-{arch}"
        directory.mkdir()
        name = f"Atlas-0.5.0-{COMMIT[:12]}-{platform}-{arch}{target.payload}"
        (directory / name).write_bytes(b"signed-package-fixture")
        (directory / f"{name}.blockmap").write_bytes(b"blockmap")
        files = [{"url": name, "sha512": sha512(b"signed-package-fixture"), "size": 22}]
        (directory / target.manifest).write_text(
            yaml.safe_dump({"version": "0.5.0", "releaseName": COMMIT, "files": files})
        )
        stamp: dict[str, object] = {
            "version": "0.5.0",
            "commit": COMMIT,
            "platform": platform,
            "arch": arch,
            "release": True,
            "signed": platform != "linux",
        }
        if platform == "darwin":
            dmg = f"Atlas-0.5.0-{COMMIT[:12]}-{platform}-{arch}.dmg"
            (directory / dmg).write_bytes(STAPLED)
            stamp["installer"] = {"name": dmg, "sha512": sha512(STAPLED), "size": len(STAPLED)}
        (directory / "release.json").write_text(json.dumps(stamp))
    sign_feeds(root, tuple(TARGETS.values()), RELEASE_KEY)


def test_complete_release_orders_all_payloads_before_channel_manifests(tmp_path: Path) -> None:
    staged(tmp_path)
    plan = plan_release(tmp_path, COMMIT, tuple(TARGETS.values()))
    assert len(plan.payloads) == 11  # each update or installer with its blockmap, and the DMG
    assert len(plan.manifests) == 5


def test_a_release_is_the_one_mac_app_and_its_newest_installer_is_named_for_good(
    tmp_path: Path,
) -> None:
    staged(tmp_path)

    plan = plan_release(tmp_path, COMMIT)

    assert {upload.key.split("/")[1] for upload in plan.payloads + plan.manifests} == {"darwin"}
    assert [upload.key for upload in plan.latest] == ["stable/darwin/universal/Atlas-latest.dmg"]
    assert all(upload.path.suffix == ".dmg" for upload in plan.latest)
    endings = {
        Path(upload.key).name.partition("darwin-")[2].split(".", 1)[1] for upload in plan.payloads
    }
    assert endings == {"dmg", "zip", "zip.blockmap"}


def test_the_mac_dmg_is_published_as_notarized_not_as_the_build_made_it(tmp_path: Path) -> None:
    staged(tmp_path)

    plan = plan_release(tmp_path, COMMIT)

    [newest] = plan.latest
    assert newest.path.read_bytes() == STAPLED
    assert newest.digest == sha512(STAPLED)
    assert newest.key == "stable/darwin/universal/Atlas-latest.dmg"


def test_a_dmg_changed_after_it_was_notarized_is_not_promotable(tmp_path: Path) -> None:
    staged(tmp_path)
    next((tmp_path / "darwin-universal").glob("*.dmg")).write_bytes(b"not what was stapled")

    with pytest.raises(ValueError, match="checksum"):
        plan_release(tmp_path, COMMIT)


def test_a_mac_release_without_its_notarized_dmg_is_not_promotable(tmp_path: Path) -> None:
    staged(tmp_path)
    stamp = tmp_path / "darwin-universal" / "release.json"
    value = json.loads(stamp.read_text())
    del value["installer"]
    stamp.write_text(json.dumps(value))

    with pytest.raises(ValueError, match="installer"):
        plan_release(tmp_path, COMMIT)


def test_the_newest_installers_are_written_after_the_channel_names_the_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import subprocess

    from scripts.publish_desktop import publish

    staged(tmp_path)
    written: list[str] = []

    def request(command: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        if command[2] in ("get-object", "head-object"):
            return subprocess.CompletedProcess(command, 1, "", "NoSuchKey")
        written.append(command[command.index("--key") + 1])
        return subprocess.CompletedProcess(command, 0, "{}", "")

    monkeypatch.setattr(subprocess, "run", request)
    publish(plan_release(tmp_path, COMMIT), "test-bucket", "atlas")

    last_manifest = max(i for i, key in enumerate(written) if key.endswith(".yml"))
    assert written[last_manifest + 1 :] == ["atlas/stable/darwin/universal/Atlas-latest.dmg"]


def test_partial_release_is_not_promotable(tmp_path: Path) -> None:
    staged(tmp_path)
    (tmp_path / "win32-x64" / "latest.yml").unlink()
    with pytest.raises(ValueError, match="manifest"):
        plan_release(tmp_path, COMMIT, tuple(TARGETS.values()))


def test_wrong_payload_cannot_be_promoted(tmp_path: Path) -> None:
    staged(tmp_path)
    next((tmp_path / "darwin-universal").glob("*.zip")).write_bytes(b"corrupted")
    with pytest.raises(ValueError, match="checksum"):
        plan_release(tmp_path, COMMIT)


def _stamp(root: Path, build: str, **changes: object) -> None:
    stamp = root / build / "release.json"
    stamp.write_text(json.dumps(json.loads(stamp.read_text()) | changes))


def test_an_unsigned_mac_build_is_not_promotable(tmp_path: Path) -> None:
    staged(tmp_path)
    _stamp(tmp_path, "darwin-universal", signed=False)
    with pytest.raises(ValueError, match="signed"):
        plan_release(tmp_path, COMMIT, tuple(TARGETS.values()))


def test_an_unsigned_windows_release_is_promotable_as_its_stamp_says(tmp_path: Path) -> None:
    # Windows ships unsigned until there is a certificate (scripts/windows-release.mjs).
    staged(tmp_path)
    _stamp(tmp_path, "win32-x64", signed=False)

    plan = plan_release(tmp_path, COMMIT, (TARGETS["win32-x64"],))

    assert [upload.key for upload in plan.manifests] == ["stable/win32/x64/latest.yml"]


def test_a_windows_smoke_build_is_not_promotable(tmp_path: Path) -> None:
    staged(tmp_path)
    _stamp(tmp_path, "win32-x64", release=False, signed=False)
    with pytest.raises(ValueError, match="release build"):
        plan_release(tmp_path, COMMIT, (TARGETS["win32-x64"],))


def test_a_windows_release_is_its_installer_with_its_feed_and_newest_download(
    tmp_path: Path,
) -> None:
    staged(tmp_path)

    plan = plan_release(tmp_path, COMMIT, (TARGETS["win32-x64"],))

    name = f"Atlas-0.5.0-{COMMIT[:12]}-win32-x64.exe"
    assert [upload.key for upload in plan.payloads] == [
        f"stable/win32/x64/{name}",
        f"stable/win32/x64/{name}.blockmap",
    ]
    assert [upload.key for upload in plan.manifests] == ["stable/win32/x64/latest.yml"]
    [newest] = plan.latest
    assert (newest.key, newest.path.name) == ("stable/win32/x64/Atlas-latest.exe", name)


def test_each_windows_chip_is_its_own_installer_with_its_own_feed_and_newest_download(
    tmp_path: Path,
) -> None:
    staged(tmp_path)

    plan = plan_release(tmp_path, COMMIT, (TARGETS["win32-x64"], TARGETS["win32-arm64"]))

    assert [upload.key for upload in plan.manifests] == [
        "stable/win32/x64/latest.yml",
        "stable/win32/arm64/latest.yml",
    ]
    assert [(upload.key, upload.path.name) for upload in plan.latest] == [
        ("stable/win32/x64/Atlas-latest.exe", f"Atlas-0.5.0-{COMMIT[:12]}-win32-x64.exe"),
        ("stable/win32/arm64/Atlas-latest.exe", f"Atlas-0.5.0-{COMMIT[:12]}-win32-arm64.exe"),
    ]


def test_a_linux_smoke_build_is_not_promotable(tmp_path: Path) -> None:
    staged(tmp_path)
    stamp = tmp_path / "linux-x64" / "release.json"
    value = json.loads(stamp.read_text())
    value["release"] = False
    stamp.write_text(json.dumps(value))
    with pytest.raises(ValueError, match="release build"):
        plan_release(tmp_path, COMMIT, (TARGETS["linux-x64"],))


def test_linux_releases_are_each_chips_appimage_with_its_own_feed_and_newest_download(
    tmp_path: Path,
) -> None:
    staged(tmp_path)

    plan = plan_release(tmp_path, COMMIT, (TARGETS["linux-x64"], TARGETS["linux-arm64"]))

    assert [upload.key for upload in plan.manifests] == [
        "stable/linux/x64/latest-linux.yml",
        "stable/linux/arm64/latest-linux-arm64.yml",
    ]
    assert [upload.key for upload in plan.latest] == [
        "stable/linux/x64/Atlas-latest.AppImage",
        "stable/linux/arm64/Atlas-latest.AppImage",
    ]
    assert all(upload.path.suffix == ".AppImage" for upload in plan.latest)


def test_each_newest_download_is_sent_with_its_own_type_and_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import subprocess

    from scripts.publish_desktop import publish

    staged(tmp_path)
    sent: dict[str, list[str]] = {}

    def request(command: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        if command[2] in ("get-object", "head-object"):
            return subprocess.CompletedProcess(command, 1, "", "NoSuchKey")
        sent[command[command.index("--key") + 1]] = command
        return subprocess.CompletedProcess(command, 0, "{}", "")

    monkeypatch.setattr(subprocess, "run", request)
    targets = (TARGETS["darwin-universal"], TARGETS["linux-x64"], TARGETS["win32-x64"])
    publish(plan_release(tmp_path, COMMIT, targets), "test-bucket", "")

    def header(key: str, flag: str) -> str:
        command = sent[key]
        return command[command.index(flag) + 1]

    dmg = "stable/darwin/universal/Atlas-latest.dmg"
    appimage = "stable/linux/x64/Atlas-latest.AppImage"
    exe = "stable/win32/x64/Atlas-latest.exe"
    assert header(dmg, "--content-type") == "application/x-apple-diskimage"
    assert header(dmg, "--content-disposition") == 'attachment; filename="Atlas.dmg"'
    assert header(appimage, "--content-type") == "application/vnd.appimage"
    assert header(appimage, "--content-disposition") == 'attachment; filename="Atlas.AppImage"'
    assert header(exe, "--content-type") == "application/vnd.microsoft.portable-executable"
    assert header(exe, "--content-disposition") == 'attachment; filename="Atlas.exe"'


def test_failed_upload_never_promotes_a_channel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import subprocess

    from scripts.publish_desktop import publish

    staged(tmp_path)
    promoted: list[str] = []

    def request(command: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        operation = command[2]
        key = command[command.index("--key") + 1]
        if operation in ("get-object", "head-object"):
            return subprocess.CompletedProcess(command, 1, "", "NoSuchKey")
        if key.endswith(".yml"):
            promoted.append(key)
        return subprocess.CompletedProcess(command, 1, "", "upload failed")

    monkeypatch.setattr(subprocess, "run", request)
    with pytest.raises(RuntimeError, match="upload failed"):
        publish(plan_release(tmp_path, COMMIT), "test-bucket", "atlas")
    assert promoted == []


def test_stable_promotion_refuses_a_downgrade_before_upload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import subprocess

    from scripts.publish_desktop import publish

    staged(tmp_path)
    uploads: list[str] = []

    def request(command: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        if command[2] == "get-object":
            Path(command[-1]).write_text(
                yaml.safe_dump({"version": "0.6.0", "releaseName": "b" * 40})
            )
            return subprocess.CompletedProcess(command, 0, '{"ETag":"old"}', "")
        uploads.append(command[2])
        return subprocess.CompletedProcess(command, 0, "{}", "")

    monkeypatch.setattr(subprocess, "run", request)
    with pytest.raises(ValueError, match="downgrade"):
        publish(plan_release(tmp_path, COMMIT), "test-bucket", "atlas")
    assert uploads == []


def test_each_linux_feed_is_signed_beside_it_and_the_mac_and_windows_feeds_are_not(
    tmp_path: Path,
) -> None:
    staged(tmp_path)

    for target in TARGETS.values():
        feed = tmp_path / f"{target.platform}-{target.arch}" / target.manifest
        signature = feed.with_name(feed.name + ".sig")
        if target.platform != "linux":
            assert not signature.exists()
            continue
        RELEASE_KEY.public_key().verify(base64.b64decode(signature.read_text()), feed.read_bytes())


def test_a_linux_feeds_signature_is_published_right_after_its_feed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import subprocess

    from scripts.publish_desktop import publish

    staged(tmp_path)
    written: list[tuple[str, str]] = []

    def request(command: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        if command[2] in ("get-object", "head-object"):
            return subprocess.CompletedProcess(command, 1, "", "NoSuchKey")
        written.append(
            (command[command.index("--key") + 1], command[command.index("--cache-control") + 1])
        )
        return subprocess.CompletedProcess(command, 0, "{}", "")

    monkeypatch.setattr(subprocess, "run", request)
    publish(plan_release(tmp_path, COMMIT, (TARGETS["linux-x64"],)), "test-bucket", "atlas")

    keys = [key for key, _ in written]
    feed = keys.index("atlas/stable/linux/x64/latest-linux.yml")
    assert keys[feed + 1] == "atlas/stable/linux/x64/latest-linux.yml.sig"
    assert dict(written)["atlas/stable/linux/x64/latest-linux.yml.sig"] == "no-cache,max-age=0"


def test_another_appimage_with_a_feed_rewritten_for_it_is_not_promotable(tmp_path: Path) -> None:
    staged(tmp_path)
    feed = tmp_path / "linux-x64" / "latest-linux.yml"
    other = b"another-appimage-entirely"
    next((tmp_path / "linux-x64").glob("*.AppImage")).write_bytes(other)
    metadata = yaml.safe_load(feed.read_text())
    metadata["files"][0].update(sha512=sha512(other), size=len(other))
    feed.write_text(yaml.safe_dump(metadata))

    with pytest.raises(ValueError, match="signature"):
        plan_release(tmp_path, COMMIT, (TARGETS["linux-x64"],))


def test_a_linux_feed_without_its_signature_is_not_promotable(tmp_path: Path) -> None:
    staged(tmp_path)
    (tmp_path / "linux-arm64" / "latest-linux-arm64.yml.sig").unlink()

    with pytest.raises(ValueError, match="signature"):
        plan_release(tmp_path, COMMIT, (TARGETS["linux-arm64"],))


def test_a_linux_feed_signed_by_a_key_the_apps_dont_know_is_not_promotable(
    tmp_path: Path,
) -> None:
    staged(tmp_path)
    sign_feeds(tmp_path, (TARGETS["linux-x64"],), Ed25519PrivateKey.generate())

    with pytest.raises(ValueError, match="signature"):
        plan_release(tmp_path, COMMIT, (TARGETS["linux-x64"],))


def test_any_key_in_the_file_verifies_a_feed_so_a_new_key_can_join_before_it_signs(
    tmp_path: Path, release_keys: Path
) -> None:
    staged(tmp_path)
    new_key = Ed25519PrivateKey.generate()
    release_keys.write_text(release_keys.read_text() + public_pem(new_key))
    sign_feeds(tmp_path, (TARGETS["linux-x64"],), new_key)

    plan_release(tmp_path, COMMIT, (TARGETS["linux-x64"],))
    plan_release(tmp_path, COMMIT, (TARGETS["linux-arm64"],))


def test_with_no_key_in_the_file_a_linux_release_is_not_promotable_and_a_mac_one_is(
    tmp_path: Path, release_keys: Path
) -> None:
    staged(tmp_path)
    release_keys.write_text("# PLACEHOLDER: no key yet.\n")

    with pytest.raises(ValueError, match="no key"):
        plan_release(tmp_path, COMMIT, (TARGETS["linux-x64"],))
    plan_release(tmp_path, COMMIT)


def test_the_committed_key_file_holds_only_ed25519_public_keys() -> None:
    from scripts.publish_desktop import release_keys

    release_keys((Path(__file__).parents[2] / "desktop/build/linux-update-keys.pem").read_text())


def test_a_release_published_to_a_folder_is_laid_out_as_the_bucket_is(tmp_path: Path) -> None:
    from scripts.publish_desktop import publish_to_folder

    (tmp_path / "staged").mkdir()
    staged(tmp_path / "staged")
    plan = plan_release(tmp_path / "staged", COMMIT, (TARGETS["win32-x64"],))

    publish_to_folder(plan, tmp_path / "feed", "atlas")

    feed = tmp_path / "feed" / "atlas"
    published = sorted(str(path.relative_to(feed)) for path in feed.rglob("*") if path.is_file())
    name = f"Atlas-0.5.0-{COMMIT[:12]}-win32-x64.exe"
    assert published == [
        f"stable/win32/x64/{name}",
        f"stable/win32/x64/{name}.blockmap",
        "stable/win32/x64/Atlas-latest.exe",
        "stable/win32/x64/latest.yml",
    ]
    manifest = tmp_path / "staged" / "win32-x64" / "latest.yml"
    assert (feed / "stable/win32/x64/latest.yml").read_bytes() == manifest.read_bytes()


def test_a_folder_keeps_the_rules_of_the_bucket(tmp_path: Path) -> None:
    from scripts.publish_desktop import publish_to_folder

    (tmp_path / "staged").mkdir()
    staged(tmp_path / "staged")
    targets = (TARGETS["win32-x64"],)
    publish_to_folder(plan_release(tmp_path / "staged", COMMIT, targets), tmp_path / "feed", "")
    feed = tmp_path / "feed" / "stable" / "win32" / "x64"
    payload = feed / f"Atlas-0.5.0-{COMMIT[:12]}-win32-x64.exe"

    payload.write_bytes(b"other bytes")
    with pytest.raises(ValueError, match="different bytes"):
        publish_to_folder(plan_release(tmp_path / "staged", COMMIT, targets), tmp_path / "feed", "")

    payload.unlink()
    (feed / "latest.yml").write_text(yaml.safe_dump({"version": "0.6.0", "releaseName": "b" * 40}))
    with pytest.raises(ValueError, match="downgrade"):
        publish_to_folder(plan_release(tmp_path / "staged", COMMIT, targets), tmp_path / "feed", "")
    assert not payload.exists()


def test_a_linux_feed_published_to_a_folder_carries_its_signature_beside_it(
    tmp_path: Path,
) -> None:
    from scripts.publish_desktop import publish_to_folder

    (tmp_path / "staged").mkdir()
    staged(tmp_path / "staged")
    plan = plan_release(tmp_path / "staged", COMMIT, (TARGETS["linux-x64"],))

    publish_to_folder(plan, tmp_path / "feed", "")

    published = tmp_path / "feed" / "stable" / "linux" / "x64"
    feed = (published / "latest-linux.yml").read_bytes()
    signature = base64.b64decode((published / "latest-linux.yml.sig").read_text())
    RELEASE_KEY.public_key().verify(signature, feed)
    assert sorted(path.name for path in published.iterdir()) == sorted(
        [
            f"Atlas-0.5.0-{COMMIT[:12]}-linux-x64.AppImage",
            f"Atlas-0.5.0-{COMMIT[:12]}-linux-x64.AppImage.blockmap",
            "Atlas-latest.AppImage",
            "latest-linux.yml",
            "latest-linux.yml.sig",
        ]
    )
