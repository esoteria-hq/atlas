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


def test_install_browser_script_runtime_verifies_sha512_and_extracts(tmp_path: Path) -> None:
    import base64
    import hashlib
    import io
    import json
    import tarfile
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    from scripts import install_canvas_compiler

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as archive:
        payload = b'{"name":"playwright-core","version":"1.58.2"}\n'
        info = tarfile.TarInfo("package/package.json")
        info.size = len(payload)
        archive.addfile(info, io.BytesIO(payload))
    tgz = buf.getvalue()
    digest = "sha512-" + base64.b64encode(hashlib.sha512(tgz).digest()).decode("ascii")

    code = tmp_path / "repo"
    (code / "cloud_computer" / "run_code").mkdir(parents=True)
    (code / "cloud_computer" / "run_code" / "package-lock.json").write_text(
        json.dumps(
            {
                "packages": {
                    "node_modules/playwright-core": {"version": "1.58.2", "integrity": digest}
                }
            }
        ),
        encoding="utf-8",
    )

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(tgz)

        def log_message(self, format: str, *args: object) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        registry = f"http://127.0.0.1:{port}"
        assert install_canvas_compiler.install_browser_script_runtime(code, registry=registry)
        pkg_dir = code / "cloud_computer" / "run_code" / "node_modules" / "playwright-core"
        assert (pkg_dir / "package.json").is_file()
        assert not install_canvas_compiler.install_browser_script_runtime(code, registry=registry)
    finally:
        server.shutdown()
        server.server_close()


def test_windows_installer_files_are_strictly_ascii() -> None:
    for path in [INSTALL_PS1, *sorted(PARTS_DIR.glob("*.ps1"))]:
        raw = path.read_bytes()
        non_ascii = [byte for byte in raw if byte >= 128]
        assert not non_ascii, f"{path.relative_to(ROOT)} contains non-ASCII bytes"


def test_windows_installer_files_avoid_ps7_only_syntax_and_bad_interpolation() -> None:
    import re

    ps_scopes = {"env", "script", "global", "local", "private", "using"}
    bad_scope_re = re.compile(r"(?<!`)\$([A-Za-z_][A-Za-z0-9_]*):(?=[A-Za-z_])")

    for path in [INSTALL_PS1, *sorted(PARTS_DIR.glob("*.ps1"))]:
        text = path.read_text(encoding="ascii")
        lines = text.splitlines()
        in_here_dq = False
        in_here_sq = False
        brace_depth = 0
        for lineno, line in enumerate(lines, 1):
            stripped = line.strip()
            if in_here_dq:
                if line.startswith('"@'):
                    in_here_dq = False
                continue
            if in_here_sq:
                if line.startswith("'@"):
                    in_here_sq = False
                continue
            if stripped.endswith('@"'):
                in_here_dq = True
                continue
            if stripped.endswith("@'"):
                in_here_sq = True
                continue
            if stripped.startswith("#"):
                continue

            code_only = re.sub(r"'([^']|'')*'", "''", line)
            code_only = re.sub(r'"([^"`]|`.)*"', '""', code_only)
            code_only = code_only.split("#", 1)[0]

            assert "&&" not in code_only, f"{path.name}:{lineno} uses PS7-only &&"
            assert "||" not in code_only, f"{path.name}:{lineno} uses PS7-only ||"
            assert "??" not in code_only, f"{path.name}:{lineno} uses PS7-only ??"
            brace_depth += code_only.count("{") - code_only.count("}")
            assert brace_depth >= 0, f"{path.name}:{lineno} has unmatched closing brace"

            # Inside double-quoted strings, $var:name fails in PS 5.1 unless var is a valid scope.
            for dq in re.finditer(r'"((?:[^"`]|`.)*)"', line):
                for match in bad_scope_re.finditer(dq.group(1)):
                    scope = match.group(1).lower()
                    assert scope in ps_scopes, (
                        f"{path.name}:{lineno} interpolates ${match.group(1)}: without $()"
                    )
        assert not in_here_dq and not in_here_sq, f"{path.name} has unclosed here-string"
        assert brace_depth == 0, f"{path.name} has unclosed braces ({brace_depth})"
