"""Windows conformance helpers use Win32 APIs and winreg directly instead of spawning PowerShell."""

from __future__ import annotations

import ctypes
import importlib.util
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

CONFORMANCE = Path(__file__).parents[1] / "desktop/native/conformance"


def _load_conformance(monkeypatch: pytest.MonkeyPatch, name: str, filename: str) -> ModuleType:
    monkeypatch.setattr(sys, "path", [str(CONFORMANCE), *sys.path])
    spec = importlib.util.spec_from_file_location(name, CONFORMANCE / filename)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def windows_window_text(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    return _load_conformance(
        monkeypatch, "conformance_windows_window_text", "windows_window_text.py"
    )


@pytest.fixture
def windows_app_driving(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    return _load_conformance(
        monkeypatch, "conformance_windows_app_driving", "windows_app_driving.py"
    )


class _FakeKeyHandle:
    def __init__(self, hive: str, path: str) -> None:
        self.hive = hive
        self.path = path

    def __enter__(self) -> _FakeKeyHandle:
        return self

    def __exit__(self, *_: object) -> None:
        return None


class _FakeWinreg:
    """Minimal in-memory Windows registry matching winreg's key/value semantics and errors."""

    HKEY_CURRENT_USER = "HKCU"
    HKEY_LOCAL_MACHINE = "HKLM"
    HKEY_CLASSES_ROOT = "HKCR"
    KEY_READ = 0x20019
    KEY_SET_VALUE = 0x0002
    KEY_WRITE = 0x20006
    REG_SZ = 1
    REG_DWORD = 4

    def __init__(self) -> None:
        self._keys: dict[tuple[str, str], dict[str, tuple[str, Any, int]]] = {
            ("HKCU", ""): {},
            ("HKLM", ""): {},
            ("HKCR", ""): {},
        }
        self._display_names: dict[tuple[str, str], str] = {}

    def _resolve(self, key: str | _FakeKeyHandle, sub_key: str) -> tuple[str, str]:
        if isinstance(key, _FakeKeyHandle):
            hive = key.hive
            base = key.path
        else:
            hive = key
            base = ""
        parts = [p for p in (base, sub_key) if p]
        joined = "\\".join(parts).strip("\\")
        return hive, joined.lower()

    def _lookup_key(self, hive: str, norm_path: str) -> tuple[str, str] | None:
        if (hive, norm_path) in self._keys:
            return (hive, norm_path)
        if hive == "HKCR":
            for backing in ("HKCU", "HKLM"):
                candidate = f"software\\classes\\{norm_path}" if norm_path else "software\\classes"
                if (backing, candidate) in self._keys:
                    return (backing, candidate)
        return None

    def _ensure_chain(self, hive: str, raw_path: str) -> str:
        segments = [seg for seg in raw_path.split("\\") if seg]
        built = ""
        for seg in segments:
            built = f"{built}\\{seg}" if built else seg
            norm = built.lower()
            if (hive, norm) not in self._keys:
                self._keys[(hive, norm)] = {}
                self._display_names[(hive, norm)] = seg
        return built.lower()

    def CreateKeyEx(
        self,
        key: str | _FakeKeyHandle,
        sub_key: str,
        reserved: int = 0,
        access: int = KEY_WRITE,
    ) -> _FakeKeyHandle:
        del reserved, access
        if isinstance(key, _FakeKeyHandle):
            hive = key.hive
            raw = f"{key.path}\\{sub_key}" if key.path and sub_key else (key.path or sub_key)
        else:
            hive = key
            raw = sub_key
        norm = self._ensure_chain(hive, raw)
        return _FakeKeyHandle(hive, norm)

    def OpenKey(
        self,
        key: str | _FakeKeyHandle,
        sub_key: str,
        reserved: int = 0,
        access: int = KEY_READ,
    ) -> _FakeKeyHandle:
        del reserved, access
        hive, norm = self._resolve(key, sub_key)
        found = self._lookup_key(hive, norm)
        if found is None:
            raise FileNotFoundError(f"Registry key not found: {hive}\\{sub_key}")
        return _FakeKeyHandle(found[0], found[1])

    def SetValueEx(
        self,
        key: _FakeKeyHandle,
        value_name: str | None,
        reserved: int,
        value_type: int,
        value: Any,
    ) -> None:
        del reserved
        name = "" if value_name is None else value_name
        self._keys[(key.hive, key.path)][name.lower()] = (name, value, value_type)

    def QueryValueEx(self, key: _FakeKeyHandle, value_name: str | None) -> tuple[Any, int]:
        name = "" if value_name is None else value_name
        values = self._keys.get((key.hive, key.path))
        if values is None or name.lower() not in values:
            raise FileNotFoundError(f"Registry value not found: {value_name!r}")
        _, data, value_type = values[name.lower()]
        return data, value_type

    def EnumValue(self, key: _FakeKeyHandle, index: int) -> tuple[str, Any, int]:
        values = list(self._keys[(key.hive, key.path)].values())
        if index < 0 or index >= len(values):
            raise OSError(259, "No more data is available")
        return values[index]

    def _direct_children(self, hive: str, norm_path: str) -> list[str]:
        prefix = f"{norm_path}\\" if norm_path else ""
        children: list[str] = []
        for k_hive, k_path in self._keys:
            if k_hive != hive or not k_path or not k_path.startswith(prefix):
                continue
            rest = k_path[len(prefix) :]
            if "\\" not in rest:
                children.append(self._display_names.get((k_hive, k_path), rest))
        return sorted(children)

    def EnumKey(self, key: _FakeKeyHandle, index: int) -> str:
        children = self._direct_children(key.hive, key.path)
        if index < 0 or index >= len(children):
            raise OSError(259, "No more data is available")
        return children[index]

    def DeleteValue(self, key: _FakeKeyHandle, value_name: str) -> None:
        values = self._keys.get((key.hive, key.path))
        if values is None or value_name.lower() not in values:
            raise FileNotFoundError(f"Registry value not found: {value_name!r}")
        del values[value_name.lower()]

    def DeleteKey(self, key: str | _FakeKeyHandle, sub_key: str) -> None:
        hive, norm = self._resolve(key, sub_key)
        if (hive, norm) not in self._keys:
            raise FileNotFoundError(f"Registry key not found: {hive}\\{sub_key}")
        if self._direct_children(hive, norm):
            raise PermissionError(f"Cannot delete key with subkeys: {hive}\\{sub_key}")
        del self._keys[(hive, norm)]
        self._display_names.pop((hive, norm), None)

    def has_key(self, hive: str, sub_key: str) -> bool:
        return (hive, sub_key.strip("\\").lower()) in self._keys


@pytest.mark.parametrize(
    ("command_line", "expected"),
    [
        (r'"C:\Program Files\Google\Chrome\Application\chrome.exe" -- "%1"', "chrome.exe"),
        (
            r'  "C:\Users\RUNNER~1\AppData\Local\Temp\AtlasAppFixture.EXE" "%1"',
            "atlasappfixture.exe",
        ),
        (r"C:\Windows\System32\msedge.exe %1", "msedge.exe"),
        (r"   D:\Tools\Brave.exe", "brave.exe"),
        (r'"%ProgramFiles%\Mozilla Firefox\firefox.exe" -osint -url "%1"', "firefox.exe"),
        ('"C:/Program Files/Opera/opera.exe" "%1"', "opera.exe"),
        ("", None),
        ("   \t  ", None),
        (r'"C:\FolderOnly\\" "%1"', None),
    ],
)
def test_command_executable_parses_windows_shell_open_commands(
    windows_window_text: ModuleType, command_line: str, expected: str | None
) -> None:
    assert windows_window_text.command_executable(command_line) == expected


def test_no_powershell_helper_remains_in_windows_window_text(
    windows_window_text: ModuleType,
) -> None:
    assert not hasattr(windows_window_text, "powershell")


def test_https_handler_registers_and_cleans_up_via_winreg_without_subprocesses(
    windows_window_text: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_reg = _FakeWinreg()
    with fake_reg.CreateKeyEx(
        fake_reg.HKEY_CURRENT_USER, r"Software\RegisteredApplications"
    ) as existing:
        fake_reg.SetValueEx(existing, "KeepMe", 0, fake_reg.REG_SZ, r"Software\KeepMe\Capabilities")

    def forbid_subprocess(*args: object, **kwargs: object) -> Any:
        raise AssertionError(f"unexpected subprocess call: {args!r} {kwargs!r}")

    monkeypatch.setattr(windows_window_text, "_winreg", lambda: fake_reg)
    monkeypatch.setattr(subprocess, "run", forbid_subprocess)
    monkeypatch.setattr(subprocess, "Popen", forbid_subprocess)

    exe = r"C:\Users\RUNNER~1\AppData\Local\Temp\O'Connor\AtlasAppFixture.exe"
    with windows_window_text.https_handler(exe):
        with fake_reg.OpenKey(
            fake_reg.HKEY_CURRENT_USER,
            r"Software\AtlasConformance\Browser\Capabilities\URLAssociations",
        ) as urls:
            assert fake_reg.QueryValueEx(urls, "https") == (
                "AtlasConformanceBrowserURL",
                fake_reg.REG_SZ,
            )
        with fake_reg.OpenKey(
            fake_reg.HKEY_CURRENT_USER,
            r"Software\Classes\AtlasConformanceBrowserURL\shell\open\command",
        ) as cmd:
            assert fake_reg.QueryValueEx(cmd, "") == (f'"{exe}" "%1"', fake_reg.REG_SZ)
        with fake_reg.OpenKey(
            fake_reg.HKEY_CURRENT_USER, r"Software\RegisteredApplications"
        ) as apps:
            assert fake_reg.QueryValueEx(apps, "AtlasConformanceBrowser") == (
                r"Software\AtlasConformance\Browser\Capabilities",
                fake_reg.REG_SZ,
            )
        assert windows_window_text.https_programs() == {"atlasappfixture.exe"}

    assert not fake_reg.has_key("HKCU", r"Software\AtlasConformance")
    assert not fake_reg.has_key("HKCU", r"Software\Classes\AtlasConformanceBrowserURL")
    with fake_reg.OpenKey(fake_reg.HKEY_CURRENT_USER, r"Software\RegisteredApplications") as apps:
        assert fake_reg.QueryValueEx(apps, "KeepMe") == (
            r"Software\KeepMe\Capabilities",
            fake_reg.REG_SZ,
        )
        with pytest.raises(FileNotFoundError):
            fake_reg.QueryValueEx(apps, "AtlasConformanceBrowser")
    assert windows_window_text.https_programs() == set()


def test_https_handler_cleans_up_on_exception_and_tolerates_missing_keys(
    windows_window_text: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_reg = _FakeWinreg()
    monkeypatch.setattr(windows_window_text, "_winreg", lambda: fake_reg)

    with (
        pytest.raises(RuntimeError, match="boom"),
        windows_window_text.https_handler(r"C:\Temp\Fixture.exe"),
    ):
        with fake_reg.OpenKey(
            fake_reg.HKEY_CURRENT_USER,
            r"Software\RegisteredApplications",
            0,
            fake_reg.KEY_SET_VALUE,
        ) as apps:
            fake_reg.DeleteValue(apps, "AtlasConformanceBrowser")
        raise RuntimeError("boom")

    assert not fake_reg.has_key("HKCU", r"Software\AtlasConformance")
    assert not fake_reg.has_key("HKCU", r"Software\Classes\AtlasConformanceBrowserURL")


def test_https_programs_reads_hkcu_and_hklm_and_ignores_broken_entries(
    windows_window_text: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_reg = _FakeWinreg()

    def seed_browser(
        hive: str,
        app_name: str,
        caps: str,
        prog_id: str | None,
        command: Any,
        *,
        hkcr_hive: str = "HKCR",
    ) -> None:
        with fake_reg.CreateKeyEx(hive, r"SOFTWARE\RegisteredApplications") as apps:
            fake_reg.SetValueEx(apps, app_name, 0, fake_reg.REG_SZ, caps)
        if prog_id is not None:
            with fake_reg.CreateKeyEx(hive, f"{caps}\\URLAssociations") as urls:
                fake_reg.SetValueEx(urls, "https", 0, fake_reg.REG_SZ, prog_id)
            if command is not None:
                sub = (
                    f"Software\\Classes\\{prog_id}\\shell\\open\\command"
                    if hkcr_hive != "HKCR"
                    else f"{prog_id}\\shell\\open\\command"
                )
                with fake_reg.CreateKeyEx(hkcr_hive, sub) as cmd:
                    value_type = fake_reg.REG_SZ if isinstance(command, str) else fake_reg.REG_DWORD
                    fake_reg.SetValueEx(cmd, "", 0, value_type, command)

    seed_browser(
        fake_reg.HKEY_CURRENT_USER,
        "UserChrome",
        r"Software\UserChrome\Capabilities",
        "UserChromeHTML",
        r'"C:\Users\Alice\AppData\Local\Chrome\Chrome.exe" -- "%1"',
        hkcr_hive="HKCU",
    )
    seed_browser(
        fake_reg.HKEY_LOCAL_MACHINE,
        "MachineEdge",
        r"SOFTWARE\Clients\StartMenuInternet\Microsoft Edge\Capabilities",
        "MSEdgeHTM",
        r'C:\Edge\msedge.exe "%1"',
    )
    seed_browser(
        fake_reg.HKEY_LOCAL_MACHINE,
        "NoHttps",
        r"SOFTWARE\NoHttps\Capabilities",
        None,
        None,
    )
    seed_browser(
        fake_reg.HKEY_LOCAL_MACHINE,
        "NoCommand",
        r"SOFTWARE\NoCommand\Capabilities",
        "MissingCmdProgId",
        None,
    )
    seed_browser(
        fake_reg.HKEY_LOCAL_MACHINE,
        "NonStringCommand",
        r"SOFTWARE\NonString\Capabilities",
        "NonStringProgId",
        123,
    )
    with fake_reg.CreateKeyEx(
        fake_reg.HKEY_LOCAL_MACHINE, r"SOFTWARE\RegisteredApplications"
    ) as apps:
        fake_reg.SetValueEx(apps, "BadType", 0, fake_reg.REG_DWORD, 42)

    monkeypatch.setattr(windows_window_text, "_winreg", lambda: fake_reg)

    assert windows_window_text.https_programs() == {"chrome.exe", "msedge.exe"}


def test_short_path_uses_two_step_get_short_path_name_w(
    windows_app_driving: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    expected = r"C:\Users\RUNNER~1\AppData\Local\Temp\ATLAS-~1"
    calls: list[tuple[str, bool, int]] = []

    class FakeGetShortPathNameW:
        argtypes: list[Any] = []
        restype: Any = None

        def __call__(self, path: str, buffer: Any, size: int) -> int:
            calls.append((path, buffer is None, size))
            if buffer is None:
                assert size == 0
                return len(expected) + 1
            assert size == len(expected) + 1
            buffer.value = expected
            return len(expected)

    fake_kernel32 = SimpleNamespace(GetShortPathNameW=FakeGetShortPathNameW())
    monkeypatch.setattr(ctypes, "windll", SimpleNamespace(kernel32=fake_kernel32), raising=False)

    long_path = r"C:\Users\runneradmin\AppData\Local\Temp\atlas-app-fixture-w8mnj63d"
    assert windows_app_driving.short_path(long_path) == expected
    assert calls == [
        (long_path, True, 0),
        (long_path, False, len(expected) + 1),
    ]


@pytest.mark.parametrize("failure_mode", ["first_zero", "second_zero", "buffer_grew"])
def test_short_path_raises_os_error_on_win32_failure(
    windows_app_driving: ModuleType, monkeypatch: pytest.MonkeyPatch, failure_mode: str
) -> None:
    class FakeGetShortPathNameW:
        argtypes: list[Any] = []
        restype: Any = None

        def __call__(self, path: str, buffer: Any, size: int) -> int:
            del path
            if buffer is None:
                return 0 if failure_mode == "first_zero" else 10
            if failure_mode == "second_zero":
                return 0
            return size + 5

    fake_kernel32 = SimpleNamespace(GetShortPathNameW=FakeGetShortPathNameW())
    monkeypatch.setattr(ctypes, "windll", SimpleNamespace(kernel32=fake_kernel32), raising=False)

    with pytest.raises(OSError):
        windows_app_driving.short_path(r"C:\Missing\Path")


def test_short_path_uses_win_error_when_available(
    windows_app_driving: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    class FakeGetShortPathNameW:
        argtypes: list[Any] = []
        restype: Any = None

        def __call__(self, path: str, buffer: Any, size: int) -> int:
            del path, buffer, size
            return 0

    fake_kernel32 = SimpleNamespace(GetShortPathNameW=FakeGetShortPathNameW())
    monkeypatch.setattr(ctypes, "windll", SimpleNamespace(kernel32=fake_kernel32), raising=False)
    monkeypatch.setattr(
        ctypes,
        "WinError",
        lambda: OSError("synthetic winerror 2"),
        raising=False,
    )

    with pytest.raises(OSError, match="synthetic winerror 2"):
        windows_app_driving.short_path(r"C:\Missing\Path")


def test_short_path_raises_off_windows_when_windll_missing(
    windows_app_driving: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delattr(ctypes, "windll", raising=False)
    with pytest.raises(OSError, match="only available on Windows"):
        windows_app_driving.short_path(r"C:\Temp")


def test_fixture_short_folder_uses_short_path_without_powershell(
    windows_app_driving: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    short_dir = r"C:\Users\RUNNER~1\AppData\Local\Temp\ATLAS-~1"
    commands_run: list[list[str]] = []
    launched: list[list[str]] = []

    class FakeTempDir:
        name = r"C:\Users\runneradmin\AppData\Local\Temp\atlas-app-fixture-w8mnj63d"

        def cleanup(self) -> None:
            return None

    class FakePipe:
        def __init__(self, lines: list[bytes]) -> None:
            self._lines = list(lines)

        def readline(self) -> bytes:
            return self._lines.pop(0) if self._lines else b""

        def close(self) -> None:
            return None

    class FakeProcess:
        pid = 4242

        def __init__(self) -> None:
            self.stdin = FakePipe([])
            self.stdout = FakePipe([b"ready\n"])

        def wait(self, timeout: float | None = None) -> int:
            del timeout
            return 0

        def kill(self) -> None:
            return None

    def fake_run(cmd: list[str], **kwargs: object) -> SimpleNamespace:
        del kwargs
        commands_run.append(cmd)
        return SimpleNamespace(returncode=0)

    def fake_popen(cmd: list[str], **kwargs: object) -> FakeProcess:
        del kwargs
        launched.append(cmd)
        return FakeProcess()

    def fake_temp_dir(**kwargs: object) -> FakeTempDir:
        del kwargs
        return FakeTempDir()

    def fake_short_path(path: str) -> str:
        assert path == FakeTempDir.name
        return short_dir

    monkeypatch.setattr(windows_app_driving.tempfile, "TemporaryDirectory", fake_temp_dir)
    monkeypatch.setattr(windows_app_driving.subprocess, "run", fake_run)
    monkeypatch.setattr(windows_app_driving.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(windows_app_driving, "short_path", fake_short_path)

    app = windows_app_driving.fixture(short_folder=True)
    with app as pid:
        assert pid == 4242
        assert app.exe == os.path.join(short_dir, "AtlasAppFixture.exe")

    assert len(commands_run) == 1
    assert commands_run[0][0] == "dotnet"
    assert launched == [[os.path.join(short_dir, "AtlasAppFixture.exe")]]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows-only live Win32 sanity check")
def test_live_windows_short_path_and_https_programs(
    windows_app_driving: ModuleType, windows_window_text: ModuleType, tmp_path: Path
) -> None:
    folder = tmp_path / "atlas app fixture long folder"
    folder.mkdir()
    short = windows_app_driving.short_path(str(folder))
    assert os.path.samefile(short, folder)
    assert isinstance(windows_window_text.https_programs(), set)
