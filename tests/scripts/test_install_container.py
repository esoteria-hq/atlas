"""In a Docker or Podman container, a Chrome's sandbox starts or not by the container's settings,
whatever its host's AppArmor says: scripts/install.sh tries the Chrome it would anywhere, and when
the sandbox stops it, says to give the container the settings that let it start, never to install
another Chrome. The test computer is install_harness.py's, with Docker's mark."""

from pathlib import Path

import pytest

from tests.scripts.install_harness import (
    CHROME_FOR_TESTING,
    Computer,
    a_program,
    computer,
)

CONTAINER_WORDS = (
    "Atlas can't browse the web yet: this container stops Chrome from using its sandbox, and"
    " Atlas never browses without one. Give the container --cap-add=SYS_ADMIN (or --security-opt"
    " seccomp=unconfined) when you start it, then run this again."
)
# Google Chrome's own line in a Docker container with its default settings (measured 2026-12-03).
SETUID_SANDBOX_FAILED = (
    "[263:263:1203/123459.334513:FATAL:content/browser/zygote_host/zygote_host_impl_linux.cc:242]"
    " Zygote process exited prematurely with exit code 82 (setuid sandbox: failed to move to new"
    " namespaces)"
)
# Debian's Chromium 156 there: an ERROR line, not a FATAL one, and exit 1 (measured 2026-12-03).
DEBIAN_CHROMIUM_NO_SANDBOX = (
    "[183:183:1203/192014.747144:ERROR:content/browser/zygote_host/zygote_host_impl_linux.cc:130]"
    " No usable sandbox! If this is a Debian system, please install the chromium-sandbox package to"
    " solve this problem. If you want to live dangerously and need an immediate workaround, you can"
    " try using --no-sandbox."
)


@pytest.fixture
def docker(tmp_path: Path) -> Computer:
    """A Linux computer in a Docker container on a host whose AppArmor restricts user namespaces."""
    linux = computer(tmp_path)
    (linux.system_root / ".dockerenv").touch()
    linux.env["USERNS_RESTRICTED"] = "1"
    return linux


def downloaded_chrome(linux: Computer) -> bool:
    return f"download {CHROME_FOR_TESTING}" in linux.log()


def test_google_chrome_its_container_stops_gets_the_containers_words_and_no_download(
    docker: Computer,
) -> None:
    a_program(docker, "google-chrome", f"echo '{SETUID_SANDBOX_FAILED}' >&2\nexit 134\n")

    installed = docker.install("--from", str(docker.source), "--no-app", "--machine")

    assert installed.returncode == 10, installed.stdout + installed.stderr
    assert installed.stdout.splitlines()[-1] == f"failed\t10\t{CONTAINER_WORDS}"
    assert "AppArmor" not in installed.stdout and "apt install" not in installed.stdout
    assert not downloaded_chrome(docker)
    assert "systemctl --user restart atlas.service" in docker.log()


def test_in_a_container_atlas_keeps_why_and_what_to_do_for_the_app(docker: Computer) -> None:
    a_program(docker, "google-chrome", f"echo '{SETUID_SANDBOX_FAILED}' >&2\nexit 134\n")

    assert docker.install("--from", str(docker.source), "--no-app").returncode == 10

    assert (
        "atlas chrome cant-start --why its container stops Chrome's sandbox --fix Give Atlas's"
        " container --cap-add=SYS_ADMIN (or --security-opt seccomp=unconfined) when you start it,"
        f" then run Atlas's install command again. --run  ATLAS_HOME={docker.atlas_home}"
    ) in docker.log()


def test_in_a_container_google_chrome_that_starts_is_used_whatever_the_hosts_apparmor(
    docker: Computer,
) -> None:
    installed = docker.install("--from", str(docker.source), "--no-app", "--machine")

    assert installed.returncode == 0, installed.stdout + installed.stderr


def test_in_a_container_with_no_chrome_chrome_for_testing_is_fetched_despite_the_hosts_apparmor(
    docker: Computer,
) -> None:
    (Path(docker.env["FAKES"]) / "google-chrome").unlink()

    installed = docker.install("--from", str(docker.source), "--no-app", "--machine")

    assert downloaded_chrome(docker)
    assert installed.returncode == 10, installed.stdout + installed.stderr
    assert "AppArmor" not in installed.stdout


def test_in_a_container_chrome_for_testing_its_sandbox_stops_gets_the_containers_words(
    docker: Computer,
) -> None:
    (Path(docker.env["FAKES"]) / "google-chrome").unlink()
    fetched = docker.install_dir / "chrome" / "158.0.8127.88" / "chrome-linux64" / "chrome"
    fetched.parent.mkdir(parents=True)
    fetched.write_text(
        "#!/bin/bash\necho '[9:9:1201/000000.000000:FATAL:zygote_host_impl_linux.cc(132)] No"
        " usable sandbox! If you want to live dangerously, you can try using --no-sandbox.' >&2\n"
        "exit 134\n"
    )
    fetched.chmod(0o755)

    installed = docker.install("--from", str(docker.source), "--no-app", "--machine")

    assert installed.returncode == 10, installed.stdout + installed.stderr
    assert installed.stdout.splitlines()[-1] == f"failed\t10\t{CONTAINER_WORDS}"


def test_in_a_terminal_the_container_gets_its_words_once(docker: Computer) -> None:
    a_program(docker, "google-chrome", f"echo '{SETUID_SANDBOX_FAILED}' >&2\nexit 134\n")

    installed = docker.install("--from", str(docker.source), "--no-app")

    assert installed.returncode == 10, installed.stdout + installed.stderr
    shown = [line.strip() for line in installed.stdout.splitlines()]
    assert shown.count(CONTAINER_WORDS) == 1
    assert "Then run this again, and Atlas uses it." not in shown


def test_debians_chromium_its_container_stops_gets_the_containers_words_and_no_download(
    docker: Computer,
) -> None:
    (Path(docker.env["FAKES"]) / "google-chrome").unlink()
    a_program(docker, "chromium", f"echo '{DEBIAN_CHROMIUM_NO_SANDBOX}' >&2\nexit 1\n")

    installed = docker.install("--from", str(docker.source), "--no-app", "--machine")

    assert installed.returncode == 10, installed.stdout + installed.stderr
    assert installed.stdout.splitlines()[-1] == f"failed\t10\t{CONTAINER_WORDS}"
    assert not downloaded_chrome(docker)
