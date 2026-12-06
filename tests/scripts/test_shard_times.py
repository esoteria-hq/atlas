"""The file times CI deals its test shards by: a full run's when `changes` reached some, put over
the committed files in every shard, and otherwise the committed files, which the run says."""

import json
from pathlib import Path

import pytest
import shard_times


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A checkout's two committed times files, as shard_times finds them."""
    engine = tmp_path / "tests" / "durations.json"
    desktop = tmp_path / "desktop" / "tests" / "bun-durations.json"
    for path, text in ((engine, '{"tests/test_a.py": 9.0}'), (desktop, '{"files": {}}')):
        path.parent.mkdir(parents=True)
        path.write_text(text)
    (tmp_path / "tests" / "test_a.py").write_text("")
    (tmp_path / "desktop" / "tests" / "a.test.ts").write_text("")
    monkeypatch.setattr(shard_times, "FILES", {"engine.json": engine, "desktop.json": desktop})
    return tmp_path


def kept(folder: Path) -> Path:
    """A folder as test-times.yml keeps it: both files, and whose times they are."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "engine.json").write_text('{"tests/test_a.py": 1.0}')
    (folder / "desktop.json").write_text('{"files": {"tests/a.test.ts": 5}}')
    (folder / "source.txt").write_text("merge-queue run 7 of abc\n")
    return folder


def test_a_full_runs_times_deal_every_shard_and_the_run_says_whose(repo: Path) -> None:
    folder = kept(repo / "test-times")

    said = shard_times.chosen(folder, "test-times-12")
    used = shard_times.use(folder)

    assert "merge-queue run 7 of abc" in said and said.startswith("::notice")
    assert used == "Shard times: merge-queue run 7 of abc."
    assert json.loads((repo / "tests" / "durations.json").read_text()) == {"tests/test_a.py": 1.0}
    assert json.loads((repo / "desktop" / "tests" / "bun-durations.json").read_text()) == {
        "files": {"tests/a.test.ts": 5}
    }


def test_with_no_full_runs_times_the_committed_files_deal_and_the_run_warns(repo: Path) -> None:
    folder = repo / "test-times"

    said = shard_times.chosen(folder, "")
    used = shard_times.use(folder)

    assert said.startswith("::warning") and "committed tests/durations.json" in said
    assert used.startswith("Shard times: the committed files")
    assert json.loads((repo / "tests" / "durations.json").read_text()) == {"tests/test_a.py": 9.0}
    # What the shards are handed says so too, so each says it once more.
    assert (folder / "source.txt").read_text().strip() == "committed"


def test_a_cache_missing_a_file_is_no_full_runs_times(repo: Path) -> None:
    # Half a run's times would deal the engine by one run and the desktop by another file.
    folder = kept(repo / "test-times")
    (folder / "desktop.json").unlink()

    assert shard_times.chosen(folder, "test-times-12").startswith("::warning")
    assert not (folder / "engine.json").exists()


def test_a_shard_handed_no_times_stops_rather_than_deal_by_its_own(repo: Path) -> None:
    with pytest.raises(SystemExit, match="holds no source.txt"):
        shard_times.use(repo / "nothing")


def test_main_keeps_the_times_durations_from_ci_wrote_and_whose_they_are(repo: Path) -> None:
    folder = repo / "test-times"

    shard_times.keep(folder, "44966236388", "abc123")

    assert (folder / "engine.json").read_text() == '{"tests/test_a.py": 9.0}'
    assert (folder / "source.txt").read_text() == "merge-queue run 44966236388 of abc123\n"


def test_each_shard_can_use_the_selector_output_without_the_cache_directory(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = kept(repo / "test-times")
    output = repo / "github-output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))

    shard_times.main(["chosen", str(cache), "test-times-12"])

    name, payload = output.read_text().strip().split("=", 1)
    assert name == "times"
    for path in shard_times.FILES.values():
        path.write_text("{}")
    monkeypatch.setenv("SHARD_TIMES", payload)

    shard_times.main(["use"])

    assert json.loads(shard_times.FILES["engine.json"].read_text()) == {"tests/test_a.py": 1.0}
    assert json.loads(shard_times.FILES["desktop.json"].read_text()) == {
        "files": {"tests/a.test.ts": 5}
    }


def test_a_shard_stops_when_its_selector_output_is_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SHARD_TIMES", raising=False)

    with pytest.raises(SystemExit, match="missing shard times"):
        shard_times.main(["use"])


def test_each_shard_keeps_committed_times_when_the_selector_found_no_cache(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = repo / "github-output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))

    shard_times.main(["chosen", str(repo / "missing-cache")])
    monkeypatch.setenv("SHARD_TIMES", output.read_text().strip().split("=", 1)[1])
    shard_times.main(["use"])

    assert json.loads(shard_times.FILES["engine.json"].read_text()) == {"tests/test_a.py": 9.0}
    assert json.loads(shard_times.FILES["desktop.json"].read_text()) == {"files": {}}


def test_a_full_runs_times_leave_out_test_files_this_checkout_deleted(repo: Path) -> None:
    folder = kept(repo / "test-times")
    (folder / "engine.json").write_text('{"tests/test_a.py": 1.0, "tests/test_gone.py": 2.0}')
    (folder / "desktop.json").write_text(
        '{"version": 1, "files": {"tests/a.test.ts": 5, "tests/gone.test.ts": 7}}'
    )

    shard_times.chosen(folder, "test-times-12")
    shard_times.use(folder)

    assert json.loads((repo / "tests" / "durations.json").read_text()) == {"tests/test_a.py": 1.0}
    assert json.loads((repo / "desktop" / "tests" / "bun-durations.json").read_text()) == {
        "version": 1,
        "files": {"tests/a.test.ts": 5},
    }
