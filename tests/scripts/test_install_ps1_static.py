"""Static contracts for scripts/install.ps1 and scripts/install-windows/*.ps1 that run on every
platform: ASCII-only for PowerShell 5.1, Canvas compiler installation, atlas.cmd shim with
PYTHONUTF8=1, and NTFS ACL sealing on ATLAS_HOME and keys.env."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INSTALL_PS1 = ROOT / "scripts" / "install.ps1"
PARTS_DIR = ROOT / "scripts" / "install-windows"


def test_install_canvas_compiler_verifies_sha512_and_extracts_packages(tmp_path: Path) -> None:
    import base64
    import hashlib
    import io
    import tarfile
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    import pytest

    from scripts import install_canvas_compiler

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as archive:
        payload = b'{"name":"typescript","version":"5.9.3"}\n'
        info = tarfile.TarInfo("package/package.json")
        info.size = len(payload)
        archive.addfile(info, io.BytesIO(payload))
    tgz = buf.getvalue()
    digest = "sha512-" + base64.b64encode(hashlib.sha512(tgz).digest()).decode("ascii")

    code = tmp_path / "repo"
    (code / "desktop").mkdir(parents=True)
    (code / "desktop" / "bun.lock").write_text(
        f'    "typescript": ["typescript@5.9.3", "", {{}}, "{digest}"],\n',
        encoding="utf-8",
    )

    served = {"bytes": tgz}

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(served["bytes"])

        def log_message(self, format: str, *args: object) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        registry = f"http://127.0.0.1:{port}"
        installed = install_canvas_compiler.install_packages(
            code, registry=registry, packages=("typescript",)
        )
        assert installed == ["typescript"]
        pkg_dir = code / "desktop" / "node_modules" / "typescript"
        assert (pkg_dir / "package.json").is_file()
        if hasattr(os, "geteuid"):
            assert pkg_dir.stat().st_mode & 0o555 == 0o555
        assert (
            install_canvas_compiler.install_packages(
                code, registry=registry, packages=("typescript",)
            )
            == []
        )

        # Tampered tarball is refused before touching node_modules.
        (code / "desktop" / "node_modules" / "typescript" / "package.json").write_text(
            '{"version":"0.0.0"}', encoding="utf-8"
        )
        served["bytes"] = b"tampered"
        with pytest.raises(ValueError, match="integrity mismatch"):
            install_canvas_compiler.install_packages(
                code, registry=registry, packages=("typescript",)
            )
    finally:
        server.shutdown()
        server.server_close()


def test_windows_installer_files_are_strictly_ascii() -> None:
    for path in [INSTALL_PS1, *sorted(PARTS_DIR.glob("*.ps1"))]:
        raw = path.read_bytes()
        non_ascii = [byte for byte in raw if byte >= 128]
        assert not non_ascii, f"{path.relative_to(ROOT)} contains non-ASCII bytes"


def test_windows_installer_installs_canvas_compiler_and_puts_atlas_on_path() -> None:
    code = (PARTS_DIR / "code.ps1").read_text(encoding="ascii")
    main = (PARTS_DIR / "main.ps1").read_text(encoding="ascii")

    assert "function Get-CanvasCompiler" in code
    for package in ("typescript", "@types/react", "csstype"):
        assert package in code, package
    assert "Get-CanvasCompiler" in main
    assert "function Install-Command" in code
    assert "atlas.cmd" in code
    assert "PYTHONUTF8=1" in code
    assert "Install-Command" in main
    assert "Uninstall-Command" in main


def test_windows_installer_passes_pythonutf8_and_seals_profile_with_icacls() -> None:
    profile = (PARTS_DIR / "profile.ps1").read_text(encoding="ascii")

    assert "PYTHONUTF8" in profile
    assert "icacls.exe" in profile
    assert "Seal-PrivatePath" in profile


def test_windows_installer_supports_at_boot_s4u_admin_helper() -> None:
    tasks = (PARTS_DIR / "tasks.ps1").read_text(encoding="ascii")
    main = (PARTS_DIR / "main.ps1").read_text(encoding="ascii")
    profile = (PARTS_DIR / "profile.ps1").read_text(encoding="ascii")

    assert "function Get-EngineRunnerArgs" in tasks
    assert "function Get-BootStartCommand" in tasks
    assert "function Get-BootStartRemoval" in tasks
    expected_boot = (
        'Get-BootStartTaskXml "engine" "Atlas engine (at boot)" '
        "$script:AtlasHome (Get-EngineRunnerArgs)"
    )
    assert expected_boot in tasks
    assert "<BootTrigger>" in tasks
    assert "<LogonType>S4U</LogonType>" in tasks
    assert '"atboot"' in main
    assert '"noatboot"' in main
    assert "at_boot" in profile
    assert "if ($script:Machine) { $script:SavedRef }" in profile
