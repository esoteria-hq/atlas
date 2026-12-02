"""Validate a complete desktop release; publish immutable payloads before channel metadata, then
the Mac's always-newest installer.

The target is the one Mac app, for Apple chip and Intel alike, unless `--targets` names others:
Windows waits for a Windows signing certificate. After the channel manifests, the Mac DMG is copied
to `stable/darwin/universal/Atlas-latest.dmg`, never cached and saved as `Atlas.dmg`, so every
Download button always gives the newest (docs/specs/2026-10-10-desktop-updates-and-releases.md).
The DMG is notarized and stapled after the build, so it is checked against the digest release.json
gives it, not the manifest's: Macs update from the zip alone.
"""

import argparse
import base64
import hashlib
import json
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import yaml

from atlas.desktop_version import stable_version

PLATFORMS = (("darwin", "universal"), ("win32", "x64"))
MACS = PLATFORMS[:1]
LATEST = "Atlas-latest.dmg"


@dataclass(frozen=True)
class Upload:
    path: Path
    key: str
    digest: str


@dataclass(frozen=True)
class ReleasePlan:
    version: str
    commit: str
    payloads: list[Upload]
    manifests: list[Upload]
    # Each Mac's DMG again under its fixed name, written last.
    latest: list[Upload]


def digest(path: Path) -> str:
    with path.open("rb") as file:
        return base64.b64encode(hashlib.file_digest(file, "sha512").digest()).decode()


def plan_release(
    root: Path, commit: str, targets: tuple[tuple[str, str], ...] = MACS
) -> ReleasePlan:
    """Reject mixed, incomplete or corrupt builds before the first network mutation."""
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("expected a full commit")
    payloads: list[Upload] = []
    manifests: list[Upload] = []
    latest: list[Upload] = []
    release_version = ""
    for platform, arch in targets:
        directory = root / f"{platform}-{arch}"
        stamp = json.loads((directory / "release.json").read_text())
        if stamp.get("signed") is not True:
            raise ValueError("only signed release builds can be promoted")
        if (stamp["commit"], stamp["platform"], stamp["arch"]) != (commit, platform, arch):
            raise ValueError("all platforms must come from the requested commit")
        stable_version(stamp["version"])
        if release_version and release_version != stamp["version"]:
            raise ValueError("all platforms must use the same version")
        release_version = stamp["version"]
        manifest = directory / ("latest-mac.yml" if platform == "darwin" else "latest.yml")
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
        required = {".zip"} if platform == "darwin" else {".exe"}
        if not required.issubset({path.suffix for path in listed}):
            raise ValueError(f"missing installer or update payload for {platform}/{arch}")
        # Each payload's blockmap: `.zip.blockmap`, `.exe.blockmap`.
        listed += sorted(directory.glob(prefix + "*.blockmap"))
        if platform == "darwin":
            listed.append(_notarized_dmg(directory, stamp, prefix))
        key = f"stable/{platform}/{arch}"
        payloads.extend(Upload(path, f"{key}/{path.name}", digest(path)) for path in listed)
        manifests.append(Upload(manifest, f"{key}/{manifest.name}", digest(manifest)))
        latest.extend(
            Upload(path, f"{key}/{LATEST}", digest(path))
            for path in listed
            if path.suffix == ".dmg"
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
                old = yaml.safe_load(path.read_text())
                if stable_version(old["version"]) > stable_version(plan.version):
                    raise ValueError("stable promotion cannot downgrade")
                if old["version"] == plan.version and old["releaseName"] != plan.commit:
                    raise ValueError(
                        "a published version cannot change its commit; bump the version"
                    )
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
            aws(
                "put-object",
                "--bucket",
                bucket,
                "--key",
                "/".join(filter(None, (prefix.strip("/"), installer.key))),
                "--body",
                str(installer.path),
                "--content-type",
                "application/x-apple-diskimage",
                "--content-disposition",
                'attachment; filename="Atlas.dmg"',
                "--cache-control",
                "no-cache,max-age=0",
                "--metadata",
                f"sha512={installer.digest},version={plan.version}",
            )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifacts", type=Path)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--bucket")
    parser.add_argument("--prefix", default="")
    parser.add_argument(
        "--targets",
        default="darwin-universal",
        help="platform-arch, comma-separated (win32-x64 once Windows is signed)",
    )
    args = parser.parse_args()
    known = {f"{platform}-{arch}": (platform, arch) for platform, arch in PLATFORMS}
    names = [name.strip() for name in args.targets.split(",") if name.strip()]
    if not names or any(name not in known for name in names):
        parser.error(f"--targets takes {', '.join(known)}")
    plan = plan_release(args.artifacts, args.commit, tuple(known[name] for name in names))
    if args.bucket:
        publish(plan, args.bucket, args.prefix)
    print(f"validated Atlas {plan.version} from {plan.commit} for {', '.join(names)}")


if __name__ == "__main__":
    main()
