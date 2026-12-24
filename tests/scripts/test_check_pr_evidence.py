import json
import os
import subprocess
from pathlib import Path

from check_pr_evidence import REPO, ROOT, local_verify_warning, problems

RUN = "Run `2026-11-08-06-06-54-11338`, `up --fixture productivity`: the reply stayed dismissed."


def test_an_engine_change_without_a_run_or_a_reason_fails_and_names_the_files() -> None:
    [problem] = problems(["atlas/approvals/decide.py", "tests/test_x.py"], "## Why\nA fix.\n")

    assert "atlas/approvals/decide.py" in problem
    assert "tests/test_x.py" not in problem
    assert "Nothing to drive:" in problem


def test_a_verify_atlas_run_id_proves_the_change() -> None:
    assert problems(["atlas/approvals/decide.py"], f"## Driven in the real app\n{RUN}\n") == []


def test_a_stated_reason_stands_in_for_a_run() -> None:
    body = "Nothing to drive: the change waits on a real cloud computer, which no run can reach.\n"

    assert problems(["cloud_computer/service/tasks.py"], body) == []


def test_a_reason_line_with_no_reason_does_not_count() -> None:
    assert len(problems(["desktop/src/renderer/App.tsx"], "Nothing to drive:\n")) == 1
    assert len(problems(["desktop/src/renderer/App.tsx"], "Nothing to drive: n/a\n")) == 1


def test_the_templates_hidden_hints_prove_nothing() -> None:
    template = (ROOT / ".github" / "pull_request_template.md").read_text()
    hidden = "<!-- Run `2026-11-08-06-06-54-11338` -->\n"

    assert len(problems(["atlas/approvals/decide.py"], template)) == 1
    assert len(problems(["atlas/approvals/decide.py"], hidden)) == 1


def test_every_part_users_see_or_atlas_runs_needs_proof() -> None:
    for path in (
        "atlas/harness/chat_prompt.txt",
        "desktop/src/main/index.ts",
        "desktop/native/mac/Sources/main.swift",
        "desktop/canvas/kit.ts",
        "desktop/web/index.html",
        "cloud_computer/service/browser.py",
        "skills/account-research/SKILL.md",
        "config/models.yaml",
    ):
        assert len(problems([path], "")) == 1, path


def test_tests_docs_scripts_ci_and_area_guides_need_no_proof() -> None:
    changed = [
        "tests/api/test_open_items.py",
        "desktop/tests/renderer/docs.test.tsx",
        "cloud_computer/tests/test_browser_proxy.py",
        "docs/flaky-tests.md",
        "atlas/tools/AGENTS.md",
        "desktop/AGENTS.md",
        "scripts/check",
        ".github/workflows/ci.yml",
        ".claude/skills/full-send/SKILL.md",
        "infra/server/README.md",
        "CONTRIBUTING.md",
    ]

    assert problems(changed, "") == []


def test_a_coding_agents_new_version_needs_a_real_coding_job_not_a_reason() -> None:
    reason = "Nothing to drive: an update has nothing the user sees beyond the coding job.\n"

    for lockfile in (
        "cloud_computer/coding_agent/package-lock.json",
        "cloud_computer/claude_code/package-lock.json",
        "cloud_computer/codex/package-lock.json",
    ):
        [problem] = problems([lockfile, lockfile.replace("-lock", "")], reason)
        assert lockfile in problem
        assert "coding job" in problem


def test_a_coding_jobs_run_id_proves_a_coding_agents_new_version() -> None:
    changed = [
        "cloud_computer/coding_agent/package.json",
        "cloud_computer/coding_agent/package-lock.json",
    ]

    assert problems(changed, f"## Driven in the real app\n{RUN}\n") == []


SHA = "5ad67545dfe34c8b3e46dc9c904ecfecfef7e732"
BEFORE_R = "2026-11-08-06-00-00-1"
R = "2026-11-08-06-06-54-11338"
PICTURE = "![{0}](https://github.com/" + REPO + "/raw/" + SHA + "/{0}.png)"
BEFORE_AND_AFTER = (
    "## Before and after\n"
    f"Before, on main: {PICTURE.format(f'{BEFORE_R}/home/today')}\n"
    f"After: {PICTURE.format(f'{R}/home/today')}\n"
)


def test_a_screen_change_driven_without_pictures_fails_and_says_how_to_publish_them() -> None:
    [problem] = problems(["desktop/src/renderer/app/Home.tsx"], f"{RUN}\n")

    assert "desktop/src/renderer/app/Home.tsx" in problem
    assert "Before and after" in problem
    assert "publish" in problem
    assert "Nothing to show:" in problem


def test_published_before_and_after_pictures_prove_a_screen_change() -> None:
    body = f"## Driven in the real app\n{RUN}\n\n{BEFORE_AND_AFTER}"

    assert problems(["desktop/src/renderer/app/Home.tsx"], body) == []
    assert problems(["desktop/web/main.tsx"], body) == []


def test_a_gif_counts_as_a_picture_and_a_table_layout_counts() -> None:
    gif = PICTURE.format(f"{R}/home/after").replace(".png", ".gif")
    body = (
        f"{RUN}\n## Before and after\n| Before | After |\n|---|---|\n"
        f"| {PICTURE.format(f'{BEFORE_R}/home/before')} | {gif} |\n"
    )

    assert problems(["desktop/src/renderer/app/Home.tsx"], body) == []


def test_two_pictures_from_the_same_run_do_not_count_as_before_and_after() -> None:
    other_sha = "1" * 40
    same_commit = (
        f"{RUN}\n## Before and after\n"
        f"{PICTURE.format(f'{R}/home/before')}\n"
        f"{PICTURE.format(f'{R}/home/after')}\n"
    )
    different_commit = (
        f"{RUN}\n## Before and after\n"
        f"{PICTURE.format(f'{R}/home/before')}\n"
        f"{PICTURE.replace(SHA, other_sha).format(f'{R}/home/after')}\n"
    )

    encoded_traversal = (
        f"{RUN}\n## Before and after\n"
        f"{PICTURE.format(f'{R}/home/after')}\n"
        f"{PICTURE.format(f'{BEFORE_R}/%2e%2e/{R}/home/before')}\n"
    )

    for body in (same_commit, different_commit, encoded_traversal):
        [problem] = problems(["desktop/src/renderer/app/Home.tsx"], body)
        assert R in problem
        assert "two separate runs" in problem
        assert "Nothing to show:" in problem


def test_one_picture_or_pictures_elsewhere_do_not_count() -> None:
    one = f"{RUN}\n## Before and after\n{PICTURE.format(f'{R}/home/after')}\n"
    elsewhere = f"{RUN}\n## Tests\n{PICTURE.format(f'{R}/a')}\n{PICTURE.format(f'{R}/b')}\n"
    both = f"{PICTURE.format(f'{R}/a')} {PICTURE.format(f'{R}/b')}"
    hidden = f"{RUN}\n## Before and after\n<!-- {both} -->\n"

    for body in (one, elsewhere, hidden):
        assert len(problems(["desktop/src/renderer/app/Home.tsx"], body)) == 1, body


def test_only_pictures_published_into_this_repo_count() -> None:
    body = (
        f"{RUN}\n## Before and after\n"
        "![before](https://i.imgur.com/abc.png)\n"
        "![after](.verify/2026-11-08-06-06-54-11338/evidence/home/today.png)\n"
    )

    assert len(problems(["desktop/src/renderer/app/Home.tsx"], body)) == 1


def test_a_stated_reason_stands_in_for_pictures() -> None:
    reason = "Nothing to show: a renderer refactor; every screen looks as it did.\n"

    home = ["desktop/src/renderer/app/Home.tsx"]

    assert problems(home, f"{RUN}\n{reason}") == []
    assert len(problems(home, f"{RUN}\nNothing to show: n/a\n")) == 1


def test_a_change_with_nothing_to_drive_needs_no_pictures() -> None:
    reason = "Nothing to drive: the screen shows only with a real Google account signed in.\n"

    assert problems(["desktop/src/renderer/app/Home.tsx"], reason) == []


def test_changes_off_the_screens_need_no_pictures() -> None:
    changed = [
        "atlas/approvals/decide.py",
        "desktop/src/main/index.ts",
        "desktop/tests/renderer/home.test.tsx",
    ]

    assert problems(changed, f"{RUN}\n") == []


def test_pictures_from_another_repo_or_outside_a_run_do_not_count() -> None:
    other = BEFORE_AND_AFTER.replace(REPO, "someone/else")
    no_run = (
        "## Before and after\n"
        f"![a](https://github.com/{REPO}/raw/{SHA}/docs/a.png)\n"
        f"![b](https://github.com/{REPO}/raw/{SHA}/docs/b.png)\n"
    )

    for body in (other, no_run):
        assert len(problems(["desktop/src/renderer/app/Home.tsx"], f"{RUN}\n{body}")) == 1, body


def test_a_cases_nothing_to_drive_line_does_not_excuse_a_driven_screen_change() -> None:
    body = f"{RUN}\n- Nothing to drive: the Slack case needs a real workspace signed in.\n"

    assert len(problems(["desktop/src/renderer/app/Home.tsx"], body)) == 1


def test_pictures_in_a_code_block_do_not_count() -> None:
    body = f"{RUN}\n## Before and after\n```\n{BEFORE_AND_AFTER}```\n"

    assert len(problems(["desktop/src/renderer/app/Home.tsx"], body)) == 1


def test_the_canvas_kit_and_canvas_compiler_are_screens() -> None:
    assert len(problems(["desktop/src/canvas/kit/Table.tsx"], f"{RUN}\n")) == 1
    assert len(problems(["desktop/canvas/compile.mjs"], f"{RUN}\n")) == 1
    assert problems(["desktop/canvas/compile.mjs"], f"{RUN}\n{BEFORE_AND_AFTER}") == []
    assert problems(["desktop/canvas/tests/compile.test.ts"], "") == []


def test_pictures_in_any_kind_of_code_do_not_count() -> None:
    tilde = f"{RUN}\n## Before and after\n~~~\n{BEFORE_AND_AFTER}~~~\n"
    in_list = f"  ```\n  {H}\n  {N}\n  ```"
    indented = f"{RUN}\n## Before and after\n- shots:\n{in_list}\n"
    inline = (
        f"{RUN}\n## Before and after\n`{PICTURE.format(f'{R}/a')}` `{PICTURE.format(f'{R}/b')}`\n"
    )

    for body in (tilde, indented, inline):
        assert len(problems(["desktop/src/renderer/app/Home.tsx"], body)) == 1, body


def test_one_picture_with_a_suffix_does_not_count_twice() -> None:
    one = PICTURE.format(f"{R}/a")
    for twice in (one.replace(".png)", ".png#x.png)"), one.replace(".png)", ".png?x.png)")):
        body = f"{RUN}\n## Before and after\n{one}\n{twice}\n"
        assert len(problems(["desktop/src/renderer/app/Home.tsx"], body)) == 1, body


def test_a_top_level_before_and_after_heading_counts() -> None:
    body = f"{RUN}\n{BEFORE_AND_AFTER.replace('## Before', '# Before')}"

    assert problems(["desktop/src/renderer/app/Home.tsx"], body) == []


H = PICTURE.format(f"{BEFORE_R}/home/before")
N = PICTURE.format(f"{R}/home/after")
HOME = ["desktop/src/renderer/app/Home.tsx"]


def test_pictures_github_would_show_as_text_do_not_count() -> None:
    url = H[H.index("(") + 1 : -1]
    for section in (
        f"```\n{H}\n{N}\n",
        f"``{H}`` ``{N}``",
        f"````\n```\n{H}\n{N}\n```\n````",
        f"`{H}\n{N}`",
        f"\\{H}\n\\{N}",
        f'<img data-src="{url}"> <img data-src="{url.replace("before", "after")}">',
    ):
        body = f"{RUN}\n## Before and after\n{section}\n"
        assert len(problems(HOME, body)) == 1, body


def test_one_picture_spelled_two_ways_counts_once() -> None:
    for twice in (H.replace("/home/", "/home/./"), H.replace(REPO, REPO.upper())):
        body = f"{RUN}\n## Before and after\n{H}\n{twice}\n"
        assert len(problems(HOME, body)) == 1, body


def test_pictures_github_shows_count_however_they_are_written() -> None:
    url = H[H.index("(") + 1 : -1]
    after = N[N.index("(") + 1 : -1]
    for section in (
        f"![Home [before]]({url})\n![Home [after]]({after})",
        f"![b](<{url}>)\n![a](<{after}>)",
        f"![b][1]\n![a][2]\n\n[1]: {url}\n[2]: {after}",
    ):
        body = f"{RUN}\n## Before and after\n{section}\n"
        assert problems(HOME, body) == [], body
    stray = f"{RUN}\nRemoved the stray `<!--` from the template.\n\n{BEFORE_AND_AFTER}"
    indented = f"{RUN}\n   {BEFORE_AND_AFTER}"
    assert problems(HOME, stray) == []
    assert problems(HOME, indented) == []


def test_a_stray_comment_opener_in_code_hides_nothing_github_shows() -> None:
    stray = "Fixed the stray `<!--` in the template.\n"
    reason = "Nothing to show: a renderer refactor; every screen looks as it did.\n"

    assert problems(HOME, f"{stray}{RUN}\n{BEFORE_AND_AFTER}") == []
    assert problems(HOME, f"{stray}{RUN}\n{reason}") == []
    assert problems(["atlas/approvals/decide.py"], f"{stray}{RUN}\n") == []


def test_a_bold_before_and_after_heading_counts() -> None:
    body = f"{RUN}\n{BEFORE_AND_AFTER.replace('## Before and after', '## **Before and after**')}"

    assert problems(HOME, body) == []


def test_a_run_id_or_reason_in_a_comment_inside_html_proves_nothing() -> None:
    for body in (
        "<details>\n<summary>Evidence</summary>\n<!-- Run 2026-11-18-13-11-07-20 -->\n</details>\n",
        "<details>\n<summary>Evidence</summary>\n<!--\n"
        "Nothing to drive: waits on a real Gmail account\n-->\n</details>\n",
        "<div><!-- 2026-11-18-13-11-07-20 --></div>\n",
    ):
        assert len(problems(["atlas/approvals/decide.py"], body)) == 1, body


def test_words_after_a_comment_still_show() -> None:
    body = "<!-- note --> Nothing to drive: waits on a real Gmail account\n"

    assert problems(["atlas/approvals/decide.py"], body) == []


def test_a_published_pictures_link_names_its_run() -> None:
    picture = "![b]" + H[H.index("(") :]

    assert problems(["atlas/approvals/decide.py"], f"{picture}\n") == []


def test_local_verify_warning_ignores_non_driven_files(tmp_path: Path) -> None:
    assert local_verify_warning(tmp_path, ["tests/test_x.py", "docs/design.md"]) is None


def test_local_verify_warning_flags_driven_edit_without_a_verify_run(tmp_path: Path) -> None:
    target = tmp_path / "atlas" / "approvals" / "decide.py"
    target.parent.mkdir(parents=True)
    target.write_text("x = 1\n")
    (tmp_path / ".verify" / "kept" / "dev").mkdir(parents=True)
    (tmp_path / ".verify" / "2026-12-24-18-00-00-99").mkdir(parents=True)

    warning = local_verify_warning(tmp_path, ["atlas/approvals/decide.py"])

    assert warning is not None
    assert "atlas/approvals/decide.py" in warning
    assert "verify-atlas" in warning


def test_local_verify_warning_flags_edit_newer_than_latest_run(tmp_path: Path) -> None:
    run_dir = tmp_path / ".verify" / "linux" / "2026-12-24-17-04-23-35" / "evidence"
    run_dir.mkdir(parents=True)
    shot = run_dir / "home.png"
    shot.write_bytes(b"png")
    os.utime(shot, (1000, 1000))

    target = tmp_path / "desktop" / "canvas" / "compile.mjs"
    target.parent.mkdir(parents=True)
    target.write_text("export const x = 1;\n")
    os.utime(target, (2000, 2000))

    warning = local_verify_warning(tmp_path, ["desktop/canvas/compile.mjs"])

    assert warning is not None
    assert "2026-12-24-17-04-23-35" in warning
    assert "desktop/canvas/compile.mjs" in warning


def test_local_verify_warning_passes_when_verify_run_is_newer_than_edit(tmp_path: Path) -> None:
    target = tmp_path / "atlas" / "approvals" / "decide.py"
    target.parent.mkdir(parents=True)
    target.write_text("x = 1\n")
    os.utime(target, (1000, 1000))

    for run_root in (
        tmp_path / ".verify" / "2026-12-24-18-00-00-42",
        tmp_path / ".verify" / "linux" / "2026-12-24-18-05-00-35",
    ):
        shot = run_root / "evidence" / "after.png"
        shot.parent.mkdir(parents=True)
        shot.write_bytes(b"png")
        os.utime(shot, (2000, 2000))
        assert local_verify_warning(tmp_path, ["atlas/approvals/decide.py"]) is None
        shot.unlink()


def test_local_verify_warning_handles_deleted_driven_file(tmp_path: Path) -> None:
    run_dir = tmp_path / ".verify" / "2026-12-24-18-00-00-42" / "logs"
    run_dir.mkdir(parents=True)
    log = run_dir / "engine.log"
    log.write_text("ok\n")
    os.utime(log, (1500, 1500))

    assert local_verify_warning(tmp_path, ["atlas/old.py"], deleted_mtime=1000.0) is None
    warning = local_verify_warning(tmp_path, ["atlas/old.py"], deleted_mtime=2000.0)
    assert warning is not None
    assert "atlas/old.py" in warning


def _make_hook_repo(tmp_path: Path, check_exit: int = 0) -> tuple[Path, Path]:
    repo = tmp_path / "repo"
    repo.mkdir()

    def git(*args: str) -> None:
        subprocess.run(
            ["git", *args],
            cwd=repo,
            check=True,
            capture_output=True,
            env={
                **os.environ,
                "GIT_AUTHOR_NAME": "Test",
                "GIT_AUTHOR_EMAIL": "test@example.com",
                "GIT_COMMITTER_NAME": "Test",
                "GIT_COMMITTER_EMAIL": "test@example.com",
            },
        )

    git("init", "-b", "main")
    (repo / "atlas").mkdir()
    (repo / "atlas" / "mod.py").write_text("x = 1\n")
    (repo / "tests").mkdir()
    (repo / "tests" / "test_mod.py").write_text("assert True\n")
    (repo / "scripts").mkdir()
    check_script = repo / "scripts" / "check"
    check_script.write_text(f"#!/usr/bin/env bash\nexit {check_exit}\n")
    check_script.chmod(0o755)
    (repo / "scripts" / "check_pr_evidence.py").write_text(
        (ROOT / "scripts" / "check_pr_evidence.py").read_text()
    )
    hook = repo / ".claude" / "hooks" / "stop-runs-changed-checks.sh"
    hook.parent.mkdir(parents=True)
    hook.write_text((ROOT / ".claude" / "hooks" / "stop-runs-changed-checks.sh").read_text())
    hook.chmod(0o755)
    git("add", ".")
    git("commit", "-m", "base")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    return repo, hook


def test_stop_hook_warns_when_driven_file_has_no_fresh_verify_run(tmp_path: Path) -> None:
    repo, hook = _make_hook_repo(tmp_path)
    payload = json.dumps({"cwd": str(repo), "session_id": "test-session"})

    subprocess.run([str(hook), "turn-start"], input=payload, text=True, check=True)
    (repo / "tests" / "test_mod.py").write_text("assert 1 == 1\n")
    non_driven = subprocess.run(
        [str(hook), "stop"], input=payload, text=True, capture_output=True, check=False
    )
    assert non_driven.returncode == 0
    assert non_driven.stdout.strip() == ""

    subprocess.run([str(hook), "turn-start"], input=payload, text=True, check=True)
    (repo / "atlas" / "mod.py").write_text("x = 2\n")
    stale = subprocess.run(
        [str(hook), "stop"], input=payload, text=True, capture_output=True, check=False
    )
    assert stale.returncode == 0
    msg = json.loads(stale.stdout)["systemMessage"]
    assert "verify-atlas" in msg
    assert "atlas/mod.py" in msg

    subprocess.run([str(hook), "turn-start"], input=payload, text=True, check=True)
    (repo / "atlas" / "mod.py").write_text("x = 3\n")
    edit_mtime = (repo / "atlas" / "mod.py").stat().st_mtime
    shot = repo / ".verify" / "linux" / "2026-12-24-18-30-00-35" / "evidence" / "ok.png"
    shot.parent.mkdir(parents=True)
    shot.write_bytes(b"png")
    os.utime(shot, (edit_mtime + 10, edit_mtime + 10))
    fresh = subprocess.run(
        [str(hook), "stop"], input=payload, text=True, capture_output=True, check=False
    )
    assert fresh.returncode == 0
    assert fresh.stdout.strip() == ""


def test_stop_hook_blocks_without_verify_warning_when_checks_fail(tmp_path: Path) -> None:
    repo, hook = _make_hook_repo(tmp_path, check_exit=1)
    payload = json.dumps({"cwd": str(repo), "session_id": "fail-session"})

    subprocess.run([str(hook), "turn-start"], input=payload, text=True, check=True)
    (repo / "atlas" / "mod.py").write_text("x = 2\n")
    failed = subprocess.run(
        [str(hook), "stop"], input=payload, text=True, capture_output=True, check=False
    )
    assert failed.returncode == 2
    assert failed.stdout.strip() == ""


def test_stop_hook_clears_warning_after_verify_on_uncommitted_delete_and_rename(
    tmp_path: Path,
) -> None:
    repo, hook = _make_hook_repo(tmp_path)
    payload = json.dumps({"cwd": str(repo), "session_id": "delete-session"})

    subprocess.run([str(hook), "turn-start"], input=payload, text=True, check=True)
    (repo / "atlas" / "mod.py").unlink()
    parent_mtime = (repo / "atlas").stat().st_mtime
    shot = repo / ".verify" / "linux" / "2026-12-24-18-40-00-35" / "evidence" / "ok.png"
    shot.parent.mkdir(parents=True)
    shot.write_bytes(b"png")
    os.utime(shot, (parent_mtime + 10, parent_mtime + 10))
    fresh = subprocess.run(
        [str(hook), "stop"], input=payload, text=True, capture_output=True, check=False
    )
    assert fresh.returncode == 0
    assert fresh.stdout.strip() == ""

    os.utime(shot, (parent_mtime - 10, parent_mtime - 10))
    subprocess.run([str(hook), "turn-start"], input=payload, text=True, check=True)
    (repo / "atlas" / "moved.py").write_text("x = 2\n")
    os.utime(repo / "atlas" / "moved.py", (parent_mtime - 20, parent_mtime - 20))
    stale = subprocess.run(
        [str(hook), "stop"], input=payload, text=True, capture_output=True, check=False
    )
    assert stale.returncode == 0
    assert "verify-atlas" in json.loads(stale.stdout)["systemMessage"]
