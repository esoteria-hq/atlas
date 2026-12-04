"""Atlas's Chrome on each platform it runs on: where it is found, the command line and environment
it starts with, and `serve --this-computer` starting and opening a page on the computer the tests
run on (Windows included: the Windows job runs this file)."""

import re
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from cloud_computer.app import create_app
from cloud_computer.chrome import Chrome, ChromeError, find_chrome
from cloud_computer.keys import hash_of
from cloud_computer.this_computer import ThisComputer
from tests import page_view
from tests.conftest import KEY, PRODUCTION_BUDGET, local_proxy

INSTALLED_ON_WINDOWS = Path("Google", "Chrome", "Application", "chrome.exe")
WHERE_WINDOWS_INSTALLS = ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")
WINDOWS_FOLDERS = {
    "SYSTEMROOT": r"C:\Windows",
    "LOCALAPPDATA": r"C:\Users\ada\AppData\Local",
    "APPDATA": r"C:\Users\ada\AppData\Roaming",
    "USERPROFILE": r"C:\Users\ada",
    "TEMP": r"C:\Users\ada\AppData\Local\Temp",
    "TMP": r"C:\Users\ada\AppData\Local\Temp",
    "PROGRAMFILES": r"C:\Program Files",
}
ONLY_MAC_OR_LINUX = {"--use-mock-keychain", "--password-store=basic", "--disable-dev-shm-usage"}
# What the engine sends with every browser request, once it has claimed the task
# (atlas/integrations/cloud_computer.py).
AS_THE_ENGINE_ASKS = {"session_id": "s1", "trigger": "chat", "task_id": "t1", "epoch": 1}
PLATFORM_TOKENS = {
    "darwin": "Macintosh; Intel Mac OS X 10_15_7",
    "linux": "X11; Linux x86_64",
    "win32": "Windows NT 10.0; Win64; x64",
}


def install_chrome(root: Path) -> Path:
    chrome = root / INSTALLED_ON_WINDOWS
    chrome.parent.mkdir(parents=True)
    chrome.write_bytes(b"")
    return chrome


def started_on(
    platform: str, tmp_path: Path, environment: dict[str, str] | None = None
) -> tuple[list[str], dict[str, str]]:
    """The command line and environment a task's Chrome starts with on `platform`."""
    chrome = Chrome(
        tmp_path / "profile", headless=True, executable=Path("chrome"), environment=environment
    )
    return chrome.command(platform)


# Where Chrome is found.


def test_on_windows_chrome_is_found_where_its_installer_puts_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in WHERE_WINDOWS_INSTALLS:
        monkeypatch.setenv(name, str(tmp_path / name))

    for_this_user = install_chrome(tmp_path / "LOCALAPPDATA")
    assert find_chrome(platform="win32") == for_this_user
    for_everyone_32_bit = install_chrome(tmp_path / "PROGRAMFILES(X86)")
    assert find_chrome(platform="win32") == for_everyone_32_bit
    for_everyone = install_chrome(tmp_path / "PROGRAMFILES")
    assert find_chrome(platform="win32") == for_everyone


def test_on_windows_with_no_chrome_installed_none_is_found(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in WHERE_WINDOWS_INSTALLS:
        monkeypatch.setenv(name, str(tmp_path / name))
    monkeypatch.delenv("LOCALAPPDATA")

    with pytest.raises(ChromeError):
        find_chrome(platform="win32")


def test_the_chrome_the_installer_names_is_the_one_run(tmp_path: Path) -> None:
    chrome_for_testing = tmp_path / "chrome-win64" / "chrome.exe"

    assert find_chrome(chrome_for_testing, platform="win32") == chrome_for_testing
    arguments, _ = Chrome(
        tmp_path / "profile", headless=True, executable=chrome_for_testing
    ).command("win32")
    assert arguments[0] == str(chrome_for_testing)


# The command line and environment.


@pytest.mark.parametrize(
    ("platform", "keychain"),
    [("darwin", "--use-mock-keychain"), ("linux", "--password-store=basic")],
)
def test_on_a_mac_or_linux_chrome_keeps_cookies_with_its_own_key(
    platform: str, keychain: str, tmp_path: Path
) -> None:
    arguments, _ = started_on(platform, tmp_path)

    assert keychain in arguments
    assert "--disable-dev-shm-usage" in arguments


def test_on_windows_chrome_gets_no_flag_only_a_mac_or_linux_reads(tmp_path: Path) -> None:
    arguments, _ = started_on("win32", tmp_path)

    assert not ONLY_MAC_OR_LINUX & set(arguments), arguments
    assert arguments[0] == "chrome"
    assert f"--user-data-dir={tmp_path / 'profile'}" in arguments
    assert "--headless=new" in arguments
    assert arguments[-1] == "about:blank"


def test_on_windows_chrome_gets_the_system_folder_and_the_users_own_but_no_service_secret(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, value in WINDOWS_FOLDERS.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("ATLAS_TEST_SERVICE_SECRET", "never-for-chrome")

    _, environment = started_on("win32", tmp_path, environment={"LANG": "en_US.UTF-8"})

    assert WINDOWS_FOLDERS.items() <= environment.items()
    assert environment["LANG"] == "en_US.UTF-8"
    assert "ATLAS_TEST_SERVICE_SECRET" not in environment


@pytest.mark.parametrize("platform", ["darwin", "linux"])
def test_on_a_mac_or_linux_chrome_gets_none_of_windows_folders(
    platform: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, value in WINDOWS_FOLDERS.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("TZ", "Asia/Tokyo")

    _, environment = started_on(platform, tmp_path)

    assert not WINDOWS_FOLDERS.keys() & environment.keys()
    assert environment["TZ"] == "Asia/Tokyo"


# Starting on this computer.


def a_free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def test_serve_this_computer_starts_and_answers_only_its_key(tmp_path: Path) -> None:
    key_hash = tmp_path / "key.sha256"
    key_hash.write_text(hash_of(KEY))
    port = a_free_port()
    served = subprocess.Popen(
        [
            *(sys.executable, "-c", "from cloud_computer.cli import main; main()"),
            *("serve", "--this-computer", "--port", str(port)),
            *("--data-dir", str(tmp_path / "atlas-chrome"), "--key-hash-file", str(key_hash)),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    activity = f"http://127.0.0.1:{port}/activity"
    try:
        deadline = time.monotonic() + 60
        answer = None
        while answer is None and time.monotonic() < deadline and served.poll() is None:
            try:
                answer = httpx.get(activity, headers={"Authorization": f"Bearer {KEY}"})
            except httpx.TransportError:
                time.sleep(0.2)
        assert answer is not None, f"the service never answered: {served.poll()}"
        assert answer.status_code == 200, answer.text
        assert answer.json()["release"] == "development"
        assert httpx.get(activity).status_code == 401
        assert httpx.get(activity, headers={"Authorization": "Bearer wrong"}).status_code == 401
    finally:
        served.terminate()
        _, said = served.communicate(timeout=30)
    assert "Traceback" not in said, said


def atlas_chrome(data_dir: Path) -> TestClient:
    """`serve --this-computer` on `data_dir`, its proxy carrying the local test pages too."""
    app = create_app(
        data_dir=data_dir,
        key_hash=hash_of(KEY),
        this_computer=ThisComputer(),
        give_up_after=PRODUCTION_BUDGET,
        browser_proxy=local_proxy(),
    )
    return TestClient(app, headers={"Authorization": f"Bearer {KEY}"})


def test_atlas_chrome_opens_a_page_as_plain_chrome_of_this_platform(
    tmp_path: Path, pages: str
) -> None:
    with atlas_chrome(tmp_path / "atlas-chrome") as service:
        assert service.post("/tasks/claim", json=AS_THE_ENGINE_ASKS).status_code == 200
        priced = service.post(
            "/browser/navigate", json={**AS_THE_ENGINE_ASKS, "url": f"{pages}/pricing.html"}
        )
        named = service.post(
            "/browser/navigate", json={**AS_THE_ENGINE_ASKS, "url": f"{pages}/user-agent"}
        )

    assert priced.status_code == 200, priced.text
    assert "$40 per seat" in priced.json()["snapshot"]
    assert named.status_code == 200, named.text
    said = str(named.json()["snapshot"])
    assert "Headless" not in said, said
    assert re.search(
        re.escape(f"Mozilla/5.0 ({PLATFORM_TOKENS[sys.platform]}) AppleWebKit/537.36 ")
        + r"\(KHTML, like Gecko\) Chrome/\d+\.0\.0\.0 Safari/537\.36",
        said,
    ), said


def test_atlas_chrome_opens_a_page_for_a_task_whose_folder_the_engine_names(
    tmp_path: Path, pages: str
) -> None:
    asks = {**AS_THE_ENGINE_ASKS, "folder": "chats/hello", "url": f"{pages}/pricing.html"}
    with atlas_chrome(tmp_path / "atlas-chrome") as service:
        assert service.post("/tasks/claim", json=AS_THE_ENGINE_ASKS).status_code == 200
        priced = service.post("/browser/navigate", json=asks)

    assert priced.status_code == 200, priced.text
    assert "$40 per seat" in priced.json()["snapshot"]


def test_a_download_atlas_chrome_makes_is_kept_whole_under_each_name(
    tmp_path: Path, pages: str
) -> None:
    data_dir = tmp_path / "atlas-chrome"
    with atlas_chrome(data_dir) as service:
        assert service.post("/tasks/claim", json=AS_THE_ENGINE_ASKS).status_code == 200
        page = service.post(
            "/browser/navigate",
            json={**AS_THE_ENGINE_ASKS, "url": f"{pages}/download-feedback.html"},
        ).json()
        clicks: list[list[dict[str, object]]] = []
        for _ in range(2):
            export = page_view.ref(str(page["snapshot"]), "link", "Export leads")
            clicked = service.post("/browser/click", json={**AS_THE_ENGINE_ASKS, "ref": export})
            assert clicked.status_code == 200, clicked.text
            clicks.append(clicked.json()["download_updates"])
            page = clicked.json()

    [[first], [second]] = clicks
    assert first["name"] == "leads.csv" and first["size"] == 11
    assert second["name"] != first["name"] and second["size"] == 11
    kept = {found.name: found.read_bytes() for found in data_dir.rglob("leads*.csv")}
    assert kept == {first["name"]: b"name\nPriya\n", second["name"]: b"name\nPriya\n"}
