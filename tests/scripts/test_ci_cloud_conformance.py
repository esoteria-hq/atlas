"""The CI cloud conformance jobs cover the whole standalone suite with no overlap."""

import os
import shlex
import subprocess
from collections import Counter
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
CONFORMANCE = "infra/cloud-computer/conformance/in-docker.sh"


def conformance_commands(command: str, bin_dir: Path) -> list[str]:
    result = subprocess.run(
        ["bash", *shlex.split(command)],
        cwd=ROOT,
        env=os.environ | {"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"},
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.splitlines()


def test_ci_runs_each_cloud_conformance_script_once(tmp_path: Path) -> None:
    docker = tmp_path / "docker"
    docker.write_text(
        "#!/usr/bin/env python3\n"
        "import sys\n"
        "from pathlib import Path\n"
        "args = sys.argv[1:]\n"
        "if args[:2] == ['exec', '-i']:\n"
        "    sys.stdin.buffer.read()\n"
        "elif args[:1] == ['exec']:\n"
        "    if args[2:] == ['systemctl', 'is-system-running']:\n"
        "        print('running')\n"
        "    if args[2:] == ['uname', '-m']:\n"
        "        print('x86_64')\n"
        "    for index, arg in enumerate(args):\n"
        "        if arg.startswith('/src/infra/cloud-computer/conformance/'):\n"
        "            options = [a for a in args[index + 1:] if not a.startswith('--key=')]\n"
        "            print(Path(arg).name, *options)\n"
    )
    docker.chmod(0o755)
    jobs = yaml.safe_load((ROOT / ".github/workflows/cloud-computer.yml").read_text())["jobs"]

    full = conformance_commands(CONFORMANCE, tmp_path)
    core = conformance_commands(jobs["conformance-core"]["steps"][-1]["run"], tmp_path)
    lifecycle = conformance_commands(jobs["conformance-lifecycle"]["steps"][-1]["run"], tmp_path)
    coding = conformance_commands(jobs["coding-conformance"]["steps"][-1]["run"], tmp_path)

    assert coding == ["coding_job.py --agent all"]
    assert "coding_job.py" in full
    assert not (set(core) & set(lifecycle))
    assert Counter(core + lifecycle + ["coding_job.py"]) == Counter(full)
