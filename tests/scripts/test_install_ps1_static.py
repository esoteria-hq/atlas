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


def test_dockerfile_ships_brand_font_canvas_runtime_playwright_and_port_healthcheck() -> None:
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "desktop/brand-font.ts" in dockerfile
    assert "bun run canvas:build" in dockerfile
    assert "/opt/atlas/desktop/out/canvas/runtime.js" in dockerfile
    assert "--with-playwright" in dockerfile
    assert "${ENGINE_PORT:-8700}" in dockerfile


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


def test_windows_installer_supports_prewarm_and_update_flags() -> None:
    main = (PARTS_DIR / "main.ps1").read_text(encoding="ascii")

    assert '"prewarm"' in main
    assert '"update"' in main
    assert "$script:Prewarm" in main
    assert "$script:Update" in main
    assert "-Prewarm" in main
    assert "-Update" in main
    assert "^[0-9a-f]{40}\\z" in main
    assert "Invoke-Prewarm" in main


def test_windows_installer_prewarm_lock_is_separate_and_preempted_by_take_lock() -> None:
    system = (PARTS_DIR / "system.ps1").read_text(encoding="ascii")
    main = (PARTS_DIR / "main.ps1").read_text(encoding="ascii")

    assert "function Take-PrewarmLock" in system
    assert "function Release-PrewarmLock" in system
    assert "function Stop-Prewarm" in system
    assert "function Get-LockPid" in system
    assert "Start-Sleep -Milliseconds 100" in system
    assert ".prewarm.lock" in system
    assert ".prewarm" in system
    assert 'Invoke-Program "taskkill.exe" @("/T", "/F", "/PID"' in system
    assert r"code\.git\index.lock" in system
    take_lock_start = system.index("function Take-Lock")
    take_lock_end = system.index("function Release-Lock")
    take_lock_body = system[take_lock_start:take_lock_end]
    assert take_lock_body.index("\\.lock") < take_lock_body.index("Stop-Prewarm")
    prewarm_lock_start = system.index("function Take-PrewarmLock")
    prewarm_lock_end = system.index("function Release-PrewarmLock")
    prewarm_lock_body = system[prewarm_lock_start:prewarm_lock_end]
    assert prewarm_lock_body.count("Test-InstallLockActive") == 2
    assert "Release-PrewarmLock" in prewarm_lock_body
    assert "Release-PrewarmLock" in main


def test_windows_installer_decouples_chrome_task_deterministic_xml_and_fast_polling() -> None:
    tasks = (PARTS_DIR / "tasks.ps1").read_text(encoding="ascii")
    chrome = (PARTS_DIR / "chrome.ps1").read_text(encoding="ascii")

    assert r"cloud_computer\.venv\Scripts\pythonw.exe" in tasks
    assert "<StartBoundary>2026-01-01T00:00:00</StartBoundary>" in tasks
    assert "<Interval>PT1M</Interval>" in tasks
    assert "Get-Date" not in tasks
    assert "function Get-TaskXml" in tasks
    assert "function Test-TaskXmlUnchanged" in tasks
    assert '"/Change", "/TN", $name, "/ENABLE"' in tasks
    assert "function Stop-EngineTask" in tasks
    assert "function Get-EngineProcesses" in tasks
    assert r'"$($script:Code)\.venv\"' in tasks
    engine_procs = tasks[
        tasks.index("function Get-EngineProcesses") : tasks.index("function Stop-EngineTask")
    ]
    assert "Get-CimInstance Win32_Process" in engine_procs
    assert "$_.ProcessId -eq $PID" in engine_procs
    assert '"cloud_computer"' in engine_procs
    assert '"atlas-chrome"' in engine_procs
    wait_engine = tasks[
        tasks.index("function Wait-EngineStopped") : tasks.index("function Stop-Tasks")
    ]
    assert "$process.ProcessId" in wait_engine
    assert "$process.ExecutablePath" in wait_engine
    assert "Start-Sleep -Milliseconds 150" in tasks
    assert "Start-Sleep -Milliseconds 150" in chrome
    assert "Start-Sleep 1" not in tasks
    assert "Start-Sleep 1" not in chrome


def test_windows_installer_uses_bundled_mingit_for_incremental_updates_and_prewarm() -> None:
    code = (PARTS_DIR / "code.ps1").read_text(encoding="ascii")
    main = (PARTS_DIR / "main.ps1").read_text(encoding="ascii")

    assert "function Get-BundledGit" in code
    assert r"git\$GitVersion\cmd\git.exe" in code
    assert '"-c", "core.hooksPath=/dev/null"' in code
    assert "function Initialize-CodeGitHead" in code
    assert '"reset", "--mixed", "-q"' in code
    assert '"init", "-q"' in code
    assert '"cat-file", "-e"' in code
    assert "^{commit}" in code
    assert '"fetch", "--depth", "1", "origin"' in code
    assert '"checkout", "-q", "--force", "--detach"' in code
    assert '"--offline"' in code
    assert "function Invoke-Prewarm" in main
    assert "function Invoke-PrewarmProject" in main
    prewarm_body = main[
        main.index("function Invoke-Prewarm {") : main.index("function Restore-PreviousVersion")
    ]
    assert "Stop-Install 1" in prewarm_body
    assert '"cloud_computer"' in prewarm_body
    assert ".atlas-install" in main
    assert ".prewarmed" in main
    assert r".prewarm\$PID" in main
    assert "--no-install-project" in main
    assert "UV_PROJECT_ENVIRONMENT" in code


def test_windows_installer_smart_skips_and_phase2_rollback() -> None:
    code = (PARTS_DIR / "code.ps1").read_text(encoding="ascii")
    chrome = (PARTS_DIR / "chrome.ps1").read_text(encoding="ascii")
    profile = (PARTS_DIR / "profile.ps1").read_text(encoding="ascii")
    main = (PARTS_DIR / "main.ps1").read_text(encoding="ascii")

    assert "function Test-CanSkipChrome" in chrome
    assert '"diff", "--quiet"' in chrome
    assert '"cloud_computer"' in chrome
    assert '"scripts/install-windows/chrome.ps1"' in chrome
    assert "config.yaml" in chrome
    assert "atlas_chrome:" in chrome
    assert "Test-TaskXmlUnchanged" in chrome
    update_fn = code[code.index("function Update-CodeWithGit") :]
    assert update_fn.index("Test-CanSkipChrome") < update_fn.index("Stop-EngineTask")
    assert "if (-not $script:SkipChrome) { Start-AtlasChrome }" in main
    get_chrome = chrome[
        chrome.index("function Get-Chrome") : chrome.index("function Get-ChromeForTesting")
    ]
    assert "Get-ChromeAt" in get_chrome
    assert '"ours"' in get_chrome
    assert "Test-SamePath" in get_chrome
    set_up = profile[
        profile.index("function Set-UpProfile") : profile.index("function New-VaultKey")
    ]
    assert "$script:Update" in set_up
    assert "Seal-PrivatePath" in set_up
    assert "if (-not $script:Update) { Show-NextSteps }" in main
    assert "function Restore-PreviousVersion" in main
    rollback = main[
        main.index("function Restore-PreviousVersion") : main.index("function Install-Atlas")
    ]
    assert rollback.index("Stop-EngineTask") < rollback.index(
        '"checkout", "-q", "--force", "--detach", $script:PrevHead'
    )
    assert '"--offline"' in rollback
    assert "Start-Engine" in rollback
    assert "$script:EndCode = $savedCode" in rollback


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


def test_initialize_code_git_head_refreshes_existing_git_after_mirror() -> None:
    import re

    src = (PARTS_DIR / "code.ps1").read_text(encoding="utf-8")
    match = re.search(
        r"function Initialize-CodeGitHead\b.*?\n\}",
        src,
        re.DOTALL,
    )
    assert match is not None
    body = match.group(0)
    assert "rev-parse" not in body, (
        "Initialize-CodeGitHead must not skip refreshing an existing .git"
    )
    assert "Fetch-CodeCommit" in body
    assert '"reset", "--mixed"' in body
    assert 'Remove-Folder "$Code\\.git"' in body
