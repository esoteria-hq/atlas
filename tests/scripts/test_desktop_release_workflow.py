"""The desktop release workflow: it builds only a tag on main, checks its notes before it builds,
builds each native helper once, and gives its signing secrets only to the step that signs, and none
to a Linux build."""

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

    assert holding == [("build", "Build signed packages")]
    [signs] = [
        step for step in jobs["build"]["steps"] if step.get("name") == "Build signed packages"
    ]
    assert set(signs["env"]) == {
        "CSC_LINK",
        "CSC_KEY_PASSWORD",
        "APPLE_ID",
        "APPLE_APP_SPECIFIC_PASSWORD",
        "APPLE_TEAM_ID",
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


def test_no_signing_secret_reaches_a_linux_build() -> None:
    # A Linux AppImage has no code signature, and its build runs the same outside code as any.
    release = yaml.safe_load((WORKFLOWS / "desktop-release.yml").read_text())
    build = release["jobs"]["build"]
    platforms = {entry["platform"] for entry in build["strategy"]["matrix"]["include"]}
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
