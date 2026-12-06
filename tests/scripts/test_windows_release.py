"""A Windows release is signed only when a signing service's settings are all given, and never
names a publisher while unsigned; its uninstaller removes the engine, its tasks and the app's own
data only when the user uninstalls, never on an update; and no part of the app runs Electron as
Node, which a release's fuses forbid (scripts/windows-release.mjs)."""

import json
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest

from tests.waits import HANG_GUARD

ROOT = Path(__file__).resolve().parents[2]
MODULE = (ROOT / "scripts" / "windows-release.mjs").as_uri()
CERTIFICATE = {"CSC_LINK": "C:\\certs\\atlas.pfx", "CSC_KEY_PASSWORD": "secret"}
TRUSTED_SIGNING = {
    "AZURE_TENANT_ID": "tenant",
    "AZURE_CLIENT_ID": "client",
    "AZURE_CLIENT_SECRET": "secret",
    "ATLAS_WINDOWS_SIGNING_ENDPOINT": "https://eus.codesigning.azure.net",
    "ATLAS_WINDOWS_SIGNING_ACCOUNT": "esoteria",
    "ATLAS_WINDOWS_SIGNING_PROFILE": "atlas",
}
PUBLISHER = {"ATLAS_WINDOWS_PUBLISHER": "Esoteria, Inc."}


def _run(expression: str) -> subprocess.CompletedProcess[str]:
    script = f"import * as release from {MODULE!r}; console.log(JSON.stringify({expression}));"
    return subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        timeout=HANG_GUARD,
    )


def _signing(env: dict[str, str]) -> dict[str, Any]:
    done = _run(f"release.windowsSigning({json.dumps(env)})")
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _refusal(env: dict[str, str]) -> str:
    done = _run(f"release.windowsSigning({json.dumps(env)})")
    assert done.returncode != 0, done.stdout
    return done.stderr


def test_with_no_signing_settings_the_release_is_unsigned_and_checks_no_publisher() -> None:
    signing = _signing({"PATH": "C:\\Windows", "CSC_LINK": "", "ATLAS_WINDOWS_PUBLISHER": ""})

    assert signing == {"signed": False, "win": {"verifyUpdateCodeSignature": False}}


def test_a_certificate_signs_the_release_for_its_publisher() -> None:
    signing = _signing(CERTIFICATE | PUBLISHER)

    assert signing == {
        "signed": True,
        "win": {
            "verifyUpdateCodeSignature": True,
            "signtoolOptions": {
                "publisherName": "Esoteria, Inc.",
                "signingHashAlgorithms": ["sha256"],
            },
        },
    }


def test_trusted_signing_signs_the_release_for_its_publisher() -> None:
    signing = _signing(TRUSTED_SIGNING | PUBLISHER)

    assert signing == {
        "signed": True,
        "win": {
            "verifyUpdateCodeSignature": True,
            "azureSignOptions": {
                "publisherName": "Esoteria, Inc.",
                "endpoint": "https://eus.codesigning.azure.net",
                "codeSigningAccountName": "esoteria",
                "certificateProfileName": "atlas",
            },
        },
    }


def test_a_publisher_without_a_signature_is_refused() -> None:
    # An unsigned installer with a publisher in its app-update.yml refuses every update after it
    # (ERR_UPDATER_INVALID_SIGNATURE), so the build stops instead.
    assert "ATLAS_WINDOWS_PUBLISHER" in _refusal(PUBLISHER)


@pytest.mark.parametrize(
    ("env", "missing"),
    [
        ({"CSC_LINK": "C:\\certs\\atlas.pfx"} | PUBLISHER, "CSC_KEY_PASSWORD"),
        (CERTIFICATE, "ATLAS_WINDOWS_PUBLISHER"),
        (TRUSTED_SIGNING, "ATLAS_WINDOWS_PUBLISHER"),
        (
            {k: v for k, v in TRUSTED_SIGNING.items() if k != "ATLAS_WINDOWS_SIGNING_PROFILE"}
            | PUBLISHER,
            "ATLAS_WINDOWS_SIGNING_PROFILE",
        ),
    ],
)
def test_half_given_signing_settings_name_what_is_missing(
    env: dict[str, str], missing: str
) -> None:
    assert missing in _refusal(env)


def test_both_ways_of_signing_at_once_are_refused() -> None:
    assert "one way" in _refusal(CERTIFICATE | TRUSTED_SIGNING | PUBLISHER)


def _include() -> str:
    done = _run('release.installerInclude({version: "1.2.3", commit: "' + "a" * 40 + '"})')
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _macro(include: str, name: str) -> list[str]:
    body = re.search(rf"!macro {name}\n(.*?)!macroend", include, re.S)
    assert body, f"the installer include has no {name}"
    return [line.strip() for line in body.group(1).splitlines() if line.strip()]


def test_the_installer_carries_the_release_identity_the_updater_checks() -> None:
    header = _macro(_include(), "customHeader")

    assert header == [f'VIAddVersionKey /LANG=1033 "Comments" "Atlas:1.2.3:{"a" * 40}"']


def test_the_uninstaller_removes_the_engine_and_the_apps_own_data_only_when_not_updating() -> None:
    # electron-builder runs the old version's uninstaller on every update, with --updated.
    lines = _macro(_include(), "customUnInstall")

    assert lines[0] == "${ifNot} ${isUpdated}"
    assert lines[-1] == "${endIf}"
    inside = "\n".join(lines[1:-1])
    # Everything up to the last line is inside it: what opens inside closes inside.
    assert "${ifNot}" not in inside and inside.count("${if}") == inside.count("${endIf}")
    assert '-File "$INSTDIR\\resources\\install.ps1" -Uninstall' in inside
    assert "-RemoveData" not in inside  # the user's data in ~\.atlas stays
    assert 'RMDir /r "$APPDATA\\${APP_PACKAGE_NAME}"' in inside
    assert 'RMDir /r "$LOCALAPPDATA\\${APP_PACKAGE_NAME}-updater"' in inside
    # Open at login's value is named for the app's id, which main gives Windows (main/index.ts).
    run = "Software\\Microsoft\\Windows\\CurrentVersion\\Run"
    assert f'DeleteRegValue HKCU "{run}" "${{APP_ID}}"' in inside
    approved = "Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\StartupApproved\\Run"
    assert f'DeleteRegValue HKCU "{approved}" "${{APP_ID}}"' in inside


def test_an_engine_that_wouldnt_go_is_named_to_the_user_and_the_app_still_goes() -> None:
    lines = _macro(_include(), "customUnInstall")[1:-1]

    uninstall = next(i for i, line in enumerate(lines) if "install.ps1" in line)
    assert lines[uninstall].endswith("-Uninstall -Machine'")
    # nsExec leaves the exit code, or "error" when PowerShell didn't start: compared as text.
    assert lines[uninstall + 1 : uninstall + 3] == ["Pop $0", '${if} $0 != "0"']
    told = lines[uninstall + 3]
    assert told.startswith("MessageBox MB_OK|MB_ICONEXCLAMATION ")
    assert told.endswith(" /SD IDOK")  # a silent uninstall goes on without asking
    assert "install.ps1" in told and "-Uninstall" in told
    assert lines[uninstall + 4] == "${endIf}"
    # The app's own parts go either way.
    assert any(line.startswith("RMDir /r") for line in lines[uninstall + 5 :])


def test_the_uninstaller_runs_the_steps_the_app_carries_whatever_the_user_set() -> None:
    lines = _macro(_include(), "customUnInstall")

    uninstall = next(i for i, line in enumerate(lines) if "install.ps1" in line)
    # Its PowerShell inherits the uninstaller's environment, and in it ATLAS_INSTALL_PARTS would
    # have install.ps1 run steps from elsewhere.
    assert lines[uninstall - 1] == (
        "System::Call 'kernel32::SetEnvironmentVariable(t \"ATLAS_INSTALL_PARTS\", p 0)'"
    )


def _fuses(platform: str, release: bool) -> dict[str, bool] | None:
    done = _run(f"release.releaseFuses({json.dumps(platform)}, {json.dumps(release)})")
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_a_windows_release_closes_electrons_ways_in_and_loads_only_its_checked_bundle() -> None:
    assert _fuses("win32", True) == {
        "runAsNode": False,
        "enableNodeOptionsEnvironmentVariable": False,
        "enableNodeCliInspectArguments": False,
        "onlyLoadAppFromAsar": True,
        "enableEmbeddedAsarIntegrityValidation": True,
    }


@pytest.mark.parametrize(("platform", "release"), [("win32", False), ("darwin", True)])
def test_a_smoke_build_stays_open_and_other_computers_keep_electrons_defaults(
    platform: str, release: bool
) -> None:
    # verify-atlas drives a smoke build through Node's inspector; a Mac or Linux release keeps
    # Electron's defaults until its own package is proven with the fuses.
    assert _fuses(platform, release) is None


def test_no_part_of_the_app_runs_electron_as_node() -> None:
    # A release's fuses turn RunAsNode and Node's options and inspector off; code that leaned on
    # them would work in development and fail only for users.
    sources = (ROOT / "desktop" / "src").rglob("*.ts")
    leaning = [
        str(path.relative_to(ROOT))
        for path in sources
        if re.search(r"ELECTRON_RUN_AS_NODE|NODE_OPTIONS", path.read_text())
    ]

    assert leaning == []
