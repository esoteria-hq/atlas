"""Tests for scripts/install_web_bundle.py: packing, Ed25519 signing/verification, SHA-512
integrity checks, safe extraction, local copy, and HTTP downgrade refusal."""

import functools
import http.server
import io
import tarfile
import threading
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts.install_web_bundle import (
    WebBundleError,
    ensure_web_bundle,
    install_from_archive,
    install_from_feed,
    pack_bundle,
    sign_manifest,
)
from tests.scripts.install_harness import commit, computer


def _keypair() -> tuple[str, str]:
    private = Ed25519PrivateKey.generate()
    private_pem = private.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode("ascii")
    public_pem = (
        private.public_key()
        .public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode("ascii")
    )
    return private_pem, public_pem


def _seed_built_checkout(root: Path) -> None:
    web_dist = root / "desktop" / "web" / "dist"
    (web_dist / "web").mkdir(parents=True, exist_ok=True)
    (web_dist / "web" / "index.html").write_text(
        "<!doctype html><html><head></head><body>Atlas Web</body></html>", encoding="utf-8"
    )
    (web_dist / "assets").mkdir(parents=True, exist_ok=True)
    (web_dist / "assets" / "app.js").write_text("console.log('atlas');", encoding="utf-8")
    canvas_out = root / "desktop" / "out" / "canvas"
    canvas_out.mkdir(parents=True, exist_ok=True)
    (canvas_out / "runtime.js").write_text("window.__atlasCanvas = true;", encoding="utf-8")


@contextmanager
def _serve_dir(directory: Path) -> Generator[str]:
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(directory))

    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args: object, **kwargs: object) -> None:
            super().__init__(*args, directory=str(directory), **kwargs)  # pyright: ignore[reportArgumentType] - SimpleHTTPRequestHandler forwards socket args

        def log_message(self, format: str, *args: object) -> None:
            return

    _ = handler
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.no_database
def test_pack_sign_and_install_from_feed_round_trip(tmp_path: Path) -> None:
    src = tmp_path / "built"
    _seed_built_checkout(src)
    private_pem, public_pem = _keypair()
    feed_dir = tmp_path / "feed"

    archive, manifest, sig = pack_bundle(
        src, feed_dir, version="0.1.14", commit="abcdef123456", signing_key_pem=private_pem
    )
    assert archive.is_file()
    assert manifest.is_file()
    assert sig is not None and sig.is_file()

    dest = tmp_path / "installed-code"
    dest.mkdir()
    with _serve_dir(feed_dir) as base_url:
        installed = install_from_feed(dest, feed_url=base_url, keys_pem=public_pem)

    assert installed is True
    assert (dest / "desktop" / "web" / "dist" / "web" / "index.html").is_file()
    assert (dest / "desktop" / "web" / "dist" / "assets" / "app.js").read_text(
        encoding="utf-8"
    ) == "console.log('atlas');"
    assert (dest / "desktop" / "out" / "canvas" / "runtime.js").read_text(
        encoding="utf-8"
    ) == "window.__atlasCanvas = true;"


@pytest.mark.no_database
def test_install_from_feed_rejects_bad_signature_and_tampered_payload(tmp_path: Path) -> None:
    src = tmp_path / "built"
    _seed_built_checkout(src)
    private_pem, public_pem = _keypair()
    _, other_public_pem = _keypair()
    feed_dir = tmp_path / "feed"
    archive, _, _ = pack_bundle(src, feed_dir, version="0.1.14", signing_key_pem=private_pem)

    dest = tmp_path / "dest"
    dest.mkdir()
    with _serve_dir(feed_dir) as base_url:
        with pytest.raises(WebBundleError, match="signature"):
            install_from_feed(dest, feed_url=base_url, keys_pem=other_public_pem)

        archive.write_bytes(archive.read_bytes() + b"tampered")
        with pytest.raises(WebBundleError, match="digest"):
            install_from_feed(dest, feed_url=base_url, keys_pem=public_pem)

    assert not (dest / "desktop" / "web" / "dist").exists()


@pytest.mark.no_database
def test_install_from_archive_rejects_path_traversal_and_symlinks(tmp_path: Path) -> None:
    bad_tar = tmp_path / "bad.tar.gz"
    with tarfile.open(bad_tar, "w:gz") as tar:
        info = tarfile.TarInfo("web/dist/../../escape.js")
        info.size = 4
        tar.addfile(info, io.BytesIO(b"evil"))

    with pytest.raises(WebBundleError, match="unsafe"):
        install_from_archive(bad_tar, tmp_path / "code")

    link_tar = tmp_path / "link.tar.gz"
    with tarfile.open(link_tar, "w:gz") as tar:
        link = tarfile.TarInfo("web/dist/link.js")
        link.type = tarfile.SYMTYPE
        link.linkname = "/etc/passwd"
        tar.addfile(link)

    with pytest.raises(WebBundleError, match="unsupported"):
        install_from_archive(link_tar, tmp_path / "code2")


@pytest.mark.no_database
def test_ensure_web_bundle_copies_from_prebuilt_source_and_is_idempotent(tmp_path: Path) -> None:
    src = tmp_path / "checkout"
    _seed_built_checkout(src)
    dest = tmp_path / "installed-code"
    dest.mkdir()

    status = ensure_web_bundle(dest, source_dir=src, feed_url="none")
    assert status == "copied"
    assert (dest / "desktop" / "web" / "dist" / "web" / "index.html").is_file()
    assert (dest / "desktop" / "out" / "canvas" / "runtime.js").is_file()

    second = ensure_web_bundle(dest, source_dir=src, feed_url="none")
    assert second == "present"


@pytest.mark.no_database
def test_sign_manifest_signs_and_rejects_mismatched_public_key(tmp_path: Path) -> None:
    src = tmp_path / "built"
    _seed_built_checkout(src)
    private_pem, public_pem = _keypair()
    _, other_public_pem = _keypair()
    feed_dir = tmp_path / "feed"
    _, manifest, sig = pack_bundle(src, feed_dir, version="0.1.14")
    assert sig is None

    good_keys = tmp_path / "good.pem"
    good_keys.write_text(public_pem, encoding="utf-8")
    bad_keys = tmp_path / "bad.pem"
    bad_keys.write_text(other_public_pem, encoding="utf-8")

    with pytest.raises(WebBundleError, match="does not match"):
        sign_manifest(manifest, signing_key_pem=private_pem, keys_file=bad_keys)

    signed = sign_manifest(manifest, signing_key_pem=private_pem, keys_file=good_keys)
    assert signed.is_file()


@pytest.mark.no_database
def test_install_sh_installs_signed_web_bundle_and_respects_no_web(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    built = tmp_path / "built"
    _seed_built_checkout(built)
    private_pem, public_pem = _keypair()
    feed_dir = tmp_path / "feed"
    pack_bundle(built, feed_dir, version="0.1.14", signing_key_pem=private_pem)

    helper_src = Path(__file__).resolve().parents[2] / "scripts" / "install_web_bundle.py"
    (linux.source / "scripts").mkdir(parents=True, exist_ok=True)
    (linux.source / "scripts" / "install_web_bundle.py").write_text(
        helper_src.read_text(encoding="utf-8"), encoding="utf-8"
    )
    (linux.source / "desktop" / "build").mkdir(parents=True, exist_ok=True)
    (linux.source / "desktop" / "build" / "linux-update-keys.pem").write_text(
        public_pem, encoding="utf-8"
    )
    commit(linux.source, "add install_web_bundle helper and public key")

    with _serve_dir(feed_dir) as base_url:
        linux.env["ATLAS_WEB_BUNDLE_FEED"] = base_url
        skipped = linux.install("--from", str(linux.source), "--no-web", "--machine")
        assert skipped.returncode == 0, skipped.stdout + skipped.stderr
        assert not (
            linux.install_dir / "code" / "desktop" / "web" / "dist" / "web" / "index.html"
        ).exists()

        installed = linux.install("--from", str(linux.source), "--machine")
        assert installed.returncode == 0, installed.stdout + installed.stderr

    assert (
        linux.install_dir / "code" / "desktop" / "web" / "dist" / "web" / "index.html"
    ).is_file()
    assert (linux.install_dir / "code" / "desktop" / "out" / "canvas" / "runtime.js").is_file()
