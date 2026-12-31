"""ci_changes picks the test jobs a pull request's change can affect, and runs every job when it
can't tell."""

import json
import subprocess
from pathlib import Path

import pytest
from ci_changes import SUITES, main, other_jobs_for, suites_for
from ci_jobs import JOBS, jobs_for
from selected_tests import SHARDS

EVERY_JOB = dict.fromkeys(JOBS, True)
EVERY_TEST_JOB = EVERY_JOB | {"formal": False, "dst": False, "mutation": False}


def test_a_change_to_docs_and_the_developers_skills_runs_no_test_job() -> None:
    changed = [
        "docs/flaky-tests.md",
        "docs/adr/2026-11-10-x.md",
        ".scratch/ci/notes.md",
        ".claude/skills/full-send/SKILL.md",
        ".claude/skills/poteto-mode/scripts/worktree-audit.sh",
        "AGENTS.md",
        "CONTRIBUTING.md",
        "atlas/tools/AGENTS.md",
        "infra/server/AGENTS.md",
    ]

    assert jobs_for(changed) == {
        "python-tests": False,
        "desktop": False,
        "real-app": False,
        "formal": False,
        "dst": False,
        "mutation": False,
    }


def test_the_notices_the_skill_import_tests_read_run_the_engines_tests() -> None:
    assert jobs_for(["THIRD_PARTY_NOTICES.md"]) == {
        "python-tests": True,
        "desktop": False,
        "real-app": True,
        "formal": False,
        "dst": False,
        "mutation": False,
    }


@pytest.mark.parametrize("guide", ["desktop/AGENTS.md", "desktop/native/contract.md"])
def test_markdown_in_the_desktop_runs_its_tests_whose_lint_formats_it(guide: str) -> None:
    assert jobs_for([guide])["desktop"]


def test_a_change_to_the_engines_side_alone_skips_the_desktops_tests() -> None:
    changed = [
        "atlas/tools/send.py",
        "tests/tools/test_send.py",
        "skills/pptx/SKILL.md",
        "config/default.yaml",
        "infra/server/profilectl.py",
        "cloud_computer/service.py",
        "docs/flaky-tests.md",
    ]

    assert jobs_for(changed) == {
        "python-tests": True,
        "desktop": False,
        "real-app": True,
        "formal": False,
        "dst": True,
        "mutation": False,
    }


def test_a_desktop_change_the_engines_tests_dont_read_skips_them() -> None:
    changed = [
        "desktop/src/renderer/components/Card.tsx",
        "desktop/src/renderer/App.tsx",
        "desktop/src/main/index.ts",
        "desktop/src/main/mac-files/index.ts",
        "desktop/src/shared/narrow.ts",
        "desktop/src/contract/guards.ts",
        "desktop/native/mac/Sources/main.swift",
        "desktop/tests/renderer/home.test.tsx",
        "desktop/AGENTS.md",
        "docs/flaky-tests.md",
    ]

    assert jobs_for(changed) == {
        "python-tests": False,
        "desktop": True,
        "real-app": True,
        "formal": False,
        "dst": False,
        "mutation": False,
    }


@pytest.mark.parametrize(
    "path",
    [
        pytest.param("desktop/src/renderer/app/settings/settings-parts.tsx", id="the app map test"),
        pytest.param(
            "desktop/src/renderer/app/routines/routine-templates.ts",
            id="the routine suggestions test reads New routine's templates",
        ),
        pytest.param("desktop/canvas/compile.mjs", id="the Canvas compiler"),
        pytest.param("desktop/src/canvas/kit/charts.tsx", id="the Canvas kit"),
        pytest.param("desktop/src/canvas/source.canvas.tsx", id="the Canvas source beside the kit"),
        pytest.param("desktop/src/contract/generated.ts", id="the generated contract"),
        pytest.param("desktop/package.json", id="the packages the Canvas compiler runs on"),
        pytest.param("desktop/bun.lock", id="their lockfile"),
        pytest.param("desktop/src/main/mac-commands/run.ts", id="the Mac commands' box"),
        pytest.param("desktop/src/main/mac-files/off-limits.ts", id="what it keeps off limits"),
        pytest.param("desktop/src/main/device/asks.ts", id="the device line's asks it loads"),
        pytest.param("desktop/tests/main/mac-commands-box.test.ts", id="the box's test"),
        pytest.param("desktop/tests/main/processes.ts", id="the processes the box's test loads"),
    ],
)
def test_a_desktop_file_the_engines_tests_read_runs_every_test_job(path: str) -> None:
    assert jobs_for([path, "desktop/src/main/index.ts"]) == EVERY_TEST_JOB


@pytest.mark.parametrize(
    "example",
    [
        "tests/api/card_outcome_examples.json",
        "tests/api/connector_catalogue.json",
        "cloud_computer/tests/tunnel_frames.json",
    ],
)
def test_an_example_file_the_desktops_tests_read_runs_them(example: str) -> None:
    assert jobs_for(["atlas/api/app.py", example])["desktop"]


@pytest.mark.parametrize(
    "path",
    [
        pytest.param(
            "cloud_computer/coding_agent/package-lock.json",
            id="the OpenCode the Mac installs, as an update PR bumps it",
        ),
        pytest.param("cloud_computer/coding_agent/package.json", id="its package"),
        pytest.param(
            "cloud_computer/coding_agent/skills/code-review/SKILL.md",
            id="the coding skills the app carries",
        ),
        pytest.param(
            "cloud_computer/tests/fake_opencode.py", id="the OpenCode the coding job tests run"
        ),
        pytest.param(
            "atlas/devices/off_limits.json", id="the places off-limits the Mac's Files shares"
        ),
    ],
)
def test_a_coding_agent_file_the_desktop_reads_runs_its_tests(path: str) -> None:
    assert jobs_for([path]) == EVERY_TEST_JOB | {"dst": path.startswith("atlas/")}


@pytest.mark.parametrize(
    "lockfile",
    ["cloud_computer/claude_code/package-lock.json", "cloud_computer/codex/package-lock.json"],
)
def test_the_users_own_coding_agents_lockfiles_are_the_engines_side_alone(lockfile: str) -> None:
    assert jobs_for([lockfile]) == {
        "python-tests": True,
        "desktop": False,
        "real-app": True,
        "formal": False,
        "dst": False,
        "mutation": False,
    }


def test_the_verify_atlas_skill_is_code_its_tests_cover() -> None:
    assert jobs_for([".claude/skills/verify-atlas/card_tour.py"]) == {
        "python-tests": True,
        "desktop": False,
        "real-app": True,
        "formal": False,
        "dst": False,
        "mutation": False,
    }


@pytest.mark.parametrize("path", ["scripts/install.sh", "scripts/install-unix/chrome.sh"])
def test_the_installer_runs_app_and_engine_checks_without_model_checking(path: str) -> None:
    assert jobs_for([path]) == EVERY_TEST_JOB


def test_a_bundled_skills_instructions_are_what_atlas_ships() -> None:
    assert jobs_for(["skills/pptx/AGENTS.md"])["python-tests"]


@pytest.mark.parametrize(
    "path", [".github/workflows/ci.yml", "scripts/check", "infra/verify-linux/smoke.sh", "Makefile"]
)
def test_a_path_it_doesnt_know_runs_every_job(path: str) -> None:
    assert jobs_for([path]) == EVERY_JOB


@pytest.mark.parametrize(
    "path", ["formal/card_group_press/CardGroupPress.tla", "formal/card_group_press/covers.json"]
)
def test_a_formal_models_change_runs_its_check_and_the_engines_tests(path: str) -> None:
    assert jobs_for([path]) == {
        "python-tests": True,
        "desktop": False,
        "real-app": True,
        "formal": True,
        "dst": False,
        "mutation": False,
    }


@pytest.mark.parametrize(
    "path",
    [
        "atlas/authority.py",
        "atlas/store/vault.py",
        "atlas/tools/action_decision/scope.py",
    ],
)
def test_a_critical_security_or_lifecycle_change_runs_mutation_and_dst(path: str) -> None:
    assert jobs_for([path]) == {
        "python-tests": True,
        "desktop": False,
        "real-app": True,
        "formal": False,
        "dst": True,
        "mutation": True,
    }


def test_the_simulation_harness_runs_dst_without_mutation() -> None:
    assert jobs_for(["tests/simulation/engine_sim.py"]) == {
        "python-tests": True,
        "desktop": False,
        "real-app": True,
        "formal": False,
        "dst": True,
        "mutation": False,
    }
    assert jobs_for(["scripts/run_dst.py"])["dst"]
    assert jobs_for(["scripts/mutate_diff.py"])["mutation"]


def test_the_tool_that_checks_the_models_runs_their_check() -> None:
    assert jobs_for(["scripts/formal.py"])["formal"]


def test_a_change_with_no_files_runs_every_job() -> None:
    assert jobs_for([]) == EVERY_JOB


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


def merge_of(root: Path, changed: dict[str, str]) -> None:
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.email", "test@example.com")
    git(root, "config", "user.name", "Test")
    (root / "README.md").write_text("Atlas\n")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "base")
    for rel, text in changed.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "the change")


def outputs(path: Path) -> dict[str, str]:
    return dict(line.split("=", 1) for line in path.read_text().splitlines())


def shards(path: Path) -> list[str]:
    return [shard["tests"] for shard in json.loads(outputs(path)["python-tests-shards"])]


EVERY_SHARD = [f"--shard={i}/{SHARDS}" for i in range(1, SHARDS + 1)]


def test_a_pull_request_writes_each_jobs_answer_for_its_jobs_to_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    merge_of(tmp_path, {"docs/notes.md": "notes\n"})
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "out"))

    main()

    assert outputs(tmp_path / "out") == {
        "python-tests": "false",
        "desktop": "false",
        "real-app": "false",
        "formal": "false",
        "dst": "false",
        "mutation": "false",
        "cloud-computer": "false",
        "mac-commands": "false",
        "windows-desktop": "false",
        "mac-desktop": "false",
        "native-helpers": "false",
        "other-jobs": "1",
        "python-tests-shards": "[]",
    }


def test_other_jobs_counts_only_enabled_linux_jobs() -> None:
    assert other_jobs_for({"desktop": False, "real-app": False, "formal": False}) == 1
    assert other_jobs_for({"desktop": False, "real-app": True, "formal": False}) == 2
    assert other_jobs_for({"desktop": True, "real-app": True, "formal": False}) == 10
    assert other_jobs_for({"desktop": True, "real-app": True, "formal": True}) == 14
    assert (
        other_jobs_for(
            {
                "desktop": True,
                "real-app": True,
                "formal": True,
                "dst": True,
                "mutation": True,
            }
        )
        == 16
    )


def test_a_pull_requests_engine_tests_run_only_the_files_its_change_reaches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    merge_of(tmp_path, {"tests/test_new.py": "def test_it():\n    pass\n"})
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "out"))

    main()

    assert outputs(tmp_path / "out")["python-tests"] == "true"
    assert shards(tmp_path / "out") == ["tests/test_new.py"]


def test_a_file_moved_into_the_docs_runs_the_jobs_its_old_place_did(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.email", "test@example.com")
    git(tmp_path, "config", "user.name", "Test")
    moved = tmp_path / "desktop" / "src" / "frames.ts"
    moved.parent.mkdir(parents=True)
    moved.write_text("export const frames = ['open', 'data', 'close'];\n" * 20)
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "base")
    (tmp_path / "docs").mkdir()
    git(tmp_path, "mv", "desktop/src/frames.ts", "docs/frames.ts")
    git(tmp_path, "commit", "-q", "-m", "the move")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "out"))

    main()

    assert outputs(tmp_path / "out")["desktop"] == "true"


@pytest.mark.parametrize("event", ["push", "merge_group"])
def test_a_push_to_main_or_a_queued_change_runs_every_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, event: str
) -> None:
    merge_of(tmp_path, {"docs/notes.md": "notes\n"})
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_EVENT_NAME", event)
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "out"))

    main()

    jobs = outputs(tmp_path / "out")
    assert {jobs[job] for job in JOBS} == {"true"}
    assert shards(tmp_path / "out") == EVERY_SHARD


def test_a_diff_it_cant_read_runs_every_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "not-a-repo").mkdir()
    monkeypatch.chdir(tmp_path / "not-a-repo")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "out"))

    main()

    jobs = outputs(tmp_path / "out")
    assert {jobs[job] for job in JOBS} == {"true"}
    assert shards(tmp_path / "out") == EVERY_SHARD


def test_a_merge_candidate_runs_the_cloud_computer_suite_only_for_a_change_to_it() -> None:
    assert suites_for(["cloud_computer/cloud_computer/browser.py"]) == {
        "cloud-computer": True,
        "mac-commands": False,
        "windows-desktop": False,
        "mac-desktop": False,
        "native-helpers": False,
    }
    assert suites_for(["infra/cloud-computer/provision.sh"])["cloud-computer"]
    assert suites_for(["scripts/check"])["cloud-computer"]
    assert not suites_for(["scripts/check_docs.py"])["cloud-computer"]


def test_a_merge_candidate_runs_the_mac_commands_check_only_for_a_change_to_them() -> None:
    assert suites_for(["desktop/src/main/mac-commands/run.ts"]) == {
        "cloud-computer": False,
        "mac-commands": True,
        "windows-desktop": True,
        "mac-desktop": True,
        "native-helpers": False,
    }
    assert suites_for(["desktop/tests/main/processes.ts"])["mac-commands"]


def test_a_merge_candidate_runs_native_helpers_only_for_a_change_to_them() -> None:
    assert suites_for(["desktop/native/mac/Sources/atlas-helper/main.swift"])["native-helpers"]
    assert suites_for([".github/workflows/helpers.yml"])["native-helpers"]
    assert suites_for([".github/workflows/ci.yml"])["native-helpers"]
    assert not suites_for(["atlas/harness/agent.py"])["native-helpers"]
    assert not suites_for(["desktop/src/renderer/App.tsx"])["native-helpers"]


@pytest.mark.parametrize(
    "path",
    [
        "desktop/src/renderer/app/Home.tsx",
        "atlas/harness/codex_program.py",
        "tests/api/card_outcome_examples.json",
        "cloud_computer/tests/tunnel_frames.json",
        ".github/actions/desktop-packages/action.yml",
        ".github/workflows/ci.yml",
        ".gitattributes",
        "scripts/package-desktop.mjs",
        "scripts/install.sh",
        "scripts/install-unix/main.sh",
    ],
)
def test_a_merge_candidate_runs_the_desktops_tests_on_windows_for_a_file_they_read(
    path: str,
) -> None:
    assert suites_for([path])["windows-desktop"]


@pytest.mark.parametrize(
    "path",
    [
        "desktop/src/renderer/app/Home.tsx",
        "atlas/harness/codex_program.py",
        "tests/api/card_outcome_examples.json",
        ".github/workflows/ci.yml",
        ".github/workflows/mac-desktop.yml",
        "scripts/install-unix/main.sh",
    ],
)
def test_a_merge_candidate_runs_the_desktops_tests_on_a_mac_for_a_file_they_read(
    path: str,
) -> None:
    assert suites_for([path])["mac-desktop"]


def test_a_pcs_line_endings_run_the_desktops_tests_on_a_pc_alone() -> None:
    found = suites_for([".gitattributes"])
    assert (found["windows-desktop"], found["mac-desktop"]) == (True, False)


@pytest.mark.parametrize(
    "path", ["atlas/harness/agent.py", "tests/test_config.py", "scripts/check_docs.py"]
)
def test_a_merge_candidate_skips_the_desktops_tests_on_windows_for_the_engine_alone(
    path: str,
) -> None:
    assert not suites_for([path])["windows-desktop"]
    assert not suites_for([path])["mac-desktop"]


def test_a_change_to_none_runs_no_suite() -> None:
    changed = ["atlas/harness/agent.py", "docs/notes.md"]
    assert suites_for(changed) == dict.fromkeys(SUITES, False)


def test_a_change_it_cant_read_runs_every_suite() -> None:
    assert suites_for(None) == dict.fromkeys(SUITES, True)


def test_a_merge_candidate_runs_every_job_and_the_suites_its_change_touches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    merge_of(tmp_path, {"cloud_computer/cloud_computer/browser.py": "x = 1\n"})
    base = subprocess.run(
        ["git", "rev-parse", "HEAD^1"], cwd=tmp_path, capture_output=True, text=True, check=True
    ).stdout.strip()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_EVENT_NAME", "merge_group")
    monkeypatch.setenv("MERGE_BASE", base)
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "out"))

    main()

    found = outputs(tmp_path / "out")
    assert all(found[job] == "true" for job in JOBS if job not in ("formal", "mutation"))
    assert found["formal"] == "false"
    assert found["mutation"] == "false"
    assert found["dst"] == "true"
    assert shards(tmp_path / "out") == EVERY_SHARD
    assert (found["cloud-computer"], found["mac-commands"], found["windows-desktop"]) == (
        "true",
        "false",
        "false",
    )


def test_a_merge_candidate_runs_formal_when_a_model_or_unknown_file_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    merge_of(tmp_path, {"formal/money/Money.tla": "---- MODULE Money ----\n====\n"})
    base = subprocess.run(
        ["git", "rev-parse", "HEAD^1"], cwd=tmp_path, capture_output=True, text=True, check=True
    ).stdout.strip()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_EVENT_NAME", "merge_group")
    monkeypatch.setenv("MERGE_BASE", base)
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "out"))

    main()

    assert outputs(tmp_path / "out")["formal"] == "true"


def test_a_merge_candidate_whose_base_cant_be_read_runs_every_suite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    merge_of(tmp_path, {"docs/notes.md": "notes\n"})
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_EVENT_NAME", "merge_group")
    monkeypatch.setenv("MERGE_BASE", "0" * 40)
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "out"))

    main()

    found = outputs(tmp_path / "out")
    assert found["formal"] == "true"
    assert {found[suite] for suite in SUITES} == {"true"}
