"""browser-use writes nothing in the service user's home: its folders go elsewhere."""

import os
import subprocess
import sys
from pathlib import Path


def test_importing_the_service_writes_nothing_in_the_service_users_home(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    environment = {**os.environ, "HOME": str(home), "XDG_CONFIG_HOME": str(home / ".config")}
    environment.pop("BROWSER_USE_CONFIG_DIR", None)

    subprocess.run(
        [sys.executable, "-c", "import cloud_computer.app"],
        check=True,
        env=environment,
        cwd=Path(__file__).parent.parent,
    )

    assert list(home.rglob("*")) == []
