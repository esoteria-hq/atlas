"""Unit checks for the systemd-free smolvm supervisor and provision.sh syntax."""

import importlib.util
import subprocess
import sys
from collections.abc import Callable
from typing import cast

from atlas import paths

ENTRYPOINT = paths.checkout() / "infra" / "cloud-computer" / "smolvm" / "entrypoint.py"
PROVISION = paths.checkout() / "infra" / "cloud-computer" / "provision.sh"


def _load_gateway_parser() -> Callable[[str], str]:
    spec = importlib.util.spec_from_file_location("atlas_smolvm_entrypoint", ENTRYPOINT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        sys.modules.pop(spec.name, None)
    return cast("Callable[[str], str]", module.parse_default_gateway)


def test_parse_default_gateway_extracts_via_address() -> None:
    parse = _load_gateway_parser()
    assert parse("default via 100.96.0.1 dev eth0") == "100.96.0.1"
    assert parse("default via 10.0.2.2 dev eth0 proto static") == "10.0.2.2"
    assert parse("") == "100.96.0.1"


def test_provision_script_passes_bash_syntax_check() -> None:
    result = subprocess.run(
        ["bash", "-n", str(PROVISION)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
