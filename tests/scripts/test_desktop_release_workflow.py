"""The desktop release workflow: it builds only a tag on main, checks its notes before it builds,
builds each native helper once, has CI check the Windows helper the release carries, gives its
signing secrets only to the step that signs, and none to a Linux build, and the Linux update key
only to the step that signs the Linux feeds; it builds and publishes Windows, checking its
signatures only when it is signed; and a dry run builds what needs no secret from its own commit
and publishes nothing."""

import json
import re
from typing import Any, cast

import yaml
from release import ROOT

WORKFLOWS = ROOT / ".github" / "workflows"


def test_the_desktop_release_builds_only_a_tag_on_main() -> None:
    # A tag pushed on an unmerged branch would otherwise be signed and promoted to every user.
    release = yaml.safe_load((WORKFLOWS / "desktop-release.yml").read_text())
    steps = cast(list[dict[str, Any]], release["jobs"]["build"]["steps"])
    checkout = next(s for s in steps if str(s.get("uses", "")).startswith("actions/checkout@"))
    checks = [
        i for i, s in enumerate(steps) if "--is-ancestor HEAD origin/main" in s.get("run", "")
    ]
    signs = next(i for i, s in enumerate(steps) if s.get("name") == "Build signed packages")

    assert checkout["with"]["fetch-depth"] == 0  # origin/main's history, to find the tag in
    assert checks and checks[0] < signs


def test_the_desktop_release_checks_its_notes_before_it_builds() -> None:
    # A release without notes the app can show stops before the long build, and the package step
    # holds them to the same rules (desktop/scripts/check-release-notes.ts).
    release = yaml.safe_load((WORKFLOWS / "desktop-release.yml").read_text())
    steps = cast(list[dict[str, Any]], release["jobs"]["build"]["steps"])
    notes = [
        i for i, s in enumerate(steps) if "check-release-notes.ts --release" in s.get("run", "")
    ]
    builds = [i for i, s in enumerate(steps) if "typecheck" in s.get("run", "")]
    packaging = (ROOT / "scripts" / "package-desktop.mjs").read_text()

    assert notes and builds and notes[0] < builds[0]
    assert '"scripts/check-release-notes.ts", "--release"' in packaging


def test_the_desktop_release_builds_each_native_helper_once() -> None:
    # scripts/package-desktop.mjs builds the platform's helper itself, every time.
    packaging = (ROOT / "scripts" / "package-desktop.mjs").read_text()
    workflow = (WORKFLOWS / "desktop-release.yml").read_text()

    for build in ("native/mac/build-universal.sh", '"dotnet", ["publish"'):
        assert build in packaging, build
    assert "build-universal.sh" not in workflow
    assert "dotnet publish" not in workflow


def test_the_windows_helper_check_runs_the_helper_the_release_carries_on_each_chip() -> None:
    # The app carries atlas-helper.exe alone (scripts/package-desktop.mjs): a library its publish
    # leaves beside it is missing on a user's PC, as WPF's PresentationNative was on a clean PC.
    packaging = (ROOT / "scripts" / "package-desktop.mjs").read_text()
    release = re.search(
        r'"dotnet", \["publish", join\(desktop, "native/windows"\), (.*?), "-o"', packaging
    )
    assert release, (
        "package-desktop.mjs no longer publishes the Windows helper as this test reads it"
    )
    helpers = yaml.safe_load((WORKFLOWS / "helpers.yml").read_text())

    for job, machine, chip in (
        ("windows", "windows-latest", "x64"),
        ("windows-arm", "windows-11-arm", "arm64"),
    ):
        given = release.group(1).replace("`win-${chip}`", f'"win-{chip}"')
        flags = " ".join(json.loads(flag) for flag in re.findall(r'"[^"]*"', given))
        assert f"-r win-{chip}" in flags, flags
        runs = [str(step.get("run", "")) for step in helpers["jobs"][job]["steps"]]
        publish = next(i for i, run in enumerate(runs) if "dotnet publish" in run)
        conformance = next(i for i, run in enumerate(runs) if "conformance/run.py" in run)

        assert helpers["jobs"][job]["runs-on"] == machine
        assert flags in runs[publish], (flags, runs[publish])
        carried = runs[conformance].split()[-1]
        copies = [
            run for run in runs[publish + 1 : conformance] if carried.rsplit("/", 1)[0] in run
        ]
        assert carried != "desktop/native/windows/bin/publish/atlas-helper.exe"
        assert copies and "bin/publish/atlas-helper.exe" in copies[0], (carried, copies)


def test_the_desktop_release_gives_its_signing_secrets_only_to_the_step_that_signs() -> None:
    # Every other step runs code Atlas didn't write: the packages, tests, outside actions.
    release = yaml.safe_load((WORKFLOWS / "desktop-release.yml").read_text())
    jobs = cast(dict[str, dict[str, Any]], release["jobs"])
    holding: list[tuple[str, str]] = []

    for name, job in jobs.items():
        if "secrets." in yaml.safe_dump(
            {key: value for key, value in job.items() if key != "steps"}
        ):
            holding.append((name, "the whole job"))
        for step in cast(list[dict[str, Any]], job.get("steps", [])):
            if "secrets." in yaml.safe_dump(step):
                holding.append((name, str(step.get("name", step.get("uses")))))

    feeds = "Sign the Linux feeds and validate the whole release before publishing"
    assert holding == [("build", "Build signed packages"), ("promote", feeds)]
    [signs_feeds] = [step for step in jobs["promote"]["steps"] if step.get("name") == feeds]
    assert signs_feeds["env"] == {
        "LINUX_UPDATE_SIGNING_KEY": "${{ secrets.LINUX_UPDATE_SIGNING_KEY }}"
    }
    assert "publish_desktop.py staged" in signs_feeds["run"]
    assert "--sign" in signs_feeds["run"].split()
    assert "--bucket" not in signs_feeds["run"]
    [signs] = [
        step for step in jobs["build"]["steps"] if step.get("name") == "Build signed packages"
    ]
    assert {name for name, value in signs["env"].items() if "secrets." in value} == {
        "CSC_LINK",
        "CSC_KEY_PASSWORD",
        "APPLE_ID",
        "APPLE_APP_SPECIFIC_PASSWORD",
        "APPLE_TEAM_ID",
        "AZURE_TENANT_ID",
        "AZURE_CLIENT_ID",
        "AZURE_CLIENT_SECRET",
        "GOOGLE_DESKTOP_CLIENT_ID",
        "GOOGLE_DESKTOP_CLIENT_SECRET",
        "MS_DESKTOP_CLIENT_ID",
        "SLACK_DESKTOP_CLIENT_ID",
        "LINEAR_DESKTOP_CLIENT_ID",
        "ATLAS_GITHUB_DESKTOP_CLIENT_ID",
    }


def _value_on(expression: str, platform: str) -> str:
    """A step's `${{ a && b || c }}` env value as Actions gives it on `platform`, with each secret
    read as `secret:NAME`."""
    inner = expression.strip().removeprefix("${{").removesuffix("}}").strip()

    def term(text: str) -> str:
        text = text.strip()
        if match := re.fullmatch(r"matrix\.platform == '(\w+)'", text):
            return "true" if match[1] == platform else ""
        if match := re.fullmatch(r"secrets\.(\w+)", text):
            return f"secret:{match[1]}"
        if match := re.fullmatch(r"'([^']*)'", text):
            return match[1]
        raise AssertionError(f"no reading for {text!r} in {expression!r}")

    for alternative in inner.split("||"):
        value = ""
        for operand in alternative.split("&&"):
            value = term(operand)
            if not value:
                break
        if value:
            return value
    return ""


def _builds() -> list[dict[str, str]]:
    """Every build a release makes, as the workflow's `builds` job lists them."""
    release = yaml.safe_load((WORKFLOWS / "desktop-release.yml").read_text())
    [pick] = release["jobs"]["builds"]["steps"]
    return json.loads(pick["env"]["BUILDS"])


def test_no_signing_secret_reaches_a_linux_build() -> None:
    # A Linux AppImage has no code signature, and its build runs the same outside code as any.
    release = yaml.safe_load((WORKFLOWS / "desktop-release.yml").read_text())
    build = release["jobs"]["build"]
    platforms = {entry["platform"] for entry in _builds()}
    reaching = [
        (step.get("name"), name, _value_on(expression, "linux"))
        for step in cast(list[dict[str, Any]], build["steps"])
        for name, expression in cast(dict[str, str], step.get("env", {})).items()
        if "secrets." in expression and _value_on(expression, "linux").startswith("secret:")
    ]

    assert "linux" in platforms
    assert reaching == []
    signs = next(s for s in build["steps"] if s.get("name") == "Build signed packages")
    assert _value_on(signs["env"]["APPLE_ID"], "darwin") == "secret:APPLE_ID"
    assert _value_on(signs["env"]["CSC_LINK"], "darwin") == "secret:MAC_CSC_LINK"
    assert (
        _value_on(signs["env"]["MS_DESKTOP_CLIENT_ID"], "darwin") == "secret:MS_DESKTOP_CLIENT_ID"
    )


def test_a_release_builds_and_publishes_windows() -> None:
    release = yaml.safe_load((WORKFLOWS / "desktop-release.yml").read_text())

    assert {"os": "windows-latest", "platform": "win32", "arch": "x64"} in _builds()
    assert "win32-x64" in release["jobs"]["promote"]["env"]["TARGETS"].split(",")


def test_an_arm_pcs_release_is_built_and_checked_on_an_arm_pc_and_published() -> None:
    # Its packaged app and helper run in the build's checks, which an x64 runner can't run.
    release = yaml.safe_load((WORKFLOWS / "desktop-release.yml").read_text())

    assert {"os": "windows-11-arm", "platform": "win32", "arch": "arm64"} in _builds()
    assert "win32-arm64" in release["jobs"]["promote"]["env"]["TARGETS"].split(",")


def test_the_release_checks_types_and_leaves_the_tests_to_the_merge_queue_on_every_computer() -> (
    None
):
    # The tag is on main, whose merge queue ran the desktop's suite on Linux, a Mac and a PC for
    # the same commit; the release packages, signs and checks what it packaged.
    release = yaml.safe_load((WORKFLOWS / "desktop-release.yml").read_text())
    steps = cast(list[dict[str, Any]], release["jobs"]["build"]["steps"])
    [checks] = [s for s in steps if s.get("name") == "Check types"]
    ci = yaml.safe_load((WORKFLOWS / "ci.yml").read_text())["jobs"]

    assert "if" not in checks
    assert checks["run"] == "bun run --cwd desktop typecheck"
    assert not any("desktop test" in step.get("run", "") for step in steps)
    assert ci["mac-desktop"]["uses"] == "./.github/workflows/mac-desktop.yml"
    assert ci["windows-desktop"]["uses"] == "./.github/workflows/windows-desktop.yml"


def test_the_release_installs_the_engine_on_each_pc_and_leaves_its_tests_to_the_prs() -> None:
    release = yaml.safe_load((WORKFLOWS / "desktop-release.yml").read_text())
    engine = yaml.safe_load((WORKFLOWS / "windows-engine.yml").read_text())
    steps = cast(list[dict[str, Any]], engine["jobs"]["engine"]["steps"])
    [tests] = [s for s in steps if s.get("name") == "engine tests that hold on Windows"]
    [install] = [s for s in steps if str(s.get("name", "")).startswith("install.ps1 installs")]

    assert release["jobs"]["windows-engine"]["with"]["install_only"] is True
    assert engine[True]["workflow_call"]["inputs"]["install_only"]["default"] is False
    assert tests["if"] == "${{ !inputs.install_only }}"
    assert "install_only" not in install["if"]


def test_windows_signatures_are_checked_only_when_its_stamp_says_signed() -> None:
    # Windows ships unsigned until there is a certificate (scripts/windows-release.mjs).
    release = yaml.safe_load((WORKFLOWS / "desktop-release.yml").read_text())
    steps = cast(list[dict[str, Any]], release["jobs"]["build"]["steps"])
    [verify] = [s for s in steps if s.get("name") == "Verify the Windows package"]
    lines = [line.strip() for line in verify["run"].splitlines()]
    signed = lines.index("if ($stamp.signed) {")

    assert all("Get-AuthenticodeSignature" not in line for line in lines[:signed])
    assert any("Get-AuthenticodeSignature" in line for line in lines[signed:])
    assert any("check-desktop-fuses.mjs" in line for line in lines)
    assert any("verify-desktop-package.py" in line for line in lines)


def test_a_dry_run_builds_its_own_commit_with_no_secret_and_publishes_nothing() -> None:
    release = yaml.safe_load((WORKFLOWS / "desktop-release.yml").read_text())
    jobs = cast(dict[str, dict[str, Any]], release["jobs"])
    build, steps = jobs["build"], cast(list[dict[str, Any]], jobs["build"]["steps"])
    [checkout] = [s for s in steps if str(s.get("uses", "")).startswith("actions/checkout@")]
    [dry] = [s for s in steps if s.get("name") == "Build unsigned packages (dry run)"]
    pick = jobs["builds"]["steps"][0]["run"]

    inputs = release[True]["workflow_dispatch"]["inputs"]  # YAML 1.1 reads the key `on` as true
    assert inputs["dry_run"]["default"] is False
    assert build["environment"] == "${{ !inputs.dry_run && 'desktop-signing' || '' }}"
    assert checkout["with"]["ref"] == "${{ inputs.dry_run && github.sha || inputs.tag }}"
    assert dry["if"] == "${{ inputs.dry_run }}"
    assert "secrets." not in yaml.safe_dump(dry)
    assert next(s for s in steps if s.get("name") == "Build signed packages")["if"] == (
        "${{ !inputs.dry_run }}"
    )
    assert jobs["promote"]["if"] == "${{ !inputs.dry_run }}"
    assert (
        release["concurrency"]["group"]
        == "desktop-release${{ inputs.dry_run && '-dry-run' || '' }}"
    )
    assert 'b["platform"] == "darwin"' in pick  # a Mac must be signed, which a dry run can't
