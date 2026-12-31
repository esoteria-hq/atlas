"""Pack, sign, verify, and install Atlas's platform-independent self-hosted Web UI bundle
(`desktop/web/dist`) and Canvas runtime (`desktop/out/canvas/runtime.js`).

Used by `scripts/install.sh` and `scripts/install.ps1` so bare-metal installs on macOS, Linux,
and Windows can serve `/app` and Canvases directly without Docker, and by release CI to build and
sign the `atlas-web-<version>.tar.gz` bundle.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING
from urllib.parse import urlparse

if TYPE_CHECKING:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

DEFAULT_FEED = "https://downloads.esoteria.ai/atlas/stable/web"
FORMAT_VERSION = 1


class WebBundleError(RuntimeError):
    """Raised when a fetched web bundle fails signature, digest, or archive safety checks."""


def _sha512_base64(path: Path) -> str:
    digest = hashlib.sha512()
    with path.open("rb") as fh:
        while chunk := fh.read(65536):
            digest.update(chunk)
    return base64.b64encode(digest.digest()).decode("ascii")


def _web_index_exists(code_root: Path) -> bool:
    dist = code_root / "desktop" / "web" / "dist"
    return (dist / "web" / "index.html").is_file() or (dist / "index.html").is_file()


def bundle_present(code_root: Path) -> bool:
    return (
        _web_index_exists(code_root)
        and (code_root / "desktop" / "out" / "canvas" / "runtime.js").is_file()
    )


def _load_public_keys(keys_pem: str) -> list[Ed25519PublicKey]:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    keys: list[Ed25519PublicKey] = []
    for block in re.findall(
        r"-----BEGIN PUBLIC KEY-----.+?-----END PUBLIC KEY-----", keys_pem, re.DOTALL
    ):
        key = serialization.load_pem_public_key(block.encode("ascii"))
        if isinstance(key, Ed25519PublicKey):
            keys.append(key)
    return keys


def _verify_ed25519(payload: bytes, signature_b64: str, keys_pem: str) -> bool:
    from cryptography.exceptions import InvalidSignature

    try:
        signature = base64.b64decode(signature_b64.strip(), validate=True)
    except ValueError:
        return False
    for key in _load_public_keys(keys_pem):
        try:
            key.verify(signature, payload)
            return True
        except InvalidSignature:
            continue
    return False


def _sign_ed25519(payload: bytes, private_pem: str) -> str:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    key = serialization.load_pem_private_key(private_pem.encode("ascii"), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise WebBundleError("Signing key must be an Ed25519 private key.")
    return base64.b64encode(key.sign(payload)).decode("ascii")


def pack_bundle(
    code_root: Path,
    output_dir: Path,
    *,
    version: str,
    commit: str = "",
    signing_key_pem: str | None = None,
) -> tuple[Path, Path, Path | None]:
    """Pack `desktop/web/dist` and `desktop/out/canvas/runtime.js` into `output_dir`."""
    if not bundle_present(code_root):
        raise WebBundleError(
            f"Built web UI or Canvas runtime missing under {code_root / 'desktop'}."
        )
    output_dir.mkdir(parents=True, exist_ok=True)
    archive_name = f"atlas-web-{version}.tar.gz"
    archive_path = output_dir / archive_name
    web_dist = code_root / "desktop" / "web" / "dist"
    canvas_runtime = code_root / "desktop" / "out" / "canvas" / "runtime.js"

    meta = json.dumps(
        {"format_version": FORMAT_VERSION, "version": version, "commit": commit}, indent=2
    ).encode("utf-8")

    with tarfile.open(archive_path, "w:gz") as tar:
        info = tarfile.TarInfo("web-bundle.json")
        info.size = len(meta)
        info.mode = 0o644
        tar.addfile(info, io.BytesIO(meta))

        for path in sorted(web_dist.rglob("*")):
            if not path.is_file() or path.is_symlink():
                continue
            rel = path.relative_to(web_dist).as_posix()
            tinfo = tar.gettarinfo(str(path), arcname=f"web/dist/{rel}")
            tinfo.mode = 0o644
            with path.open("rb") as fh:
                tar.addfile(tinfo, fh)

        cinfo = tar.gettarinfo(str(canvas_runtime), arcname="canvas/runtime.js")
        cinfo.mode = 0o644
        with canvas_runtime.open("rb") as fh:
            tar.addfile(cinfo, fh)

    digest = _sha512_base64(archive_path)
    manifest_text = f"version: {version}\npath: {archive_name}\nsha512: {digest}\n"
    manifest_path = output_dir / "latest-web.yml"
    manifest_path.write_text(manifest_text, encoding="utf-8")

    sig_path: Path | None = None
    if signing_key_pem:
        sig_path = output_dir / "latest-web.yml.sig"
        sig_path.write_text(
            _sign_ed25519(manifest_text.encode("utf-8"), signing_key_pem) + "\n",
            encoding="utf-8",
        )
    return archive_path, manifest_path, sig_path


def _validate_bundle_member(member: tarfile.TarInfo) -> tuple[str, PurePosixPath] | None:
    if member.name == "web-bundle.json":
        if not member.isfile():
            raise WebBundleError("Archive web-bundle.json is not a regular file.")
        return None
    if not (member.isfile() or member.isdir()):
        raise WebBundleError(f"Archive contains unsupported entry type: {member.name}")
    raw = PurePosixPath(member.name)
    if raw.is_absolute() or ".." in raw.parts or "\\" in member.name:
        raise WebBundleError(f"Archive contains unsafe path: {member.name}")
    if raw.parts[:2] == ("web", "dist"):
        return "web", PurePosixPath(*raw.parts[2:])
    if raw.as_posix() == "canvas/runtime.js":
        return "canvas", PurePosixPath("runtime.js")
    if member.isdir() and raw.as_posix() in ("web", "web/dist", "canvas"):
        return None
    raise WebBundleError(f"Archive contains unexpected path: {member.name}")


def _replace_tree(staged: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        os.chmod(staged, 0o755)
        for item in staged.rglob("*"):
            os.chmod(item, 0o755 if item.is_dir() else 0o644)
    if dest.exists():
        shutil.rmtree(dest)
    os.replace(staged, dest)


def install_from_archive(archive_path: Path, code_root: Path) -> bool:
    """Safely extract a web bundle tarball into `<code_root>/desktop/`."""
    if not archive_path.is_file():
        return False
    desktop_dir = code_root / "desktop"
    desktop_dir.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix="atlas-web-", dir=desktop_dir))
    staged_web = scratch / "web-dist"
    staged_web.mkdir()
    staged_canvas: Path | None = None
    try:
        with tarfile.open(archive_path, "r:gz") as tar:
            members = tar.getmembers()
            validated = [(m, _validate_bundle_member(m)) for m in members]
            for member, target in validated:
                if target is None or member.isdir():
                    continue
                kind, rel = target
                extracted = tar.extractfile(member)
                if extracted is None:
                    continue
                data = extracted.read()
                if kind == "web" and rel.parts:
                    out = staged_web.joinpath(*rel.parts)
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_bytes(data)
                elif kind == "canvas":
                    staged_canvas = scratch / "runtime.js"
                    staged_canvas.write_bytes(data)

        if not (
            (staged_web / "web" / "index.html").is_file() or (staged_web / "index.html").is_file()
        ):
            raise WebBundleError("Web bundle archive does not contain an index.html entry.")
        if staged_canvas is None or not staged_canvas.is_file():
            raise WebBundleError("Web bundle archive does not contain canvas/runtime.js.")

        _replace_tree(staged_web, desktop_dir / "web" / "dist")
        canvas_dest = desktop_dir / "out" / "canvas" / "runtime.js"
        canvas_dest.parent.mkdir(parents=True, exist_ok=True)
        if os.name != "nt":
            os.chmod(staged_canvas, 0o644)
        os.replace(staged_canvas, canvas_dest)
        return True
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def _is_allowed_url(url: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme == "https":
        return bool(parsed.netloc)
    return parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost", "::1")


def _fetch_bytes(url: str) -> bytes:
    if not _is_allowed_url(url):
        raise WebBundleError(f"Refusing non-HTTPS web bundle URL: {url}")
    with urllib.request.urlopen(url, timeout=60) as resp:
        final_url = resp.geturl()
        if url.startswith("https://") and not final_url.startswith("https://"):
            raise WebBundleError(f"Refusing HTTPS-to-HTTP downgrade redirect: {final_url}")
        return bytes(resp.read())


def _parse_feed_manifest(text: str) -> tuple[str, str]:
    path_val = ""
    sha512_val = ""
    for line in text.splitlines():
        if not path_val and line.startswith("path:"):
            path_val = line.split(":", 1)[1].strip().strip("\"'")
        elif not sha512_val and line.startswith("sha512:"):
            sha512_val = line.split(":", 1)[1].strip().strip("\"'")
    if not path_val or "/" in path_val or "\\" in path_val or path_val.startswith("."):
        raise WebBundleError(f"Invalid filename in web bundle manifest: {path_val!r}")
    if not sha512_val:
        raise WebBundleError("Missing sha512 in web bundle manifest.")
    return path_val, sha512_val


def install_from_feed(code_root: Path, *, feed_url: str, keys_pem: str) -> bool:
    """Download, verify (Ed25519 + SHA-512), and install the web bundle from `feed_url`."""
    base = feed_url.rstrip("/")
    try:
        manifest_bytes = _fetch_bytes(f"{base}/latest-web.yml")
        sig_bytes = _fetch_bytes(f"{base}/latest-web.yml.sig")
    except (urllib.error.URLError, OSError):
        return False

    if not _verify_ed25519(manifest_bytes, sig_bytes.decode("utf-8", errors="replace"), keys_pem):
        raise WebBundleError(
            f"Web bundle manifest at {base}/latest-web.yml failed Ed25519 signature verification."
        )

    filename, expected_sha512 = _parse_feed_manifest(manifest_bytes.decode("utf-8"))
    with tempfile.TemporaryDirectory(prefix="atlas-web-dl-") as tmp_dir:
        archive_path = Path(tmp_dir) / filename
        try:
            archive_path.write_bytes(_fetch_bytes(f"{base}/{filename}"))
        except (urllib.error.URLError, OSError):
            return False
        actual_sha512 = _sha512_base64(archive_path)
        if actual_sha512 != expected_sha512:
            raise WebBundleError(
                f"Web bundle {filename} failed SHA-512 digest check:"
                f" expected {expected_sha512}, got {actual_sha512}"
            )
        return install_from_archive(archive_path, code_root)


def copy_prebuilt(source_root: Path, code_root: Path) -> bool:
    """Copy already-built web UI and Canvas runtime from a local checkout `source_root`."""
    if not bundle_present(source_root):
        return False
    if source_root.resolve() == code_root.resolve():
        return True
    desktop_dest = code_root / "desktop"
    desktop_dest.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix="atlas-web-copy-", dir=desktop_dest))
    try:
        staged_web = scratch / "dist"
        shutil.copytree(source_root / "desktop" / "web" / "dist", staged_web)
        _replace_tree(staged_web, desktop_dest / "web" / "dist")

        canvas_dest = desktop_dest / "out" / "canvas" / "runtime.js"
        canvas_dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_root / "desktop" / "out" / "canvas" / "runtime.js", canvas_dest)
        return True
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def _find_or_install_bun(code_root: Path, bun_dir: Path | None) -> str | None:
    if bun_dir is not None:
        candidate = bun_dir / ("bun.exe" if os.name == "nt" else "bun")
        if candidate.is_file():
            return str(candidate)
    if found := shutil.which("bun"):
        return found
    installer = code_root / "scripts" / "install-bun.mjs"
    node = shutil.which("node")
    if node and installer.is_file() and bun_dir is not None:
        bun_dir.mkdir(parents=True, exist_ok=True)
        res = subprocess.run([node, str(installer), str(bun_dir)], check=False)
        candidate = bun_dir / ("bun.exe" if os.name == "nt" else "bun")
        if res.returncode == 0 and candidate.is_file():
            return str(candidate)
    return None


def build_locally(code_root: Path, *, bun_dir: Path | None = None) -> bool:
    """Build `desktop/web/dist` and `desktop/out/canvas/runtime.js` locally using Bun."""
    desktop_dir = code_root / "desktop"
    if not (desktop_dir / "package.json").is_file():
        return False
    bun = _find_or_install_bun(code_root, bun_dir)
    if bun is None:
        return False
    for args in (
        [bun, "install", "--frozen-lockfile", "--ignore-scripts"],
        [bun, "run", "web:build"],
        [bun, "run", "canvas:build"],
    ):
        if subprocess.run(args, cwd=desktop_dir, check=False).returncode != 0:
            return False
    return bundle_present(code_root)


def ensure_web_bundle(
    code_root: Path,
    *,
    bundle_file: Path | None = None,
    source_dir: Path | None = None,
    feed_url: str | None = None,
    keys_file: Path | None = None,
    allow_build: bool = False,
    bun_dir: Path | None = None,
) -> str:
    """Ensure `desktop/web/dist` and `desktop/out/canvas/runtime.js` exist under `code_root`."""
    if bundle_present(code_root):
        return "present"
    if bundle_file is not None and install_from_archive(bundle_file, code_root):
        return "archive"
    if source_dir is not None and source_dir.is_dir() and copy_prebuilt(source_dir, code_root):
        return "copied"
    effective_feed = DEFAULT_FEED if feed_url is None else feed_url.strip()
    if effective_feed and effective_feed.lower() != "none":
        key_path = keys_file or (code_root / "desktop" / "build" / "linux-update-keys.pem")
        if key_path.is_file():
            keys_pem = key_path.read_text(encoding="utf-8")
            if install_from_feed(code_root, feed_url=effective_feed, keys_pem=keys_pem):
                return "feed"
    if allow_build and build_locally(code_root, bun_dir=bun_dir):
        return "built"
    return "unavailable"


def sign_manifest(manifest_path: Path, *, signing_key_pem: str, keys_file: Path) -> Path:
    """Sign `latest-web.yml` with Ed25519 and verify against `keys_file` before returning `.sig`."""
    payload = manifest_path.read_bytes()
    signature = _sign_ed25519(payload, signing_key_pem)
    keys_pem = keys_file.read_text(encoding="utf-8")
    if not _verify_ed25519(payload, signature, keys_pem):
        raise WebBundleError(
            f"Generated signature for {manifest_path} does not match any public key in {keys_file}."
        )
    sig_path = manifest_path.with_name(manifest_path.name + ".sig")
    sig_path.write_text(signature + "\n", encoding="utf-8")
    return sig_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--code", type=Path, help="Atlas checkout or install code")
    parser.add_argument("--pack", type=Path, help="pack web UI and Canvas runtime into this folder")
    parser.add_argument("--sign-manifest", type=Path, help="sign an existing latest-web.yml")
    parser.add_argument("--version", default="0.0.0", help="bundle version when using --pack")
    parser.add_argument("--commit", default="", help="commit SHA stamp when using --pack")
    parser.add_argument("--sign-env", default="", help="env var holding Ed25519 private key PEM")
    parser.add_argument("--bundle", type=Path, help="install from a local .tar.gz bundle")
    parser.add_argument("--from-source", type=Path, help="copy pre-built assets from local source")
    parser.add_argument("--feed", default=None, help="signed web bundle feed URL, or 'none'")
    parser.add_argument("--keys", type=Path, help="path to Ed25519 public keys PEM")
    parser.add_argument("--build", action="store_true", help="fall back to building with Bun")
    parser.add_argument("--bun-dir", type=Path, help="folder to cache pinned Bun if building")
    args = parser.parse_args(argv)

    try:
        if args.sign_manifest is not None:
            signing_pem = os.environ.get(args.sign_env, "").strip() if args.sign_env else ""
            if not signing_pem:
                raise WebBundleError(f"Signing key env var {args.sign_env!r} is empty.")
            keys_file = args.keys or (
                Path(__file__).resolve().parent.parent / "desktop/build/linux-update-keys.pem"
            )
            sig = sign_manifest(
                args.sign_manifest, signing_key_pem=signing_pem, keys_file=keys_file
            )
            print(f"signed {sig}")
            return 0

        if args.code is None:
            parser.error("--code is required unless --sign-manifest is used")

        if args.pack is not None:
            signing_pem = os.environ.get(args.sign_env, "").strip() if args.sign_env else None
            archive, manifest, sig = pack_bundle(
                args.code,
                args.pack,
                version=args.version,
                commit=args.commit,
                signing_key_pem=signing_pem or None,
            )
            print(f"packed {archive} ({manifest}{f', {sig}' if sig else ''})")
            return 0

        env_bundle = os.environ.get("ATLAS_WEB_BUNDLE_FILE", "").strip()
        bundle_file = args.bundle or (Path(env_bundle) if env_bundle else None)
        feed_url = args.feed if args.feed is not None else os.environ.get("ATLAS_WEB_BUNDLE_FEED")
        allow_build = args.build or os.environ.get("ATLAS_WEB_BUILD", "").strip() in ("1", "true")
        status = ensure_web_bundle(
            args.code,
            bundle_file=bundle_file,
            source_dir=args.from_source,
            feed_url=feed_url,
            keys_file=args.keys,
            allow_build=allow_build,
            bun_dir=args.bun_dir,
        )
        print(status)
        return 0 if status != "unavailable" else 1
    except WebBundleError as exc:
        print(f"install_web_bundle: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
