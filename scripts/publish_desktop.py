"""Validate a complete desktop release; publish immutable payloads before channel metadata, then
each always-newest download.

The target is the one Mac app, for Apple chip and Intel alike, unless `--targets` names others:
each Windows chip's installer (x64 and arm64), and each Linux chip's AppImage. After the channel
manifests, the Mac DMG is copied to `stable/darwin/universal/Atlas-latest.dmg`, each AppImage to
`stable/linux/<arch>/Atlas-latest.AppImage` and each Windows installer to
`stable/win32/<arch>/Atlas-latest.exe`, never cached and saved as `Atlas.dmg`, `Atlas.AppImage` or
`Atlas.exe`, so every Download button always gives the newest
(docs/specs/2026-10-10-desktop-updates-and-releases.md). The DMG is notarized and stapled after the
build, so it is checked against the digest release.json gives it, not the manifest's: Macs update
from the zip alone. An AppImage, or the Windows installer, is both the download and the update.
Linux has no code signature and Windows ships unsigned until there is a certificate, so those
targets ask that the build was a release build. A Linux feed also carries Esoteria's signature
beside it, `<feed>.sig`: `--sign` writes it with the private key in LINUX_UPDATE_SIGNING_KEY, and
the plan refuses one the keys in desktop/build/linux-update-keys.pem don't verify
(docs/adr/2026-12-04-linux-updates-are-signed-by-esoterias-release-key.md).

`--bucket` publishes to S3; `--folder` lays the same files out in a folder by the same rules, for
a test feed served over HTTPS (Release verification); with neither it only validates.
"""

import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import yaml
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from atlas.versions import CHANNELS, ReleaseChannel, channel_version

# The public keys a Linux feed's signature must verify against, which the app and installer carry.
KEYS_FILE = Path(__file__).resolve().parent.parent / "desktop/build/linux-update-keys.pem"


@dataclass(frozen=True)
class Target:
    """One desktop build a release can carry, and what its folder must hold."""

    platform: str
    arch: str
    # The channel manifest electron-updater reads for this build.
    manifest: str
    # The update payload's ending, which the manifest must list.
    payload: str
    # Whether only a code-signed build may be published (Linux has no code signature).
    signature_required: bool
    # Whether the feed must carry Esoteria's signature beside it: Linux's, for want of a code one.
    feed_signed: bool
    # The always-newest download (its ending, its type), or None when there is none.
    newest: tuple[str, str] | None


TARGETS = {
    "darwin-universal": Target(
        "darwin",
        "universal",
        "latest-mac.yml",
        ".zip",
        signature_required=True,
        feed_signed=False,
        newest=(".dmg", "application/x-apple-diskimage"),
    ),
    "win32-x64": Target(
        "win32",
        "x64",
        "latest.yml",
        ".exe",
        signature_required=False,
        feed_signed=False,
        newest=(".exe", "application/vnd.microsoft.portable-executable"),
    ),
    "win32-arm64": Target(
        "win32",
        "arm64",
        "latest.yml",
        ".exe",
        signature_required=False,
        feed_signed=False,
        newest=(".exe", "application/vnd.microsoft.portable-executable"),
    ),
    "linux-x64": Target(
        "linux",
        "x64",
        "latest-linux.yml",
        ".AppImage",
        signature_required=False,
        feed_signed=True,
        newest=(".AppImage", "application/vnd.appimage"),
    ),
    "linux-arm64": Target(
        "linux",
        "arm64",
        "latest-linux-arm64.yml",
        ".AppImage",
        signature_required=False,
        feed_signed=True,
        newest=(".AppImage", "application/vnd.appimage"),
    ),
}
MACS = (TARGETS["darwin-universal"],)


@dataclass(frozen=True)
class Upload:
    path: Path
    key: str
    digest: str


@dataclass(frozen=True)
class Newest(Upload):
    content_type: str


@dataclass(frozen=True)
class Manifest(Upload):
    # Its signature, published right after it, or None for a feed that carries none.
    signature: Upload | None


@dataclass(frozen=True)
class ReleasePlan:
    version: str
    commit: str
    payloads: list[Upload]
    manifests: list[Manifest]
    # Each always-newest download again under its fixed name, written last.
    latest: list[Newest]
    channel: ReleaseChannel = "stable"


def digest(path: Path) -> str:
    with path.open("rb") as file:
        return base64.b64encode(hashlib.file_digest(file, "sha512").digest()).decode()


def release_keys(text: str) -> tuple[Ed25519PublicKey, ...]:
    """Each PEM public key in a key file's `text`; anything but an Ed25519 key is an error."""
    keys: list[Ed25519PublicKey] = []
    for block in re.findall(r"-----BEGIN PUBLIC KEY-----.+?-----END PUBLIC KEY-----", text, re.S):
        key = serialization.load_pem_public_key(block.encode())
        if not isinstance(key, Ed25519PublicKey):
            raise ValueError("a Linux update key must be an Ed25519 public key")
        keys.append(key)
    return tuple(keys)


def signature_path(feed: Path) -> Path:
    return feed.with_name(feed.name + ".sig")


def sign_feeds(root: Path, targets: tuple[Target, ...], key: Ed25519PrivateKey) -> None:
    """Write each feed-signed target's `<feed>.sig`: its feed's signature in base64."""
    for target in targets:
        if target.feed_signed:
            feed = root / f"{target.platform}-{target.arch}" / target.manifest
            signature = base64.b64encode(key.sign(feed.read_bytes())).decode()
            signature_path(feed).write_text(signature + "\n")


def _signed_feed(feed: Path, keys: tuple[Ed25519PublicKey, ...]) -> Path:
    if not keys:
        raise ValueError(f"no key in {KEYS_FILE} to check a Linux feed's signature against")
    path = signature_path(feed)
    try:
        signature = base64.b64decode(path.read_text().strip(), validate=True)
    except (OSError, ValueError):
        raise ValueError(f"missing or unreadable signature for {feed}") from None
    for key in keys:
        try:
            key.verify(signature, feed.read_bytes())
            return path
        except InvalidSignature:
            continue
    raise ValueError(f"no key in {KEYS_FILE} verifies the signature of {feed}")


def plan_release(
    root: Path,
    commit: str,
    targets: tuple[Target, ...] = MACS,
    *,
    channel: ReleaseChannel = "stable",
) -> ReleasePlan:
    """Reject mixed, incomplete or corrupt builds, and unsigned Linux feeds, before the first
    network mutation."""
    if channel not in CHANNELS:
        raise ValueError(f"unknown release channel: {channel}")
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("expected a full commit")
    keys = release_keys(KEYS_FILE.read_text())
    payloads: list[Upload] = []
    manifests: list[Manifest] = []
    latest: list[Newest] = []
    release_version = ""
    for target in targets:
        platform, arch = target.platform, target.arch
        directory = root / f"{platform}-{arch}"
        stamp = json.loads((directory / "release.json").read_text())
        if stamp.get("release") is not True:
            raise ValueError("only release builds can be promoted, never a smoke build")
        if target.signature_required and stamp.get("signed") is not True:
            raise ValueError("only signed release builds can be promoted")
        if (stamp["commit"], stamp["platform"], stamp["arch"]) != (commit, platform, arch):
            raise ValueError("all platforms must come from the requested commit")
        channel_version(stamp["version"], channel)
        if release_version and release_version != stamp["version"]:
            raise ValueError("all platforms must use the same version")
        release_version = stamp["version"]
        manifest = directory / target.manifest
        if not manifest.exists():
            raise ValueError(f"missing channel manifest: {manifest}")
        metadata = yaml.safe_load(manifest.read_text())
        if (metadata["version"], metadata["releaseName"]) != (release_version, commit):
            raise ValueError("manifest identity differs from the signed package identity")
        # Named as scripts/release-artifacts.mjs says: electron-updater finds the running version's
        # blockmap by this name with its version in place of this one.
        prefix = f"Atlas-{release_version}-{platform}-{arch}."
        listed: list[Path] = []
        for item in metadata["files"]:
            name = item["url"]
            if Path(name).name != name or not name.startswith(prefix):
                raise ValueError("payloads must use immutable relative artifact names")
            path = directory / name
            if digest(path) != item["sha512"] or path.stat().st_size != item["size"]:
                raise ValueError(f"payload checksum differs: {name}")
            listed.append(path)
        if target.payload not in {path.suffix for path in listed}:
            raise ValueError(f"missing installer or update payload for {platform}/{arch}")
        # Each payload's blockmap: `.zip.blockmap`, `.exe.blockmap`, `.AppImage.blockmap`.
        listed += sorted(directory.glob(prefix + "*.blockmap"))
        if platform == "darwin":
            dmg = f"Atlas-{release_version}-{commit[:12]}-{platform}-{arch}.dmg"
            listed.append(_notarized_dmg(directory, stamp, dmg))
        key = f"{channel}/{platform}/{arch}"
        payloads.extend(Upload(path, f"{key}/{path.name}", digest(path)) for path in listed)
        signature = None
        if target.feed_signed:
            signed = _signed_feed(manifest, keys)
            signature = Upload(signed, f"{key}/{signed.name}", digest(signed))
        manifests.append(Manifest(manifest, f"{key}/{manifest.name}", digest(manifest), signature))
        if target.newest:
            ending, content_type = target.newest
            latest.extend(
                Newest(path, f"{key}/Atlas-latest{ending}", digest(path), content_type)
                for path in listed
                if path.suffix == ending
            )
    return ReleasePlan(release_version, commit, payloads, manifests, latest, channel=channel)


def _notarized_dmg(directory: Path, stamp: dict[str, Any], expected: str) -> Path:
    """The Mac's DMG as Apple notarized it: stapled after the build, so it is no update payload
    and the manifest doesn't list it; release.json names it with its digest instead."""
    installer = stamp.get("installer")
    if not isinstance(installer, dict):
        raise ValueError("missing the notarized installer in release.json")
    named = cast(dict[str, Any], installer)
    name = str(named.get("name", ""))
    if name != expected:
        raise ValueError("the installer must use its immutable artifact name")
    path = directory / name
    if not path.exists():
        raise ValueError(f"missing installer: {name}")
    if digest(path) != named.get("sha512") or path.stat().st_size != named.get("size"):
        raise ValueError(f"installer checksum differs: {name}")
    return path


def aws(*args: str, allow_missing: bool = False) -> dict[str, Any] | None:
    result = subprocess.run(["aws", "s3api", *args], capture_output=True, text=True)
    if result.returncode:
        if allow_missing and any(
            word in result.stderr for word in ("NoSuchKey", "Not Found", "404")
        ):
            return None
        raise RuntimeError(result.stderr.strip())
    return json.loads(result.stdout) if result.stdout.strip() else {}


def _s3_key(prefix: str, relative: str) -> str:
    return "/".join(filter(None, (prefix.strip("/"), relative)))


def _upload_payload(bucket: str, prefix: str, payload: Upload) -> None:
    key = _s3_key(prefix, payload.key)
    found = aws("head-object", "--bucket", bucket, "--key", key, allow_missing=True)
    if found:
        if found.get("Metadata", {}).get("sha512") != payload.digest:
            raise ValueError(f"immutable artifact already exists with different bytes: {key}")
        return
    aws(
        "put-object",
        "--bucket",
        bucket,
        "--key",
        key,
        "--body",
        str(payload.path),
        "--if-none-match",
        "*",
        "--metadata",
        f"sha512={payload.digest}",
        "--cache-control",
        "public,max-age=31536000,immutable",
    )


def _upload_manifest(bucket: str, prefix: str, manifest: Manifest, etag: str | None) -> None:
    key = _s3_key(prefix, manifest.key)
    condition = ["--if-match", etag] if etag else ["--if-none-match", "*"]
    aws(
        "put-object",
        "--bucket",
        bucket,
        "--key",
        key,
        "--body",
        str(manifest.path),
        "--content-type",
        "text/yaml",
        "--cache-control",
        "no-cache,max-age=0",
        *condition,
    )
    if manifest.signature:
        aws(
            "put-object",
            "--bucket",
            bucket,
            "--key",
            _s3_key(prefix, manifest.signature.key),
            "--body",
            str(manifest.signature.path),
            "--content-type",
            "text/plain",
            "--cache-control",
            "no-cache,max-age=0",
        )


def _upload_latest(bucket: str, prefix: str, version: str, installer: Newest) -> None:
    saved_as = "Atlas" + Path(installer.key).suffix
    aws(
        "put-object",
        "--bucket",
        bucket,
        "--key",
        _s3_key(prefix, installer.key),
        "--body",
        str(installer.path),
        "--content-type",
        installer.content_type,
        "--content-disposition",
        f'attachment; filename="{saved_as}"',
        "--cache-control",
        "no-cache,max-age=0",
        "--metadata",
        f"sha512={installer.digest},version={version}",
    )


def publish(plan: ReleasePlan, bucket: str, prefix: str) -> None:
    """Conditional writes prevent replacing an immutable payload or racing a channel promotion.

    Each phase runs concurrently across targets while keeping strict phase barriers: verify all
    existing manifests, then upload all immutable payloads, then publish all channel manifests
    (each followed immediately by its signature), then update all always-newest installers.
    """
    with (
        tempfile.TemporaryDirectory(prefix="atlas-channel-") as temporary,
        ThreadPoolExecutor(max_workers=6) as pool,
    ):

        def check_manifest(item: tuple[int, Manifest]) -> tuple[str, str | None]:
            index, manifest = item
            key = _s3_key(prefix, manifest.key)
            path = Path(temporary) / str(index)
            found = aws(
                "get-object", "--bucket", bucket, "--key", key, str(path), allow_missing=True
            )
            if found:
                _follows(plan, yaml.safe_load(path.read_text()))
            return key, found["ETag"] if found else None

        def send_payload(payload: Upload) -> None:
            _upload_payload(bucket, prefix, payload)

        def send_manifest(manifest: Manifest) -> None:
            _upload_manifest(bucket, prefix, manifest, previous[_s3_key(prefix, manifest.key)])

        def send_latest(installer: Newest) -> None:
            _upload_latest(bucket, prefix, plan.version, installer)

        previous = dict(pool.map(check_manifest, enumerate(plan.manifests)))
        for _ in pool.map(send_payload, plan.payloads):
            pass
        for _ in pool.map(send_manifest, plan.manifests):
            pass
        for _ in pool.map(send_latest, plan.latest):
            pass


def _follows(plan: ReleasePlan, published: dict[str, Any]) -> None:
    if channel_version(published["version"], plan.channel) > channel_version(
        plan.version, plan.channel
    ):
        raise ValueError(f"{plan.channel} promotion cannot downgrade")
    if published["version"] == plan.version and published["releaseName"] != plan.commit:
        raise ValueError("a published version cannot change its commit; bump the version")


def publish_to_folder(plan: ReleasePlan, folder: Path, prefix: str = "") -> None:
    """The bucket's keys as files under `folder`, in the bucket's order and by its rules."""
    root = folder / prefix.strip("/")
    for manifest in plan.manifests:
        if (root / manifest.key).exists():
            _follows(plan, yaml.safe_load((root / manifest.key).read_text()))
    for payload in plan.payloads:
        path = root / payload.key
        if path.exists():
            if digest(path) != payload.digest:
                raise ValueError(
                    f"immutable artifact already exists with different bytes: {payload.key}"
                )
            continue
        _put(payload.path, path)
    for manifest in plan.manifests:
        _put(manifest.path, root / manifest.key)
        if manifest.signature:
            _put(manifest.signature.path, root / manifest.signature.key)
    for installer in plan.latest:
        _put(installer.path, root / installer.key)


def _put(source: Path, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".partial")
    shutil.copyfile(source, partial)
    partial.replace(path)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifacts", type=Path)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--bucket")
    parser.add_argument("--folder", type=Path, help="lay the release out here instead of S3")
    parser.add_argument("--prefix", default="")
    parser.add_argument(
        "--targets", default="darwin-universal", help="platform-arch, comma-separated"
    )
    parser.add_argument(
        "--channel",
        default="stable",
        choices=CHANNELS,
        help="release channel feed to promote into",
    )
    parser.add_argument(
        "--sign",
        action="store_true",
        help="sign each Linux feed first, with the PEM key in LINUX_UPDATE_SIGNING_KEY",
    )
    args = parser.parse_args()
    if args.bucket and args.folder:
        parser.error("give --bucket or --folder, not both")
    names = [name.strip() for name in args.targets.split(",") if name.strip()]
    if not names or any(name not in TARGETS for name in names):
        parser.error(f"--targets takes {', '.join(TARGETS)}")
    targets = tuple(TARGETS[name] for name in names)
    if args.sign:
        pem = os.environ.get("LINUX_UPDATE_SIGNING_KEY", "")
        if not pem.strip():
            parser.error("--sign needs the release's Linux update key in LINUX_UPDATE_SIGNING_KEY")
        key = serialization.load_pem_private_key(pem.encode(), password=None)
        if not isinstance(key, Ed25519PrivateKey):
            parser.error("LINUX_UPDATE_SIGNING_KEY must be an Ed25519 private key")
        sign_feeds(args.artifacts, targets, key)
    plan = plan_release(args.artifacts, args.commit, targets, channel=args.channel)
    if args.bucket:
        publish(plan, args.bucket, args.prefix)
    if args.folder:
        publish_to_folder(plan, args.folder, args.prefix)
    print(f"validated Atlas {plan.version} from {plan.commit} for {', '.join(names)}")


if __name__ == "__main__":
    main()
