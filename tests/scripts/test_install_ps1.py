"""scripts/install.ps1 installs, updates and removes a Self-hosted Atlas on a Windows PC with
install.sh's contract: its -Machine lines and exit codes, the files the app reads, the two tasks
that keep the engine and Atlas's Chrome running at sign-in, and exit 10 with the command that
fixes it; on a test PC of stand-ins (install_ps1_harness.py). Windows only (the windows-engine
workflow)."""

import ctypes
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ElementTree
import zipfile
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest
from pydantic import SecretStr

from atlas.store import model_keys
from atlas.store.db import connect
from tests.scripts.install_ps1_harness import (
    GIT_VERSION,
    PARTS,
    Computer,
    call,
    computer,
    lines,
    stand_in,
)
from tests.waits import HANG_GUARD

pytestmark = pytest.mark.skipif(
    sys.platform != "win32", reason="Windows PowerShell runs on Windows"
)

NO_NEW_KEY = (
    "{home} holds sign-ins or Vault items sealed with a Vault key this computer doesn't have, so"
    " no new key was made. Put your old key back: add the line ATLAS_VAULT_KEY=<your old key> to"
    " {keys} and run this again."
)
TASK = "{http://schemas.microsoft.com/windows/2004/02/mit/task}"
GOOGLE_CHROME_COMMAND = "winget install --exact --id Google.Chrome"
X64_PYTHON = "cpython-3.12-windows-x86_64-none"
ARM_NOTE = (
    "This PC has an ARM processor, so Atlas's engine runs as an x64 program, which Windows 11"
    " runs on ARM."
)


PACKAGES_STEP = "Installing Python and Atlas's packages (the first time takes a few minutes)"
WINDOWS_10_ON_ARM = (
    "Atlas needs Windows 11 on a PC with an ARM processor: its engine is an x64 program, which"
    " Windows 10 can't run on ARM. Update this PC to Windows 11, then run this again."
)


def on_windows_11() -> bool:
    """Windows 11 is build 22000 and later; Windows 10 and Server 2022 come before it."""
    assert sys.platform == "win32"
    return sys.getwindowsversion().build >= 22000


@pytest.fixture(scope="session")
def processor_fakes() -> None:
    """Skips a test that names the PC's processor in install.ps1's environment where Windows names
    it itself: on an ARM PC every program is told its own (seen on windows-11-arm, 2026-12-04)."""
    said = subprocess.run(
        ["powershell.exe", "-NoProfile", "-Command", "$env:PROCESSOR_ARCHITECTURE"],
        env={**os.environ, "PROCESSOR_ARCHITECTURE": "x86"},
        capture_output=True,
        text=True,
        timeout=HANG_GUARD,
    ).stdout.strip()
    if said != "x86":
        pytest.skip(f"Windows tells PowerShell its processor here ({said}), so it can't be faked")


@pytest.fixture(scope="session")
def no_google_chrome_for_everyone() -> None:
    """Skips a test of which Chrome install.ps1 picks where Google Chrome is installed for everyone:
    PowerShell is told the real Program Files whatever the test PC's says (seen 2026-12-04), so
    the test PC can't hide it. The windows-engine workflow moves the runner's aside."""
    for folder in filter(None, map(os.environ.get, ("ProgramFiles", "ProgramFiles(x86)"))):
        chrome = Path(folder, "Google", "Chrome", "Application", "chrome.exe")
        if chrome.is_file():
            pytest.skip(f"Google Chrome is installed for everyone here ({chrome})")


@pytest.fixture(scope="session")
def standin(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return stand_in(tmp_path_factory.mktemp("standin"))


@pytest.fixture
def pc(tmp_path: Path, standin: Path) -> Iterator[Computer]:
    yield from computer(tmp_path, standin)


def argv(command_line: str) -> list[str]:
    """A command line as a Windows program reads it."""
    assert sys.platform == "win32"
    count = ctypes.c_int()
    split = ctypes.windll.shell32.CommandLineToArgvW
    split.restype = ctypes.POINTER(ctypes.c_wchar_p)
    words = split(command_line, ctypes.byref(count))
    return [words[i] for i in range(count.value)]


def task(pc: Computer, service: str) -> ElementTree.Element:
    return ElementTree.fromstring(pc.task_definition(service).split("?>", 1)[1])


def runs(definition: ElementTree.Element) -> list[str]:
    """What a task runs: its program, then its arguments."""
    action = definition.find(f"{TASK}Actions/{TASK}Exec")
    assert action is not None
    return [
        action.findtext(f"{TASK}Command") or "",
        *argv(action.findtext(f"{TASK}Arguments") or ""),
    ]


def test_a_first_install_says_each_step_and_ends_done_at_the_engines_address(pc: Computer) -> None:
    installed = pc.install("-From", str(pc.source), "-Machine")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    said = lines(installed.stdout)
    assert all(len(line) > 1 for line in said), installed.stdout
    assert [line[1] for line in said if line[0] == "step"] == [
        "code",
        "packages",
        "profile",
        "chrome",
        "service",
    ]
    assert {line[0] for line in said} == {"step", "note", "next", "done"}
    assert said[-1] == ["done", f"http://127.0.0.1:{pc.engine_port}"]
    assert (pc.install_dir / ".atlas-install").exists()
    assert pc.settings() == {
        "source": str(pc.source),
        "ref": "",
        "port": str(pc.engine_port),
        "browser": "yes",
        "listen": "",
        "chrome_port": str(pc.chrome_port),
    }
    client = json.loads((pc.atlas_home / "client.json").read_text())
    assert client["self_hosted"] is True
    assert client["server_url"] == f"http://127.0.0.1:{pc.engine_port}"
    assert len(pc.vault_keys()) == 1
    assert (pc.install_dir / "code" / "VERSION").read_text() == "first\n"
    assert "uv sync --locked --no-dev --extra claude UV_PYTHON_INSTALL_REGISTRY=0" in pc.log()
    assert ARM_NOTE not in installed.stdout
    setup = f"atlas setup --address http://127.0.0.1:{pc.engine_port} ATLAS_HOME={pc.atlas_home}"
    assert f"{setup} PYTHONUTF8=1" in pc.log()
    assert f"atlas finds programs first in {pc.git}" in pc.log()


def test_the_engines_task_runs_atlas_serve_at_sign_in_with_the_keys_and_keeps_it_running(
    pc: Computer,
) -> None:
    assert pc.install("-From", str(pc.source)).returncode == 0

    engine = task(pc, "engine")
    code, home = pc.install_dir / "code", str(pc.atlas_home)
    assert runs(engine) == [
        str(code / ".venv" / "Scripts" / "pythonw.exe"),
        str(code / "scripts" / "windows_service.py"),
        "--log",
        str(pc.install_dir / "logs" / "engine.log"),
        "--cwd",
        home,
        "--keys",
        str(pc.keys),
        "--atlas-home",
        home,
        "--path",
        str(pc.git),
        "--",
        str(code / ".venv" / "Scripts" / "atlas.exe"),
        "serve",
        "--host",
        "127.0.0.1",
        "--port",
        str(pc.engine_port),
    ]
    user = engine.findtext(f"{TASK}Principals/{TASK}Principal/{TASK}UserId") or ""
    assert user.lower().endswith("\\" + os.environ["USERNAME"].lower())
    assert engine.findtext(f"{TASK}Triggers/{TASK}LogonTrigger/{TASK}UserId") == user
    assert (
        engine.findtext(f"{TASK}Principals/{TASK}Principal/{TASK}LogonType") == "InteractiveToken"
    )
    assert engine.findtext(f"{TASK}Principals/{TASK}Principal/{TASK}RunLevel") == "LeastPrivilege"
    every = f"{TASK}Triggers/{TASK}TimeTrigger/{TASK}Repetition/{TASK}Interval"
    assert engine.findtext(every) == "PT1M"
    assert engine.findtext(f"{TASK}Settings/{TASK}MultipleInstancesPolicy") == "IgnoreNew"
    assert engine.findtext(f"{TASK}Settings/{TASK}ExecutionTimeLimit") == "PT0S"
    assert pc.task_state("engine") == "running"


@pytest.mark.usefixtures("no_google_chrome_for_everyone")
def test_atlas_chrome_runs_from_the_installed_google_chrome_with_no_download(pc: Computer) -> None:
    assert pc.install("-From", str(pc.source)).returncode == 0

    data = pc.atlas_home / "atlas-chrome"
    service = (
        pc.install_dir / "code" / "cloud_computer" / ".venv" / "Scripts" / "cloud-computer.exe"
    )
    assert runs(task(pc, "chrome"))[1:] == [
        str(pc.install_dir / "code" / "scripts" / "windows_service.py"),
        "--log",
        str(pc.install_dir / "logs" / "chrome.log"),
        "--cwd",
        str(data),
        "--",
        str(service),
        "serve",
        "--this-computer",
        "--data-dir",
        str(data),
        "--key-hash-file",
        str(data / "key.sha256"),
        "--port",
        str(pc.chrome_port),
        "--chrome",
        str(pc.google_chrome),
    ]
    assert pc.task_state("chrome") == "running"
    assert any(line.startswith("google chrome --headless") for line in pc.log())
    assert not (pc.install_dir / "chrome").exists()


def test_running_it_again_updates_the_code_in_place_and_keeps_the_keys_and_profile(
    pc: Computer,
) -> None:
    assert pc.install("-From", str(pc.source)).returncode == 0
    keys, client = pc.keys.read_bytes(), (pc.atlas_home / "client.json").read_bytes()
    (pc.source / "VERSION").write_text("second\n")
    (pc.source / "gone.txt").write_text("")
    assert pc.install().returncode == 0
    (pc.source / "gone.txt").unlink()
    started = len(pc.log())

    updated = pc.install("-Machine")

    assert updated.returncode == 0, updated.stdout + updated.stderr
    assert ["step", "code", f"Updating Atlas's code from {pc.source}"] in lines(updated.stdout)
    code = pc.install_dir / "code"
    assert (code / "VERSION").read_text() == "second\n"
    assert not (code / "gone.txt").exists()
    assert (code / ".venv" / "Scripts" / "atlas.exe").exists()
    assert pc.keys.read_bytes() == keys
    assert (pc.atlas_home / "client.json").read_bytes() == client
    log = pc.log()[started:]
    stopped = log.index(f"schtasks /End /TN {pc.task('engine')}")
    assert log.index(f"schtasks /Change /TN {pc.task('engine')} /DISABLE") < stopped
    assert stopped < next(i for i, line in enumerate(log) if line.startswith("uv sync"))
    assert pc.task_state("engine") == pc.task_state("chrome") == "running"


def test_a_restored_profile_with_sealed_sign_ins_and_no_key_gets_no_new_key(pc: Computer) -> None:
    (pc.atlas_home / "credentials").mkdir(parents=True)
    (pc.atlas_home / "credentials" / "gmail.json").write_text(
        '{"v": 1, "sealed": "sealed-with-the-old-key"}'
    )
    (pc.atlas_home / "token.sha256").write_text("kept hash\n")

    restored = pc.install("-From", str(pc.source))

    assert restored.returncode == 1
    assert NO_NEW_KEY.format(home=pc.atlas_home, keys=pc.keys) in restored.stderr
    assert not pc.keys.exists() or pc.vault_keys() == []


def test_a_restored_profile_with_only_vault_entries_and_no_key_gets_no_new_key(
    pc: Computer, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert pc.install("-From", str(pc.source)).returncode == 0
    [old] = pc.vault_keys()
    monkeypatch.setenv("ATLAS_HOME", str(pc.atlas_home))
    monkeypatch.setenv("ATLAS_VAULT_KEY", old)
    with closing(connect()) as database:
        model_keys.save(
            database, "openai", "gpt-6-luna", SecretStr("sk-a-made-up-key-0123"), now=1.8e9
        )
    pc.keys.write_text("")

    restored = pc.install()

    assert restored.returncode == 1
    assert NO_NEW_KEY.format(home=pc.atlas_home, keys=pc.keys) in restored.stderr
    assert pc.vault_keys() == []


def test_a_profile_whose_database_holds_nothing_sealed_gets_a_new_key(
    pc: Computer, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert pc.install("-From", str(pc.source)).returncode == 0
    monkeypatch.setenv("ATLAS_HOME", str(pc.atlas_home))
    connect().close()
    pc.keys.write_text("")

    again = pc.install()

    assert again.returncode == 0, again.stdout + again.stderr
    assert len(pc.vault_keys()) == 1


def test_the_engine_and_atlas_chromes_service_get_the_x64_python_on_every_pc(pc: Computer) -> None:
    assert pc.install("-From", str(pc.source)).returncode == 0

    assert f"uv sync in code with Python {X64_PYTHON}" in pc.log()
    assert f"uv sync in cloud_computer with Python {X64_PYTHON}" in pc.log()


@pytest.mark.skipif(
    sys.platform != "win32" or not on_windows_11(), reason="an ARM PC runs x64 on Windows 11"
)
@pytest.mark.usefixtures("processor_fakes")
def test_an_arm_pc_on_windows_11_installs_the_x64_engine_and_says_so(pc: Computer) -> None:
    installed = pc.install("-From", str(pc.source), "-Machine", PROCESSOR_ARCHITECTURE="ARM64")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    said = lines(installed.stdout)
    assert ["note", ARM_NOTE] in said
    assert said.index(["note", ARM_NOTE]) > said.index(["step", "packages", PACKAGES_STEP]), (
        installed.stdout
    )
    assert said[-1] == ["done", f"http://127.0.0.1:{pc.engine_port}"]
    assert f"uv sync in code with Python {X64_PYTHON}" in pc.log()
    assert f"uv sync in cloud_computer with Python {X64_PYTHON}" in pc.log()


@pytest.mark.skipif(
    sys.platform != "win32" or not on_windows_11(), reason="an ARM PC runs x64 on Windows 11"
)
@pytest.mark.usefixtures("processor_fakes")
def test_an_arm_pc_is_known_from_32_bit_powershell_too(pc: Computer) -> None:
    """The uninstaller runs 32-bit PowerShell, which reads x86 and the PC's processor beside it."""
    installed = pc.install(
        "-From",
        str(pc.source),
        "-Machine",
        PROCESSOR_ARCHITECTURE="x86",
        PROCESSOR_ARCHITEW6432="ARM64",
    )

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert ["note", ARM_NOTE] in lines(installed.stdout)


@pytest.mark.skipif(
    sys.platform != "win32" or on_windows_11(), reason="only Windows 10 can't run x64 on ARM"
)
@pytest.mark.usefixtures("processor_fakes")
def test_an_arm_pc_on_windows_10_is_refused_before_anything_with_what_to_do(
    pc: Computer,
) -> None:
    refused = pc.install("-From", str(pc.source), "-Machine", PROCESSOR_ARCHITECTURE="ARM64")

    assert refused.returncode == 4, refused.stdout + refused.stderr
    assert lines(refused.stdout) == [["failed", "4", WINDOWS_10_ON_ARM, "", "windows-10-on-arm"]]
    assert not (pc.install_dir / ".atlas-install").exists()
    assert pc.log() == []


@pytest.mark.usefixtures("processor_fakes")
def test_a_32_bit_pc_is_refused_before_anything(pc: Computer) -> None:
    refused = pc.install("-From", str(pc.source), "-Machine", PROCESSOR_ARCHITECTURE="x86")

    assert refused.returncode == 4, refused.stdout + refused.stderr
    assert lines(refused.stdout) == [
        [
            "failed",
            "4",
            "Atlas runs on 64-bit Windows: an Intel or AMD (x64) PC, or an ARM PC with Windows 11;"
            " this is x86.",
            "",
            "not-64-bit",
        ]
    ]
    assert pc.log() == []


def test_an_engine_given_atlas_chromes_port_leaves_it_and_atlas_chrome_takes_the_next(
    pc: Computer,
) -> None:
    """-Port 8791 on a first install, where Atlas's Chrome would take 8791 too: here the port it
    chose before, as the harness can't hold 8791 itself."""
    (pc.install_dir / "settings").write_bytes(f"chrome_port={pc.engine_port}\n".encode())

    installed = pc.install("-From", str(pc.source), "-Port", str(pc.engine_port), "-Machine")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    said = lines(installed.stdout)
    moved = (
        f"Atlas's engine has port {pc.engine_port}, so Atlas's Chrome listens on {pc.chrome_port}."
    )
    assert ["note", moved] in said
    assert said[-1] == ["done", f"http://127.0.0.1:{pc.engine_port}"]
    assert pc.settings()["chrome_port"] == str(pc.chrome_port)
    service = runs(task(pc, "chrome"))
    assert service[service.index("--port") + 1] == str(pc.chrome_port)


def test_a_second_install_while_one_runs_exits_5_and_a_stale_lock_is_taken(pc: Computer) -> None:
    lock = pc.install_dir / ".lock"
    lock.mkdir()
    (lock / "pid").write_text(str(os.getpid()))

    held = pc.install("-From", str(pc.source), "-Machine")

    assert held.returncode == 5, held.stdout + held.stderr
    assert lines(held.stdout) == [
        [
            "failed",
            "5",
            f"another Atlas install is running (process {os.getpid()}); try again when it ends.",
        ]
    ]
    assert not any(line.startswith("uv") for line in pc.log())
    (lock / "pid").write_text("999999")
    assert pc.install("-From", str(pc.source)).returncode == 0
    assert not lock.exists()


@pytest.mark.usefixtures("no_google_chrome_for_everyone")
def test_a_downloaded_chrome_that_cant_start_ends_10_with_the_command_for_google_chrome(
    pc: Computer,
) -> None:
    pc.google_chrome.unlink()
    pc.place(pc.chrome_for_testing)

    installed = pc.install("-From", str(pc.source), "-Machine", CHROME_FAILS="testing")

    assert installed.returncode == 10, installed.stdout + installed.stderr
    assert lines(installed.stdout)[-1] == [
        "failed",
        "10",
        "Atlas can't browse the web yet: the Chrome Atlas downloads can't start on this PC."
        " Install Google Chrome with this command:",
        GOOGLE_CHROME_COMMAND,
    ]
    told = json.loads((pc.atlas_home / "cant-start.json").read_text())
    assert told["--run"] == GOOGLE_CHROME_COMMAND
    assert "The sandbox couldn't start." in told["--why"]
    assert pc.task_state("chrome") is None
    assert pc.task_state("engine") == "running"


@pytest.mark.usefixtures("no_google_chrome_for_everyone")
def test_an_installed_chrome_that_cant_start_is_passed_over_for_chrome_for_testing(
    pc: Computer,
) -> None:
    pc.place(pc.chrome_for_testing)

    assert pc.install("-From", str(pc.source), CHROME_FAILS="google").returncode == 0

    assert runs(task(pc, "chrome"))[-1] == str(pc.chrome_for_testing)


@pytest.mark.usefixtures("no_google_chrome_for_everyone")
def test_when_no_chrome_can_start_chromes_own_reason_is_given_with_no_command(pc: Computer) -> None:
    pc.place(pc.chrome_for_testing)

    installed = pc.install("-From", str(pc.source), "-Machine", CHROME_FAILS="google,testing")

    assert installed.returncode == 10
    assert lines(installed.stdout)[-1] == [
        "failed",
        "10",
        "Atlas can't browse the web yet: Atlas's Chrome can't start on this PC. Chrome said:"
        " The sandbox couldn't start.",
    ]


def test_no_browser_in_either_spelling_is_remembered_and_points_the_engine_at_no_chrome(
    pc: Computer,
) -> None:
    assert pc.install("-From", str(pc.source)).returncode == 0
    assert pc.task_state("chrome") == "running"

    assert pc.install("--no-browser").returncode == 0
    assert pc.install("-Machine").returncode == 0

    assert pc.task_state("chrome") is None
    assert pc.settings()["browser"] == "no"
    assert f"atlas chrome off ATLAS_HOME={pc.atlas_home} PYTHONUTF8=1" in pc.log()


def test_packages_that_dont_install_exit_7_and_start_the_atlas_from_before_again(
    pc: Computer,
) -> None:
    assert pc.install("-From", str(pc.source)).returncode == 0

    failed = pc.install("-Machine", FAIL_UV="1")

    assert failed.returncode == 7
    assert lines(failed.stdout)[-1] == ["failed", "7", "couldn't install Atlas's packages."]
    assert pc.task_state("engine") == pc.task_state("chrome") == "running"


def test_uninstall_removes_the_tasks_and_the_code_and_keeps_the_data(pc: Computer) -> None:
    assert pc.install("-From", str(pc.source)).returncode == 0
    # The engine's browser settings, which cloud_computer/browser.py keeps in the user's TEMP.
    temp = pc.home / "AppData" / "Local" / "Temp"
    browser = temp / "atlas-cloud-computer-0"
    browser.mkdir(parents=True)
    (browser / "config.json").write_text("{}")

    removed = pc.install("-Uninstall", "-Machine", TEMP=str(temp))

    assert removed.returncode == 0, removed.stdout + removed.stderr
    said = lines(removed.stdout)
    assert [line[1] for line in said if line[0] == "step"] == ["service", "code"]
    assert said[-1] == ["done", "uninstalled"]
    assert pc.task_state("engine") is pc.task_state("chrome") is None
    assert not pc.install_dir.exists()
    assert not browser.exists()
    assert temp.exists()
    assert pc.vault_keys()


def test_uninstall_with_remove_data_deletes_the_profile_too(pc: Computer) -> None:
    assert pc.install("-From", str(pc.source)).returncode == 0

    removed = pc.install("--uninstall", "--remove-data", "--machine")

    assert removed.returncode == 0, removed.stdout + removed.stderr
    assert ["step", "data", f"Deleting your Atlas data in {pc.atlas_home}"] in lines(removed.stdout)
    assert not pc.atlas_home.exists()
    assert not pc.install_dir.exists()


@pytest.mark.parametrize(
    ("flags", "code"),
    [
        (["-Bogus"], 2),
        (["-Port", "eighty"], 2),
        (["-Port"], 2),
        (["-RemoveData"], 2),
    ],
)
def test_a_flag_it_cant_take_ends_before_anything_is_installed(
    pc: Computer, flags: list[str], code: int
) -> None:
    refused = pc.install(*flags, "-Machine")

    assert refused.returncode == code, refused.stdout + refused.stderr
    assert refused.stderr
    assert pc.log() == []


@pytest.mark.parametrize("flag", ["-CloudComputer", "--cloud-computer"])
def test_the_cloud_computer_in_docker_is_refused_with_its_reason(pc: Computer, flag: str) -> None:
    refused = pc.install(flag, "docker", "-Machine")

    assert refused.returncode == 4, refused.stdout + refused.stderr
    assert lines(refused.stdout) == [
        [
            "failed",
            "4",
            "the cloud computer runs in Docker on a Mac or Linux only; on Windows, Atlas browses"
            " with its own Chrome.",
            "",
            "cloud-computer",
        ]
    ]
    assert pc.log() == []


@pytest.mark.parametrize("folder", ["USERPROFILE", "LOCALAPPDATA"])
def test_a_pc_that_names_no_user_folder_is_refused_before_anything(
    pc: Computer, folder: str
) -> None:
    refused = pc.install("-From", str(pc.source), "-Machine", **{folder: ""})

    assert refused.returncode == 4, refused.stdout + refused.stderr
    assert lines(refused.stdout) == [
        ["failed", "4", "USERPROFILE or LOCALAPPDATA is not set.", "", "no-user-folder"]
    ]
    assert not (pc.install_dir / ".atlas-install").exists()
    assert pc.log() == []


def test_a_computer_that_isnt_windows_is_told_to_run_install_sh(pc: Computer) -> None:
    refused = pc.install("-From", str(pc.source), "-Machine", OS="Darwin")

    assert refused.returncode == 4, refused.stdout + refused.stderr
    assert lines(refused.stdout) == [
        [
            "failed",
            "4",
            "install.ps1 installs on Windows; on a Mac or Linux, run install.sh.",
            "",
            "not-windows",
        ]
    ]
    assert pc.log() == []


def steps_fetching_git_from(folder: Path, url: str, sha256: str | None = None) -> Path:
    """This checkout's steps with git's download at `url`, and its SHA-256 `sha256` when given:
    a PC whose git download serves other bytes than Atlas pins."""
    shutil.copytree(PARTS, folder)
    code = folder / "code.ps1"
    text = re.sub(r'(?m)^\$GitUrl = ".*"$', f'$GitUrl = "{url}"', code.read_text())
    if sha256:
        text = re.sub(r'(?m)^\$GitSha256 = ".*"$', f'$GitSha256 = "{sha256}"', text)
    code.write_text(text)
    return folder


def test_a_download_whose_sha256_isnt_the_pinned_one_is_refused_and_nothing_kept(
    pc: Computer, tmp_path: Path
) -> None:
    served = tmp_path / "MinGit.zip"
    with zipfile.ZipFile(served, "w") as made:
        made.writestr("cmd/git.exe", "another program")
    shutil.rmtree(pc.git.parent)
    steps = steps_fetching_git_from(tmp_path / "steps", served.as_uri())

    refused = pc.install("-From", str(pc.source), "-Machine", ATLAS_INSTALL_PARTS=str(steps))

    assert refused.returncode == 7, refused.stdout + refused.stderr
    assert lines(refused.stdout)[-1] == [
        "failed",
        "7",
        f"couldn't get git: what {served.as_uri()} served isn't the one Atlas pins, so none of it"
        " was kept.",
    ]
    assert list((pc.install_dir / "git").iterdir()) == []


def test_a_download_whose_sha256_is_the_pinned_one_is_unpacked_in_place(
    pc: Computer, tmp_path: Path
) -> None:
    served = tmp_path / "MinGit.zip"
    with zipfile.ZipFile(served, "w") as made:
        made.writestr("cmd/git.exe", "git")
    shutil.rmtree(pc.git.parent)
    sha256 = hashlib.sha256(served.read_bytes()).hexdigest()
    steps = steps_fetching_git_from(tmp_path / "steps", served.as_uri(), sha256)

    installed = pc.install("-From", str(pc.source), ATLAS_INSTALL_PARTS=str(steps))

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert (pc.git / "git.exe").read_text() == "git"
    assert [p.name for p in (pc.install_dir / "git").iterdir()] == [GIT_VERSION]


PYTHON_HOME = "cpython-3.12.13-windows-x86_64-none"
RUNTIME_FILES = ["msvcp140.dll", "msvcp140_1.dll"]
RUNTIME_FLOOR = (14, 40)


def steps_fetching_runtime_from(folder: Path, url: str) -> Path:
    """This checkout's steps with the Visual C++ runtime's download at `url`."""
    shutil.copytree(PARTS, folder)
    code = folder / "code.ps1"
    code.write_text(
        re.sub(r'(?m)^\$RuntimeUrl = ".*"$', f'$RuntimeUrl = "{url}"', code.read_text())
    )
    return folder


def python_home(pc: Computer, *dlls: tuple[str, bytes]) -> Path:
    """The Python home uv installs, holding python.exe and `dlls` (name, bytes)."""
    home = pc.install_dir / "python" / PYTHON_HOME
    home.mkdir(parents=True)
    (home / "python.exe").write_text("python")
    for name, data in dlls:
        (home / name).write_bytes(data)
    return home


def file_version(path: Path) -> tuple[int, ...]:
    said = call(
        "common",
        f"$v = [Diagnostics.FileVersionInfo]::GetVersionInfo('{path}');"
        " '{0}.{1}.{2}.{3}' -f $v.FileMajorPart, $v.FileMinorPart, $v.FileBuildPart,"
        " $v.FilePrivatePart",
    )
    return tuple(int(part) for part in said.split("."))


def signer_root(path: Path) -> str:
    """The subject of the root that `path`'s valid signature chains to, or its status."""
    return call(
        "common",
        f"$s = Get-AuthenticodeSignature -LiteralPath '{path}';"
        " if ($s.Status -ne 'Valid') { $s.Status }"
        " else { $c = New-Object Security.Cryptography.X509Certificates.X509Chain;"
        " [void]$c.Build($s.SignerCertificate);"
        " $c.ChainElements[$c.ChainElements.Count - 1].Certificate.Subject }",
    )


# Python's own vcruntime140.dll: a file Microsoft signed, at a version this test PC has.
MICROSOFT_DLL = Path(sys.base_prefix) / "vcruntime140.dll"


def test_a_runtime_download_microsoft_didnt_sign_is_refused_and_nothing_kept(
    pc: Computer, tmp_path: Path
) -> None:
    served = tmp_path / "vc_redist.x64.exe"
    served.write_bytes(b"MZ another program")
    home = python_home(pc)
    steps = steps_fetching_runtime_from(tmp_path / "steps", served.as_uri())

    refused = pc.install("-From", str(pc.source), "-Machine", ATLAS_INSTALL_PARTS=str(steps))

    assert refused.returncode == 7, refused.stdout + refused.stderr
    assert lines(refused.stdout)[-1] == [
        "failed",
        "7",
        f"couldn't get the Visual C++ runtime from Microsoft: what {served.as_uri()} served isn't"
        " signed by Microsoft, so none of it was kept.",
    ]
    assert [p.name for p in home.iterdir()] == ["python.exe"]
    assert [p.name for p in (pc.install_dir / "python").iterdir()] == [PYTHON_HOME]


def test_a_python_home_with_microsofts_runtime_at_the_floor_fetches_nothing(
    pc: Computer, tmp_path: Path
) -> None:
    assert file_version(MICROSOFT_DLL) >= RUNTIME_FLOOR
    current = MICROSOFT_DLL.read_bytes()
    home = python_home(pc, ("msvcp140.dll", current))
    served = tmp_path / "vc_redist.x64.exe"
    served.write_bytes(b"MZ another program")
    steps = steps_fetching_runtime_from(tmp_path / "steps", served.as_uri())

    installed = pc.install("-From", str(pc.source), ATLAS_INSTALL_PARTS=str(steps))

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert (home / "msvcp140.dll").read_bytes() == current
    assert sorted(p.name for p in home.iterdir()) == ["msvcp140.dll", "python.exe"]


def test_a_microsoft_file_older_than_the_floor_is_refused_with_its_version() -> None:
    version = ".".join(str(part) for part in file_version(MICROSOFT_DLL))

    said = call("code", f"Get-RuntimeFileProblem '{MICROSOFT_DLL}' ([version]'99.0')")

    assert said == f"Microsoft's vcruntime140.dll is {version}, older than the 99.0 Atlas needs"
    assert call("code", f"Get-RuntimeFileProblem '{MICROSOFT_DLL}' ([version]'14.0')") == ""


def test_the_runtime_comes_from_microsoft_and_only_the_files_python_lacks_go_beside_it(
    pc: Computer,
) -> None:
    """Microsoft's real download, so this test needs the internet: a Python home with its own
    vcruntime140.dll and a msvcp140.dll older than the floor (one with no version) gets Microsoft's
    msvcp140.dll and msvcp140_1.dll, signed by Microsoft at the floor or newer, and nothing else."""
    own = MICROSOFT_DLL.read_bytes()
    home = python_home(pc, ("vcruntime140.dll", own), ("msvcp140.dll", b"an old runtime"))

    installed = pc.install("-From", str(pc.source))

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert sorted(p.name for p in home.iterdir()) == sorted(
        ["python.exe", "vcruntime140.dll", *RUNTIME_FILES]
    )
    assert (home / "vcruntime140.dll").read_bytes() == own
    for name in RUNTIME_FILES:
        assert file_version(home / name) >= RUNTIME_FLOOR, name
        assert signer_root(home / name).startswith("CN=Microsoft Root Certificate Authority"), name
    assert [p.name for p in (pc.install_dir / "python").iterdir()] == [PYTHON_HOME]


# An old PowerShell and Windows 10 on ARM can't be staged on a test PC, so these two ask the check
# itself.
def test_an_old_powershell_is_refused_with_its_reason() -> None:
    said = call("system", "(Get-CantRunHere 'Windows_NT' 'AMD64' 22631 ([version]'4.0')) -join '|'")

    assert said.split("|") == [
        "old-powershell",
        "Atlas's installer needs Windows PowerShell 5.1, which Windows 10 and 11 have;"
        " this is 4.0.",
    ]
    assert (
        call("system", "(Get-CantRunHere 'Windows_NT' 'AMD64' 22631 $PSVersionTable.PSVersion)")
        == ""
    )


def test_an_arm_pc_on_windows_10_is_refused_with_its_reason_on_any_test_pc() -> None:
    """An ARM PC on Windows 10 as the check sees it, where this test PC runs Windows 11."""
    said = call("system", "(Get-CantRunHere 'Windows_NT' 'ARM64' 19045 ([version]'5.1')) -join '|'")

    assert said.split("|") == ["windows-10-on-arm", WINDOWS_10_ON_ARM]
    assert call("system", "(Get-CantRunHere 'Windows_NT' 'ARM64' 22631 ([version]'5.1'))") == ""


def refused_as_administrator() -> bool:
    """Whether install.ps1 refuses this process's rights: its user's administrator rights while UAC
    is on (a PowerShell run as administrator, or an administrator's SSH session), whose tasks run
    with less. The built-in Administrator's aren't, as UAC leaves them whole unless
    FilterAdministratorToken says otherwise; GitHub's Windows runners run as it."""
    assert sys.platform == "win32"
    import winreg

    with winreg.OpenKey(
        winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System"
    ) as policies:
        uac = winreg.QueryValueEx(policies, "EnableLUA")[0]
        try:
            filtered = winreg.QueryValueEx(policies, "FilterAdministratorToken")[0] == 1
        except FileNotFoundError:
            filtered = False
    sid = (
        subprocess.run(
            ["whoami", "/user", "/fo", "csv", "/nh"],
            capture_output=True,
            text=True,
            check=True,
            timeout=HANG_GUARD,
        )
        .stdout.strip()
        .split(",")[-1]
        .strip('"')
    )
    built_in = sid.endswith("-500") and not filtered
    return bool(ctypes.windll.shell32.IsUserAnAdmin()) and uac != 0 and not built_in


@pytest.mark.skipif(
    sys.platform != "win32" or not refused_as_administrator(),
    reason="install.ps1 refuses administrator rights under UAC, not the built-in Administrator's",
)
def test_an_install_from_powershell_run_as_administrator_is_refused_before_anything(
    pc: Computer,
) -> None:
    refused = pc.install("-From", str(pc.source), "-Machine")

    assert refused.returncode == 4, refused.stdout + refused.stderr
    assert lines(refused.stdout) == [
        [
            "failed",
            "4",
            "this PowerShell runs with administrator rights, and Atlas installs for you alone. Open"
            " PowerShell without Run as administrator and run the command again: Atlas runs with"
            " your own rights, which can't read what an administrator's PowerShell makes.",
            "",
            "administrator",
        ]
    ]
    assert not (pc.install_dir / ".atlas-install").exists()
    assert pc.log() == []
    assert pc.install("-Uninstall", "-Machine").returncode == 0
