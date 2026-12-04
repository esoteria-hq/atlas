"""PR smoke may use only the exact desktop build that passed the base's merge-queue run."""

import hashlib
import json
import stat
import zipfile
from io import BytesIO
from pathlib import Path
from typing import Any

import ci_smoke_build
import pytest
import yaml

GITHUB_SLUG = "esoteria-hq/atlas"
BASE = "69693096c315a29d0a3cdc15b122bf88c08bf0f8"
HEAD = "39ddb1c8cbeb3a817fdfc09f93b0cd3a331c1b14"
KEY = "smoke-desktop-v1-matched"


def build_archive(*, extra: zipfile.ZipInfo | None = None, complete: bool = True) -> bytes:
    data = BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        files = ci_smoke_build.BUILT_FILES.copy()
        if not complete:
            files.remove("preload/index.js")
        for path in sorted(files):
            archive.writestr(path, b"compiled")
        if extra is not None:
            archive.writestr(extra, b"unexpected")
    return data.getvalue()


@pytest.fixture
def checkout(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> dict[str, Any]:
    bundle = build_archive()
    run: dict[str, Any] = {
        "head_sha": BASE,
        "head_repository": {"full_name": GITHUB_SLUG},
        "head_branch": "gh-readonly-queue/main/pr-39-75254068",
        "event": "merge_group",
        "status": "completed",
        "conclusion": "success",
        "id": 47229080657,
        "run_attempt": 2,
    }
    artifact: dict[str, Any] = {
        "name": f"{KEY}-attempt-2",
        "id": 15785698249,
        "size_in_bytes": len(bundle),
        "digest": "sha256:" + hashlib.sha256(bundle).hexdigest(),
        "expired": False,
        "workflow_run": {"id": run["id"], "head_sha": BASE},
    }
    monkeypatch.chdir(tmp_path)
    Path("desktop").mkdir()
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "output"))
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    monkeypatch.setenv("GITHUB_BASE_REF", "main")
    monkeypatch.setenv("GITHUB_REPOSITORY", GITHUB_SLUG)
    monkeypatch.setenv("GITHUB_SHA", HEAD)
    monkeypatch.setenv("PR_BASE_SHA", BASE)
    monkeypatch.setattr(ci_smoke_build, "artifact_key", lambda: KEY)

    def reply(*command: str, timeout: float = ci_smoke_build.RESTORE_SECONDS) -> bytes:
        assert 0 < timeout <= ci_smoke_build.RESTORE_SECONDS
        query = command[-1]
        if command[0] == "git":
            return f"{HEAD}\n{BASE}\n".encode()
        assert query.startswith(f"repos/{GITHUB_SLUG}/")
        if "/workflows/ci.yml/runs" in query:
            assert f"event=merge_group&status=success&head_sha={BASE}" in query
            return json.dumps({"workflow_runs": [run]}).encode()
        if f"/runs/{run['id']}/artifacts" in query:
            assert f"name={KEY}-attempt-2" in query
            return json.dumps({"artifacts": [artifact]}).encode()
        assert query.endswith(f"/actions/artifacts/{artifact['id']}/zip")
        return bundle

    monkeypatch.setattr(ci_smoke_build, "_read", reply)
    return {"run": run, "artifact": artifact}


def test_the_successful_base_attempt_supplies_a_complete_build(checkout: dict[str, Any]) -> None:
    ci_smoke_build.main("restore")

    assert Path("output").read_text() == "restored=true\n"
    assert (ci_smoke_build.OUT / "main/index.js").read_bytes() == b"compiled"


@pytest.mark.parametrize(
    ("which", "field", "value"),
    [
        ("run", "conclusion", "failure"),
        ("run", "event", "pull_request"),
        ("run", "head_sha", HEAD),
        ("artifact", "expired", True),
        ("artifact", "name", f"{KEY}-attempt-1"),
        ("artifact", "workflow_run", {"id": 47229080658, "head_sha": BASE}),
        ("artifact", "digest", "sha256:wrong"),
    ],
)
def test_incompatible_or_unverified_archives_leave_a_clean_checkout(
    checkout: dict[str, Any], which: str, field: str, value: Any
) -> None:
    checkout[which][field] = value

    ci_smoke_build.main("restore")

    assert not Path("output").exists()
    assert not ci_smoke_build.OUT.exists()


def test_a_merge_group_always_builds_cold(
    checkout: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GITHUB_EVENT_NAME", "merge_group")

    ci_smoke_build.main("restore")

    assert not Path("output").exists()
    assert not ci_smoke_build.OUT.exists()


@pytest.mark.parametrize("filename", ["../outside", "/absolute", "symlink", "incomplete"])
def test_unexpected_or_incomplete_archive_never_creates_output(
    tmp_path: Path, filename: str
) -> None:
    destination = tmp_path / "build"
    destination.mkdir()
    extra = zipfile.ZipInfo(filename)
    if filename == "symlink":
        extra.external_attr = (stat.S_IFLNK | 0o777) << 16
    data = build_archive(complete=False) if filename == "incomplete" else build_archive(extra=extra)

    with pytest.raises(ValueError, match="invalid path|expected build"):
        ci_smoke_build._unpack(  # pyright: ignore[reportPrivateUsage] - verify partial output is never accepted
            data, "sha256:" + hashlib.sha256(data).hexdigest(), destination / "out"
        )

    assert not list(destination.iterdir())


def test_workflow_only_reuses_pr_builds_and_publishes_merge_group_builds() -> None:
    real_app = yaml.safe_load(Path(".github/workflows/ci.yml").read_text())["jobs"]["real-app"]
    steps = {step["id"]: step for step in real_app["steps"] if "id" in step}
    restore = steps["main-desktop"]
    smoke = steps["timing_test"]
    producer = steps["desktop-build"]
    assert "github.event_name == 'pull_request'" in restore["if"]
    assert "github.event_name == 'merge_group'" in producer["if"]
    assert steps["timing_test"]["env"]["NO_BUILD"] == (
        "${{ steps.main-desktop.outputs.restored == 'true' && '1' || '' }}"
    )
    assert 'if [[ -z "$NO_BUILD" ]]; then\n  rm -rf -- desktop/out\nfi' in smoke["run"]
    assert "infra/verify-linux/smoke.sh" in smoke["run"]
