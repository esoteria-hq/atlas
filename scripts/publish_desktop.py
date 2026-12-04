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
targets ask only that the build was a release build.

`--bucket` publishes to S3; `--folder` lays the same files out in a folder by the same rules, for
a test feed served over HTTPS (Release verification); with neither it only validates.
"""

import argparse
import base64
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import yaml

from atlas.desktop_version import stable_version


@dataclass(frozen=True)
class Target:
    """One desktop build a release can carry, and what its folder must hold."""

    platform: str
    arch: str
    # The channel manifest electron-updater reads for this build.
    manifest: str
    # The update payload's ending, which the manifest must list.
    payload: str
    # Whether only a code-signed build may be published: Linux has no code signature, and Windows
    # is signed once there is a certificate, as its stamp says (scripts/windows-release.mjs).
    signature_required: bool
    # The always-newest download (its ending, its type), or None when there is none.
    newest: tuple[str, str] | None


TARGETS = {
    "darwin-universal": Target(
        "darwin",
        "universal",
        "latest-mac.yml",
        ".zip",
        signature_required=True,
        newest=(".dmg", "application/x-apple-diskimage"),
    ),
    "win32-x64": Target(
        "win32",
        "x64",
        "latest.yml",
        ".exe",
        signature_required=False,
        newest=(".exe", "application/vnd.microsoft.portable-executable"),
    ),
    "win32-arm64": Target(
        "win32",
        "arm64",
        "latest.yml",
        ".exe",
        signature_required=False,
        newest=(".exe", "application/vnd.microsoft.portable-executable"),
    ),
    "linux-x64": Target(
        "linux",
        "x64",
        "latest-linux.yml",
        ".AppImage",
        signature_required=False,
        newest=(".AppImage", "application/vnd.appimage"),
    ),
    "linux-arm64": Target(
        "linux",
        "arm64",
        "latest-linux-arm64.yml",
        ".AppImage",
        signature_required=False,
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
class ReleasePlan:
    version: str
    commit: str
    payloads: list[Upload]
    manifests: list[Upload]
    # Each always-newest download again under its fixed name, written last.
    latest: list[Newest]


def digest(path: Path) -> str:
    with path.open("rb") as file:
        return base64.b64encode(hashlib.file_digest(file, "sha512").digest()).decode()


def plan_release(root: Path, commit: str, targets: tuple[Target, ...] = MACS) -> ReleasePlan:
    """Reject mixed, incomplete or corrupt builds before the first network mutation."""
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("expected a full commit")
    payloads: list[Upload] = []
    manifests: list[Upload] = []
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
        stable_version(stamp["version"])
        if release_version and release_version != stamp["version"]:
            raise ValueError("all platforms must use the same version")
        release_version = stamp["version"]
        manifest = directory / target.manifest
        if not manifest.exists():
            raise ValueError(f"missing channel manifest: {manifest}")
        metadata = yaml.safe_load(manifest.read_text())
        if (metadata["version"], metadata["releaseName"]) != (release_version, commit):
            raise ValueError("manifest identity differs from the signed package identity")
        prefix = f"Atlas-{release_version}-{commit[:12]}-{platform}-{arch}."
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
            listed.append(_notarized_dmg(directory, stamp, prefix))
        key = f"stable/{platform}/{arch}"
        payloads.extend(Upload(path, f"{key}/{path.name}", digest(path)) for path in listed)
        manifests.append(Upload(manifest, f"{key}/{manifest.name}", digest(manifest)))
        if target.newest:
            ending, content_type = target.newest
            latest.extend(
                Newest(path, f"{key}/Atlas-latest{ending}", digest(path), content_type)
                for path in listed
                if path.suffix == ending
            )
    return ReleasePlan(release_version, commit, payloads, manifests, latest)


def _notarized_dmg(directory: Path, stamp: dict[str, Any], prefix: str) -> Path:
    """The Mac's DMG as Apple notarized it: stapled after the build, so it is no update payload
    and the manifest doesn't list it; release.json names it with its digest instead."""
    installer = stamp.get("installer")
    if not isinstance(installer, dict):
        raise ValueError("missing the notarized installer in release.json")
    named = cast(dict[str, Any], installer)
    name = str(named.get("name", ""))
    if Path(name).name != name or not name.startswith(prefix) or not name.endswith(".dmg"):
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


def publish(plan: ReleasePlan, bucket: str, prefix: str) -> None:
    """Conditional writes prevent replacing an immutable payload or racing a channel promotion."""
    previous: dict[str, str | None] = {}
    with tempfile.TemporaryDirectory(prefix="atlas-channel-") as temporary:
        for index, manifest in enumerate(plan.manifests):
            key = "/".join(filter(None, (prefix.strip("/"), manifest.key)))
            path = Path(temporary) / str(index)
            found = aws(
                "get-object", "--bucket", bucket, "--key", key, str(path), allow_missing=True
            )
            previous[key] = found["ETag"] if found else None
            if found:
                _follows(plan, yaml.safe_load(path.read_text()))
        for payload in plan.payloads:
            key = "/".join(filter(None, (prefix.strip("/"), payload.key)))
            found = aws("head-object", "--bucket", bucket, "--key", key, allow_missing=True)
            if found:
                if found.get("Metadata", {}).get("sha512") != payload.digest:
                    raise ValueError(
                        f"immutable artifact already exists with different bytes: {key}"
                    )
                continue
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
        for manifest in plan.manifests:
            key = "/".join(filter(None, (prefix.strip("/"), manifest.key)))
            etag = previous[key]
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
        # Last, once the channel names the version: the Download button's newest, replaced each time
        for installer in plan.latest:
            saved_as = "Atlas" + Path(installer.key).suffix
            aws(
                "put-object",
                "--bucket",
                bucket,
                "--key",
                "/".join(filter(None, (prefix.strip("/"), installer.key))),
                "--body",
                str(installer.path),
                "--content-type",
                installer.content_type,
                "--content-disposition",
                f'attachment; filename="{saved_as}"',
                "--cache-control",
                "no-cache,max-age=0",
                "--metadata",
                f"sha512={installer.digest},version={plan.version}",
            )


def _follows(plan: ReleasePlan, published: dict[str, Any]) -> None:
    """Refuse a release that would take a channel back, or give a published version other bytes."""
    if stable_version(published["version"]) > stable_version(plan.version):
        raise ValueError("stable promotion cannot downgrade")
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
    for upload in (*plan.manifests, *plan.latest):
        _put(upload.path, root / upload.key)


def _put(source: Path, path: Path) -> None:
    """Writes `source` at `path` whole: a server reading it never sees half a file."""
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
    args = parser.parse_args()
    if args.bucket and args.folder:
        parser.error("give --bucket or --folder, not both")
    names = [name.strip() for name in args.targets.split(",") if name.strip()]
    if not names or any(name not in TARGETS for name in names):
        parser.error(f"--targets takes {', '.join(TARGETS)}")
    plan = plan_release(args.artifacts, args.commit, tuple(TARGETS[name] for name in names))
    if args.bucket:
        publish(plan, args.bucket, args.prefix)
    if args.folder:
        publish_to_folder(plan, args.folder, args.prefix)
    print(f"validated Atlas {plan.version} from {plan.commit} for {', '.join(names)}")


if __name__ == "__main__":
    main()
