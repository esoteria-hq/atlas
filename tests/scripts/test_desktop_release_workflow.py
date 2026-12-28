"""The desktop release workflow: it builds only a tag on main, and gives each signing secret only
to the step that signs."""

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any, cast

import pytest
import yaml
from release import ROOT

WORKFLOWS = ROOT / ".github" / "workflows"


def test_the_desktop_release_builds_only_a_validated_commit_on_main() -> None:
    release = yaml.safe_load((WORKFLOWS / "desktop-release.yml").read_text())
    jobs = release["jobs"]
    prep = jobs["builds"]
    source = next(step for step in prep["steps"] if step.get("id") == "source")
    assert source["with"]["ref"] == (
        "${{ (inputs.dry_run || github.event_name == 'schedule' || inputs.channel == 'nightly') "
        "&& github.sha || format('refs/tags/{0}', inputs.tag) }}"
    )
    assert prep["outputs"]["commit"] == "${{ steps.source.outputs.commit }}"
    for name in ("build", "promote"):
        job = jobs[name]
        checkout = next(
            step
            for step in job["steps"]
            if str(step.get("uses", "")).startswith("actions/checkout@")
        )
        assert "builds" in job["needs"]
        expected_ref = (
            source["with"]["ref"]
            if name == "build"
            else (
                "${{ (github.event_name == 'schedule' || inputs.channel == 'nightly') "
                "&& github.sha || format('refs/tags/{0}', inputs.tag) }}"
            )
        )
        assert checkout["with"]["ref"] == expected_ref
        assert job["steps"][job["steps"].index(checkout) + 1] == {
            "name": "Verify the checked-out release commit",
            "env": {"EXPECTED_COMMIT": "${{ needs.builds.outputs.commit }}"},
            "run": 'test "$(git rev-parse HEAD)" = "$EXPECTED_COMMIT"',
        }
    assert jobs["windows-engine"]["needs"] == "builds"
    assert jobs["windows-engine"]["with"] == {
        "ref": source["with"]["ref"],
        "expected_commit": "${{ needs.builds.outputs.commit }}",
        "install_only": True,
    }


def test_windows_release_jobs_check_the_commit_before_running_checkout_code() -> None:
    workflow = yaml.safe_load((WORKFLOWS / "windows-engine.yml").read_text())
    for job in workflow["jobs"].values():
        checkout, verify, *_ = job["steps"]
        assert checkout["uses"].startswith("actions/checkout@")
        assert verify["if"] == "${{ inputs.expected_commit != '' }}"
        assert verify["env"]["EXPECTED_COMMIT"] == "${{ inputs.expected_commit }}"
        assert "$commit -cne $env:EXPECTED_COMMIT" in verify["run"]
        assert 'throw "The checkout does not match the validated release commit"' in verify["run"]


@pytest.mark.parametrize(
    ("dry", "channel", "event", "tag", "engine", "on_main", "existing_nightly", "outcome"),
    [
        (
            False,
            "stable",
            "workflow_dispatch",
            "desktop-v1.2.3",
            "1.2.3",
            True,
            None,
            "version=1.2.3",
        ),
        (
            False,
            "stable",
            "workflow_dispatch",
            "desktop-v1.2.3",
            "1.2.4",
            True,
            None,
            "must match desktop",
        ),
        (
            False,
            "stable",
            "workflow_dispatch",
            "desktop-v1.2.3",
            "1.2.3",
            False,
            None,
            "isn't on main",
        ),
        (True, "stable", "workflow_dispatch", "", "1.2.4", False, None, "version=1.2.3"),
        (
            True,
            "nightly",
            "workflow_dispatch",
            "",
            "1.2.4",
            False,
            None,
            "version=1.2.4-nightly.20261211.42",
        ),
        (
            False,
            "nightly",
            "workflow_dispatch",
            "",
            "1.2.4",
            True,
            None,
            "version=1.2.4-nightly.20261211.42",
        ),
        (
            False,
            "nightly",
            "workflow_dispatch",
            "",
            "1.2.3",
            False,
            None,
            "isn't on main",
        ),
        (
            False,
            "nightly",
            "schedule",
            "",
            "1.2.3",
            True,
            "nightly-v1.2.4-nightly.20261210.41",
            "should_build=false",
        ),
    ],
)
def test_release_source_is_checked_before_the_builds(
    tmp_path: Path,
    dry: bool,
    channel: str,
    event: str,
    tag: str,
    engine: str,
    on_main: bool,
    existing_nightly: str | None,
    outcome: str,
) -> None:
    release = yaml.safe_load((WORKFLOWS / "desktop-release.yml").read_text())
    [validation] = [
        step["run"] for step in release["jobs"]["builds"]["steps"] if step.get("id") == "version"
    ]

    def git(*args: str) -> None:
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)

    git("init")
    git(
        "-c",
        "user.name=Atlas tests",
        "-c",
        "user.email=tests@example.invalid",
        "commit",
        "--allow-empty",
        "-m",
        "main",
    )
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    if existing_nightly:
        git("tag", existing_nightly)
    (tmp_path / "desktop").mkdir()
    (tmp_path / "desktop/package.json").write_text('{"version":"1.2.3"}')
    (tmp_path / "pyproject.toml").write_text(f'[project]\nversion = "{engine}"\n')
    if not on_main:
        git(
            "-c",
            "user.name=Atlas tests",
            "-c",
            "user.email=tests@example.invalid",
            "commit",
            "--allow-empty",
            "-m",
            "only on the branch",
        )
    outputs = tmp_path / "outputs"
    checked = subprocess.run(
        ["bash", "-e", "-c", validation],
        cwd=tmp_path,
        env={
            **os.environ,
            "DRY_RUN": str(dry).lower(),
            "CHANNEL": channel,
            "EVENT_NAME": event,
            "RELEASE_TAG": tag,
            "RUN_NUMBER": "42",
            "RUN_STARTED_AT": "2026-12-11T03:17:00Z",
            "GITHUB_OUTPUT": str(outputs),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    if "=" in outcome:
        assert checked.returncode == 0, checked.stdout + checked.stderr
        assert outcome in outputs.read_text().splitlines()
    else:
        assert checked.returncode == 1
        assert outcome in checked.stdout
        assert not outputs.exists()


def test_the_desktop_release_checks_its_notes_before_it_builds() -> None:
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
    packaging = (ROOT / "scripts" / "package-desktop.mjs").read_text()
    workflow = (WORKFLOWS / "desktop-release.yml").read_text()

    for build in ("native/mac/build-universal.sh", '"dotnet", ["publish"'):
        assert build in packaging, build
    assert "build-universal.sh" not in workflow
    assert "dotnet publish" not in workflow


def test_the_windows_helper_check_runs_the_helper_the_release_carries_on_each_chip() -> None:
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
    release = yaml.safe_load((WORKFLOWS / "desktop-release.yml").read_text())
    [pick] = [step for step in release["jobs"]["builds"]["steps"] if step.get("id") == "pick"]
    return json.loads(pick["env"]["BUILDS"])


def test_no_signing_secret_reaches_a_linux_build() -> None:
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
    assert not reaching
    signs = next(s for s in build["steps"] if s.get("name") == "Build signed packages")
    assert _value_on(signs["env"]["APPLE_ID"], "darwin") == "secret:APPLE_ID"
    assert _value_on(signs["env"]["CSC_LINK"], "darwin") == "secret:MAC_CSC_LINK"
    assert (
        _value_on(signs["env"]["MS_DESKTOP_CLIENT_ID"], "darwin") == "secret:MS_DESKTOP_CLIENT_ID"
    )


def test_the_app_ships_the_brands_face_and_what_others_serve_never_does() -> None:
    release = yaml.safe_load((WORKFLOWS / "desktop-release.yml").read_text())
    steps = release["jobs"]["build"]["steps"]

    def face(script: str) -> list[str | None]:
        return [
            step.get("env", {}).get("ATLAS_SATOSHI")
            for step in steps
            if f"--cwd desktop {script}" in str(step.get("run", ""))
        ]

    assert face("package") == ["required", "required"]
    assert face("web:build") == ["off"]
    assert "export ATLAS_SATOSHI=off && bun run web:build" in (ROOT / "Dockerfile").read_text()


def test_a_release_builds_and_publishes_windows() -> None:
    release = yaml.safe_load((WORKFLOWS / "desktop-release.yml").read_text())

    assert {"os": "windows-latest", "platform": "win32", "arch": "x64"} in _builds()
    assert "win32-x64" in release["jobs"]["promote"]["env"]["TARGETS"].split(",")


def test_an_arm_pcs_release_is_built_and_checked_on_an_arm_pc_and_published() -> None:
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
    release = yaml.safe_load((WORKFLOWS / "desktop-release.yml").read_text())
    steps = cast(list[dict[str, Any]], release["jobs"]["build"]["steps"])
    [verify] = [s for s in steps if s.get("name") == "Verify the Windows package"]
    lines = [line.strip() for line in verify["run"].splitlines()]
    signed = lines.index("if ($stamp.signed) {")

    assert all("Get-AuthenticodeSignature" not in line for line in lines[:signed])
    assert any("Get-AuthenticodeSignature" in line for line in lines[signed:])
    assert any("check-desktop-fuses.mjs" in line for line in lines)
    assert any("verify-desktop-package.py" in line for line in lines)


def test_every_package_is_checked_for_the_fuses_a_release_sets() -> None:
    # A package built with Electron's default fuses runs as Node under Atlas's name.
    release = yaml.safe_load((WORKFLOWS / "desktop-release.yml").read_text())
    steps = cast(list[dict[str, Any]], release["jobs"]["build"]["steps"])
    checks = {
        step["if"].split("'")[1]: step["run"]
        for step in steps
        if "verify-desktop-package.py" in str(step.get("run", ""))
    }

    assert set(checks) == {"darwin", "win32", "linux"}
    for platform, run in checks.items():
        assert re.search(r"check-desktop-fuses\.mjs ", run), platform


def test_a_dry_run_builds_its_own_commit_with_no_secret_and_publishes_nothing() -> None:
    release = yaml.safe_load((WORKFLOWS / "desktop-release.yml").read_text())
    jobs = cast(dict[str, dict[str, Any]], release["jobs"])
    build, steps = jobs["build"], cast(list[dict[str, Any]], jobs["build"]["steps"])
    [dry] = [s for s in steps if s.get("name") == "Build unsigned packages (dry run)"]
    [source] = [s for s in jobs["builds"]["steps"] if s.get("id") == "source"]
    [pick] = [s["run"] for s in jobs["builds"]["steps"] if s.get("id") == "pick"]

    inputs = release[True]["workflow_dispatch"]["inputs"]  # YAML 1.1 reads the key `on` as true
    assert inputs["dry_run"]["default"] is False
    assert inputs["channel"]["default"] == "stable"
    assert inputs["channel"]["options"] == ["stable", "nightly"]
    assert build["environment"] == "${{ !inputs.dry_run && 'desktop-signing' || '' }}"
    assert jobs["promote"]["environment"] == (
        "${{ needs.builds.outputs.channel == 'nightly' && 'desktop-nightly-release' "
        "|| 'desktop-release' }}"
    )
    assert source["with"]["ref"].startswith("${{ (inputs.dry_run ||")
    assert dry["if"] == "${{ inputs.dry_run }}"
    assert "secrets." not in yaml.safe_dump(dry)
    assert next(s for s in steps if s.get("name") == "Build signed packages")["if"] == (
        "${{ !inputs.dry_run }}"
    )
    assert jobs["promote"]["if"] == (
        "${{ !inputs.dry_run && needs.builds.outputs.should_build == 'true' }}"
    )
    assert (
        release["concurrency"]["group"]
        == "${{ inputs.dry_run && format('desktop-release-dry-run-{0}', github.ref) "
        "|| (github.event_name == 'schedule' || inputs.channel == 'nightly') "
        "&& 'desktop-release-nightly' || 'desktop-release' }}"
    )
    assert release["concurrency"]["cancel-in-progress"] == "${{ inputs.dry_run == true }}"
    assert 'b["platform"] == "darwin"' in pick


def test_nightly_release_publishes_to_nightly_channel_and_respects_pause_switch() -> None:
    release = yaml.safe_load((WORKFLOWS / "desktop-release.yml").read_text())
    triggers = release[True]
    assert "schedule" in triggers
    assert "PAUSE_NIGHTLY" in release["jobs"]["builds"]["if"]
    promote_steps = release["jobs"]["promote"]["steps"]
    publish_runs = [
        s["run"] for s in promote_steps if "publish_desktop.py" in str(s.get("run", ""))
    ]
    assert len(publish_runs) == 2
    assert all('--channel "$RELEASE_CHANNEL"' in run for run in publish_runs)
    gh_release = next(
        s for s in promote_steps if s.get("name") == "Publish installers to GitHub Releases"
    )
    assert "--prerelease" in gh_release["run"]


def test_desktop_packaging_excludes_tree_sitter_bash_native_prebuilds() -> None:
    packaging = (ROOT / "scripts" / "package-desktop.mjs").read_text()
    assert "npmRebuild: false" in packaging
    assert '"!**/node_modules/tree-sitter-bash/prebuilds/**"' in packaging
    assert '"!**/node_modules/tree-sitter-bash/build/**"' in packaging


def test_mac_release_notarizes_once_staples_both_and_packs_updater_zip_from_stapled_app() -> None:
    packaging = (ROOT / "scripts" / "package-desktop.mjs").read_text()
    assert "notarize: false" in packaging
    assert packaging.count('"notarytool", "submit"') == 1
    assert '["stapler", "staple", dmg]' in packaging
    assert '["stapler", "staple", appPath]' in packaging
    assert "prepackaged: appPath" in packaging
    assert 'Platform.MAC.createTarget(["zip"], Arch[arch])' in packaging
    assert "config: structuredClone(config)" in packaging
    assert packaging.count("structuredClone(config)") >= 2
