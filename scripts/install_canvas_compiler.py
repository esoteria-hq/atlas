"""Install the npm packages the Canvas compiler needs (`typescript`, `@types/react`, `csstype`),
pinned to the versions and SHA-512 integrity hashes in `desktop/bun.lock`.

Stdlib-only so it runs during Docker image builds and inside the Windows installer's Python
without requiring npm or Bun on the target computer.
"""

import argparse
import base64
import hashlib
import io
import json
import os
import re
import shutil
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path
from typing import cast

PACKAGES = ("typescript", "@types/react", "csstype")
DEFAULT_REGISTRY = "https://registry.npmjs.org"


def pinned_package(lock_text: str, name: str) -> tuple[str, str] | None:
    """Return `(version, integrity)` for `name` in `desktop/bun.lock`, or None if absent."""
    escaped = re.escape(name)
    pattern = re.compile(
        rf'^    "{escaped}": \["{escaped}@([^"]+)", .*?"(sha512-[^"]+)"\],$',
        re.MULTILINE,
    )
    match = pattern.search(lock_text)
    if match is None:
        return None
    return match.group(1), match.group(2)


def _installed_version(folder: Path) -> str | None:
    package_json = folder / "package.json"
    if not package_json.is_file():
        return None
    try:
        data = json.loads(package_json.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    version = data.get("version")
    return version if isinstance(version, str) else None


def _integrity(raw: bytes) -> str:
    return "sha512-" + base64.b64encode(hashlib.sha512(raw).digest()).decode("ascii")


def _extract_stripped(raw: bytes, destination: Path) -> None:
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as archive:
        for member in archive.getmembers():
            parts = Path(member.name).parts
            if len(parts) <= 1:
                continue
            relative = Path(*parts[1:])
            if relative.is_absolute() or ".." in relative.parts:
                raise ValueError(f"refusing unsafe tar path: {member.name}")
            target = destination / relative
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
            elif member.isfile():
                target.parent.mkdir(parents=True, exist_ok=True)
                extracted = archive.extractfile(member)
                if extracted is not None:
                    target.write_bytes(extracted.read())


def _install_one(
    name: str,
    version: str,
    expected_integrity: str,
    destination: Path,
    *,
    registry: str = DEFAULT_REGISTRY,
) -> bool:
    if _installed_version(destination) == version:
        return False
    leaf = name.rsplit("/", 1)[-1]
    url = f"{registry.rstrip('/')}/{name}/-/{leaf}-{version}.tgz"
    if not url.startswith(("https://", "http://127.0.0.1:", "http://localhost:")):
        raise ValueError(f"refusing non-HTTPS registry URL: {url}")
    with urllib.request.urlopen(url, timeout=60) as response:
        raw = response.read()
    actual = _integrity(raw)
    if actual != expected_integrity:
        raise ValueError(
            f"integrity mismatch for {name}@{version}: expected {expected_integrity}, got {actual}"
        )
    destination.parent.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix="atlas-npm-", dir=destination.parent))
    try:
        _extract_stripped(raw, scratch)
        if os.name != "nt":
            # mkdtemp creates 0o700; Docker runs as non-root uid 1000 and must read the package.
            os.chmod(scratch, 0o755)
        if destination.exists():
            shutil.rmtree(destination)
        os.replace(scratch, destination)
    except BaseException:
        shutil.rmtree(scratch, ignore_errors=True)
        raise
    return True


def install_packages(
    code_root: Path,
    *,
    registry: str = DEFAULT_REGISTRY,
    packages: tuple[str, ...] = PACKAGES,
) -> list[str]:
    """Install missing or outdated Canvas compiler packages into `<code_root>/desktop/node_modules`.
    Returns the list of packages newly installed."""
    lock_file = code_root / "desktop" / "bun.lock"
    if not lock_file.is_file():
        raise FileNotFoundError(f"missing {lock_file}")
    lock_text = lock_file.read_text(encoding="utf-8")
    node_modules = code_root / "desktop" / "node_modules"
    installed: list[str] = []

    for name in packages:
        pinned = pinned_package(lock_text, name)
        if pinned is None:
            raise ValueError(f"{name} is not pinned in {lock_file}")
        version, expected_integrity = pinned
        destination = node_modules.joinpath(*name.split("/"))
        if _install_one(name, version, expected_integrity, destination, registry=registry):
            installed.append(name)
    return installed


def install_browser_script_runtime(
    code_root: Path,
    *,
    registry: str = DEFAULT_REGISTRY,
) -> bool:
    """Install pinned `playwright-core` from `cloud_computer/run_code/package-lock.json` into
    `cloud_computer/run_code/node_modules/playwright-core`. Returns True if newly installed."""
    lock_file = code_root / "cloud_computer" / "run_code" / "package-lock.json"
    if not lock_file.is_file():
        raise FileNotFoundError(f"missing {lock_file}")
    raw_data: object = json.loads(lock_file.read_text(encoding="utf-8"))
    packages = (
        cast(dict[str, object], raw_data).get("packages") if isinstance(raw_data, dict) else None
    )
    held = (
        cast(dict[str, object], packages).get("node_modules/playwright-core")
        if isinstance(packages, dict)
        else None
    )
    if not isinstance(held, dict):
        raise ValueError(f"playwright-core is not pinned in {lock_file}")
    held_fields = cast(dict[str, object], held)
    version = held_fields.get("version")
    integrity = held_fields.get("integrity")
    if not isinstance(version, str) or not isinstance(integrity, str):
        raise ValueError(f"invalid playwright-core pin in {lock_file}")
    destination = code_root / "cloud_computer" / "run_code" / "node_modules" / "playwright-core"
    return _install_one("playwright-core", version, integrity, destination, registry=registry)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Install pinned Canvas compiler npm packages from desktop/bun.lock."
    )
    parser.add_argument(
        "--code",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Atlas checkout root containing desktop/bun.lock",
    )
    parser.add_argument("--registry", default=DEFAULT_REGISTRY)
    parser.add_argument(
        "--with-playwright",
        action="store_true",
        help="Also install pinned playwright-core for browser scripts.",
    )
    args = parser.parse_args(argv)
    try:
        install_packages(args.code, registry=args.registry)
        if args.with_playwright:
            install_browser_script_runtime(args.code, registry=args.registry)
    except (OSError, ValueError, tarfile.TarError) as error:
        sys.stderr.write(f"install_canvas_compiler: {error}\n")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
