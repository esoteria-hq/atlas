"""A desktop promotion rejects partial builds, corrupt payloads and unsigned Linux feeds, and
writes each always-newest download last."""

import base64
import functools
import hashlib
import json
import subprocess
from pathlib import Path
from typing import cast
from urllib.parse import unquote, urljoin, urlparse

import pytest
import yaml
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts import publish_desktop
from scripts.publish_desktop import TARGETS, plan_release, publish_to_folder, sign_feeds
from tests.waits import HANG_GUARD

ROOT = Path(__file__).resolve().parents[2]
COMMIT = "a" * 40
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


def _node(script: str) -> object:
    done = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        timeout=HANG_GUARD,
        cwd=ROOT / "desktop",
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@functools.cache
def _names(version: str, commit: str) -> dict[str, dict[str, str]]:
    module = (ROOT / "scripts" / "release-artifacts.mjs").as_uri()
    builds = [
        {"version": version, "commit": commit, "platform": t.platform, "arch": t.arch}
        for t in TARGETS.values()
    ]
    named = _node(
        f"import {{artifactNames}} from {module!r};"
        f"console.log(JSON.stringify({json.dumps(builds)}.map(artifactNames)));"
    )
    return dict(zip(TARGETS, cast(list[dict[str, str]], named), strict=True))


def _name(template: str, ending: str) -> str:
    return template.replace("${ext}", ending.lstrip("."))


def staged(root: Path, version: str = "0.5.0", commit: str = COMMIT) -> None:
    root.mkdir(parents=True, exist_ok=True)
    package = f"signed-package-fixture {version}".encode()
    for build, target in TARGETS.items():
        platform, arch = target.platform, target.arch
        names = _names(version, commit)[build]
        directory = root / build
        directory.mkdir()
        name = _name(names["update"], target.payload)
        (directory / name).write_bytes(package)
        (directory / f"{name}.blockmap").write_bytes(f"blockmap {version}".encode())
        files = [{"url": name, "sha512": sha512(package), "size": len(package)}]
        (directory / target.manifest).write_text(
            yaml.safe_dump({"version": version, "releaseName": commit, "files": files})
        )
        stamp: dict[str, object] = {
            "version": version,
            "commit": commit,
            "platform": platform,
            "arch": arch,
            "release": True,
            "signed": platform != "linux",
        }
        if platform == "darwin":
            dmg = _name(names["dmg"], ".dmg")
            (directory / dmg).write_bytes(STAPLED)
            stamp["installer"] = {"name": dmg, "sha512": sha512(STAPLED), "size": len(STAPLED)}
        (directory / "release.json").write_text(json.dumps(stamp))
    sign_feeds(root, tuple(TARGETS.values()), RELEASE_KEY)


def _old_blockmap(update: str, running: str, newest: str) -> str:
    """The address electron-updater fetches the running version's blockmap from, by its own code."""
    provider = "./node_modules/electron-updater/out/providers/Provider.js"
    asked = _node(
        "import {createRequire} from 'node:module';"
        f"const {{Provider}} = createRequire(process.cwd() + '/')({provider!r});"
        "const [old] = Provider.prototype.getBlockMapFiles.call("
        f"null, new URL({update!r}), {running!r}, {newest!r});"
        "console.log(JSON.stringify(old.href));"
    )
    assert isinstance(asked, str)
    return asked


@pytest.mark.parametrize("build", ["darwin-universal", "win32-x64", "win32-arm64"])
def test_an_update_finds_the_running_versions_blockmap_where_electron_updater_asks(
    tmp_path: Path, build: str
) -> None:
    """electron-updater fetches the running version's blockmap from the feed when it saved none, and
    without it downloads the whole update. An AppImage carries its own blockmap inside it."""
    target = TARGETS[build]
    feed = tmp_path / "feed"
    for version, commit in (("0.5.0", COMMIT), ("0.5.1", "b" * 40)):
        staged(tmp_path / version, version, commit)
        plan = plan_release(tmp_path / version, commit, (target,))
        publish_to_folder(plan, feed, "atlas")
    channel = f"https://feed.test/atlas/stable/{target.platform}/{target.arch}/"
    newest = yaml.safe_load(
        (feed / urlparse(channel).path.lstrip("/") / target.manifest).read_text()
    )

    asked = _old_blockmap(urljoin(channel, newest["files"][0]["url"]), "0.5.0", "0.5.1")

    published = feed / unquote(urlparse(asked).path).lstrip("/")
    assert published.is_file(), f"electron-updater asks for {asked}, which the feed doesn't hold"
    assert published.read_bytes() == b"blockmap 0.5.0"


def test_complete_release_orders_all_payloads_before_channel_manifests(tmp_path: Path) -> None:
    staged(tmp_path)
    plan = plan_release(tmp_path, COMMIT, tuple(TARGETS.values()))
    assert len(plan.payloads) == 11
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

    name = "Atlas-0.5.0-win32-x64.exe"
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
        ("stable/win32/x64/Atlas-latest.exe", "Atlas-0.5.0-win32-x64.exe"),
        ("stable/win32/arm64/Atlas-latest.exe", "Atlas-0.5.0-win32-arm64.exe"),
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
    name = "Atlas-0.5.0-win32-x64.exe"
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
    payload = feed / "Atlas-0.5.0-win32-x64.exe"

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
            "Atlas-0.5.0-linux-x64.AppImage",
            "Atlas-0.5.0-linux-x64.AppImage.blockmap",
            "Atlas-latest.AppImage",
            "latest-linux.yml",
            "latest-linux.yml.sig",
        ]
    )


def test_parallel_publish_keeps_strict_phase_barriers_across_all_targets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import threading

    from scripts.publish_desktop import publish

    staged(tmp_path)
    lock = threading.Lock()
    written: list[str] = []

    def request(command: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        if command[2] in ("get-object", "head-object"):
            return subprocess.CompletedProcess(command, 1, "", "NoSuchKey")
        with lock:
            written.append(command[command.index("--key") + 1])
        return subprocess.CompletedProcess(command, 0, "{}", "")

    monkeypatch.setattr(subprocess, "run", request)
    plan = plan_release(tmp_path, COMMIT, tuple(TARGETS.values()))
    publish(plan, "test-bucket", "atlas")

    payload_keys = {f"atlas/{u.key}" for u in plan.payloads}
    manifest_keys = {f"atlas/{m.key}" for m in plan.manifests}
    sig_keys = {f"atlas/{m.signature.key}" for m in plan.manifests if m.signature}
    latest_keys = {f"atlas/{u.key}" for u in plan.latest}

    last_payload = max(i for i, k in enumerate(written) if k in payload_keys)
    first_manifest = min(i for i, k in enumerate(written) if k in manifest_keys)
    last_manifest_or_sig = max(i for i, k in enumerate(written) if k in manifest_keys | sig_keys)
    first_latest = min(i for i, k in enumerate(written) if k in latest_keys)

    assert last_payload < first_manifest
    assert last_manifest_or_sig < first_latest
    for sig in sig_keys:
        feed = sig.removesuffix(".sig")
        assert written.index(feed) < written.index(sig)
