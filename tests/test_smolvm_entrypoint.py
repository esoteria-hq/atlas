"""Unit checks for the systemd-free smolvm supervisor and provision.sh syntax."""

import importlib.util
import subprocess
import sys
from pathlib import Path
from types import ModuleType

from atlas import paths

ENTRYPOINT = paths.checkout() / "infra" / "cloud-computer" / "smolvm" / "entrypoint.py"
PROVISION = paths.checkout() / "infra" / "cloud-computer" / "provision.sh"


def _load_entrypoint() -> ModuleType:
    spec = importlib.util.spec_from_file_location("atlas_smolvm_entrypoint", ENTRYPOINT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        sys.modules.pop(spec.name, None)
    return module


def test_parse_default_gateway_extracts_via_address() -> None:
    mod = _load_entrypoint()
    assert mod.parse_default_gateway("default via 100.96.0.1 dev eth0") == "100.96.0.1"
    assert mod.parse_default_gateway("default via 10.0.2.2 dev eth0 proto static") == "10.0.2.2"
    assert mod.parse_default_gateway("") == "100.96.0.1"


def test_restart_backoff_is_bounded() -> None:
    mod = _load_entrypoint()
    assert mod.restart_backoff_s(1) == 0.2
    assert mod.restart_backoff_s(2) == 0.5
    assert mod.restart_backoff_s(3) == 1.0
    assert mod.restart_backoff_s(10) == 2.0


def test_cleanup_xvnc_stale_files_unlinks_locks_and_sockets(tmp_path: Path) -> None:
    mod = _load_entrypoint()
    screen_sock = tmp_path / "screen.sock"
    x11_dir = tmp_path / ".X11-unix"
    x11_dir.mkdir()
    x1_lock = tmp_path / ".X1-lock"
    x1_sock = x11_dir / "X1"
    for p in (screen_sock, x1_lock, x1_sock):
        p.write_text("stale", encoding="utf-8")

    mod.cleanup_xvnc_stale_files(screen_sock, tmp_path)

    assert not screen_sock.exists()
    assert not x1_lock.exists()
    assert not x1_sock.exists()


def test_provision_script_passes_bash_syntax_check() -> None:
    result = subprocess.run(
        ["bash", "-n", str(PROVISION)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
