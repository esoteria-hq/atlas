"""scripts/install.sh --listen: the engine on every address, reached by the Atlas app on another
computer through the printed connect code."""

import plistlib
import shlex
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.scripts.install_harness import MAC_LABEL, Computer, computer, unit_lines

CODE = "atlas1_secret-for-http://192.168.1.20:8700"


def settings(machine: Computer) -> list[str]:
    return (machine.install_dir / "settings").read_text().splitlines()


def files_holding(machine: Computer, words: str) -> list[Path]:
    return [
        path
        for path in machine.home.rglob("*")
        if path.is_file() and not path.is_symlink() and words.encode() in path.read_bytes()
    ]


def linux_engine_host(linux: Computer) -> str:
    command = shlex.split(unit_lines(linux)["ExecStart"][0])
    return command[command.index("--host") + 1]


def test_listen_serves_on_every_address_and_prints_the_connect_code(tmp_path: Path) -> None:
    linux = computer(tmp_path)

    installed = linux.install("--from", str(linux.source), "--listen", "192.168.1.20")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert linux_engine_host(linux) == "0.0.0.0"
    assert "listen=192.168.1.20" in settings(linux)
    assert (
        f"atlas connect --address http://192.168.1.20:8700 ATLAS_HOME={linux.atlas_home}"
        in linux.log()
    )
    assert CODE in installed.stdout.splitlines()
    assert "The engine answers on 192.168.1.20:8700, and on this computer at 127.0.0.1:8700." in (
        installed.stdout
    )
    assert '"server_url": "http://127.0.0.1:8700"' in (linux.atlas_home / "client.json").read_text()
    assert files_holding(linux, CODE) == []


def test_a_rerun_keeps_listening_and_no_listen_goes_back_to_this_computer_only(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    assert (
        linux.install("--from", str(linux.source), "--listen", "atlas-box.tail1.ts.net").returncode
        == 0
    )

    again = linux.install()

    assert again.returncode == 0, again.stdout + again.stderr
    assert linux_engine_host(linux) == "0.0.0.0"
    assert "atlas1_secret-for-http://atlas-box.tail1.ts.net:8700" in again.stdout

    back = linux.install("--no-listen")

    assert back.returncode == 0, back.stdout + back.stderr
    assert linux_engine_host(linux) == "127.0.0.1"
    assert not any(line.startswith("listen=") and line != "listen=" for line in settings(linux))
    assert "atlas1_" not in back.stdout


def test_without_listen_the_engine_stays_on_this_computer_and_no_code_is_made(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)

    installed = linux.install("--from", str(linux.source))

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert linux_engine_host(linux) == "127.0.0.1"
    assert not any(line.startswith("atlas connect") for line in linux.log())


def test_the_mac_launch_agent_listens_on_every_address(tmp_path: Path) -> None:
    mac = computer(tmp_path, "Darwin")

    installed = mac.install("--from", str(mac.source), "--no-app", "--listen", "192.168.1.20")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    plist = mac.home / "Library" / "LaunchAgents" / f"{MAC_LABEL}.plist"
    arguments = plistlib.loads(plist.read_bytes())["ProgramArguments"]
    assert arguments[-6:] == [str(mac.atlas), "serve", "--host", "0.0.0.0", "--port", "8700"]
    assert CODE in installed.stdout.splitlines()


@pytest.fixture
def no_systemd(tmp_path: Path) -> Iterator[Computer]:
    machine = computer(tmp_path)
    machine.env["NO_SYSTEMD"] = "1"
    yield machine
    machine.stop_what_it_started()


def test_without_systemd_the_engine_it_starts_listens_on_every_address(
    no_systemd: Computer,
) -> None:
    installed = no_systemd.install(
        "--from", str(no_systemd.source), "--no-browser", "--listen", "192.168.1.20"
    )

    assert installed.returncode == 0, installed.stdout + installed.stderr
    engine = (no_systemd.install_dir / "services" / "engine").read_text()
    assert "serve --host 0.0.0.0 --port 8700" in engine


def test_with_machine_it_names_the_command_and_prints_no_code(tmp_path: Path) -> None:
    linux = computer(tmp_path)

    installed = linux.install("--from", str(linux.source), "--machine", "--listen", "192.168.1.20")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert "atlas1_" not in installed.stdout
    assert any(
        line.startswith("next\t") and "atlas connect --address http://192.168.1.20:8700" in line
        for line in installed.stdout.splitlines()
    ), installed.stdout
    assert installed.stdout.splitlines()[-1] == "done\thttp://127.0.0.1:8700"


def test_where_the_app_here_uses_no_atlas_here_it_says_how_to_get_the_code_later(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    linux.env["NO_CONNECT_CODE"] = "1"

    installed = linux.install("--from", str(linux.source), "--listen", "192.168.1.20")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert "atlas connect --address http://192.168.1.20:8700" in installed.stdout


@pytest.mark.parametrize(
    "address", ["http://192.168.1.20", "192.168.1.20:8700", "box/atlas", "a box", "it's", "-x", ""]
)
def test_an_address_that_isnt_a_host_is_refused(tmp_path: Path, address: str) -> None:
    linux = computer(tmp_path)

    refused = linux.install("--from", str(linux.source), "--listen", address)

    assert refused.returncode == 2
    assert "--listen" in refused.stderr
    assert linux.log() == []


def test_headless_linux_listen_skips_appimage_and_enables_linger(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    linux.env.pop("DISPLAY", None)
    linux.env.pop("WAYLAND_DISPLAY", None)
    fakes = Path(linux.env["FAKES"])
    loginctl = fakes / "loginctl"
    loginctl.write_text('#!/bin/sh\necho "loginctl $*" >> "$LOG"\n')
    loginctl.chmod(0o755)
    # Remove openssl from PATH to verify headless --listen does not require it.
    no_openssl = tmp_path / "no-openssl-path"
    no_openssl.mkdir()
    for name in (
        "git",
        "curl",
        "tar",
        "bash",
        "sh",
        "sed",
        "tr",
        "head",
        "tail",
        "grep",
        "id",
        "mkdir",
        "rm",
        "mv",
        "cp",
        "cat",
        "chmod",
        "ln",
        "dirname",
        "basename",
        "mktemp",
        "touch",
        "sleep",
        "date",
        "sha256sum",
        "env",
        "readlink",
        "uname",
        "awk",
        "sort",
        "wc",
        "cut",
        "kill",
        "ps",
    ):
        for parent in (Path("/usr/bin"), Path("/bin")):
            target = parent / name
            if target.exists():
                (no_openssl / name).symlink_to(target)
                break

    installed = linux.install(
        "--from",
        str(linux.source),
        "--listen",
        "192.168.1.20",
        "--no-browser",
        path=f"{fakes}:{no_openssl}",
    )

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert not any("latest-linux.yml" in line for line in linux.log())
    assert any(line.startswith("loginctl enable-linger ") for line in linux.log())


def test_mac_headless_ssh_falls_back_to_user_launchd_domain(tmp_path: Path) -> None:
    mac = computer(tmp_path, "Darwin")
    fakes = Path(mac.env["FAKES"])
    launchctl = fakes / "launchctl"
    launchctl.write_text(
        "#!/bin/sh\n"
        'echo "launchctl $*" >> "$LOG"\n'
        'if [ "$1" = print ]; then exit 113; fi\n'
        'if [ "$1" = bootstrap ] && [ "${2#gui/}" != "$2" ]; then\n'
        '  echo "Bootstrap failed: 5: Input/output error" >&2\n'
        "  exit 5\n"
        "fi\n"
        "exit 0\n"
    )
    launchctl.chmod(0o755)

    installed = mac.install("--from", str(mac.source), "--no-app", "--no-browser")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert any(
        line.startswith("launchctl bootstrap user/") and f"{MAC_LABEL}.plist" in line
        for line in mac.log()
    ), mac.log()


def test_port_above_65535_is_refused_and_ssh_linux_skips_appimage(tmp_path: Path) -> None:
    linux = computer(tmp_path, "Linux")
    bad = linux.install("--from", str(linux.source), "--port", "70000", "--no-app", "--no-browser")
    assert bad.returncode == 2
    assert "65535" in bad.stderr

    linux.env.pop("DISPLAY", None)
    linux.env.pop("WAYLAND_DISPLAY", None)
    linux.env["SSH_CONNECTION"] = "10.0.0.2 51234 10.0.0.1 22"
    installed = linux.install("--from", str(linux.source), "--no-browser")
    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert not any("latest-linux.yml" in line for line in linux.log())
    assert "enable-linger" in installed.stdout
