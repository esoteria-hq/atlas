"""Run the live model and a real cloud computer in a driver-owned disposable profile."""

import argparse
import fcntl
import hashlib
import json
import os
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from atlas import credential_logging, log_lines, paths
from atlas.api import engine_stop
from atlas.api.app import create_app
from atlas.integrations.cloud_computer import CloudComputer, save_cloud_computer
from atlas.integrations.machine_broker import MachineBroker


@contextmanager
def computer_ownership(key: str) -> Iterator[None]:
    """One live verification profile owns a computer; process exit releases ownership."""
    locks = Path(tempfile.gettempdir()) / f"atlas-verify-cloud-ownership-{os.getuid()}"
    locks.mkdir(mode=0o700, exist_ok=True)
    lock = locks / f"{hashlib.sha256(key.encode()).hexdigest()}.lock"
    descriptor = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "w") as owner:
        try:
            fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError(
                "This cloud computer is already owned by another verification run. "
                "Reuse that run or stop it before starting a new profile."
            ) from None
        yield


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--binding", type=Path, required=True)
    arguments = parser.parse_args()
    home = paths.atlas_home().resolve()
    root = Path(__file__).resolve().parents[3] / ".verify"
    if home.name != "home" or home.parent.parent != root:
        raise ValueError("Requires a driver-owned .verify/<run>/home profile")
    binding = json.loads(arguments.binding.read_text())
    with computer_ownership(binding["key"]):
        credential_logging.install()
        log_lines.configure(profile="cloud-verification")
        save_cloud_computer(binding["address"], binding["key"])
        computer = CloudComputer(
            binding["address"],
            binding["key"],
            waker=MachineBroker(Path(binding["broker_socket"])),
        )
        app = create_app(
            cloud_computer=computer,
            learn_your_voice=False,
            run_briefs=False,
            own_work={"page_changes"},
        )
        engine_stop.serve(
            app,
            lambda: app.state.yield_runs(),
            host="127.0.0.1",
            port=arguments.port,
            access_log=False,
        )


if __name__ == "__main__":
    main()
