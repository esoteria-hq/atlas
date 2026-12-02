"""durations_from_ci takes each engine test file's time from the CI shard that ran it, so
tests/durations.json stays current without the whole suite run on one machine."""

import json
from pathlib import Path

import durations_from_ci
import pytest
from durations_from_ci import desktop_times, merged, write, write_desktop

BASE = {"tests/test_a.py": 1.0, "tests/test_b.py": 2.0, "tests/test_gone.py": 3.0}


def test_each_file_takes_the_time_its_own_shard_recorded() -> None:
    # Each shard writes the whole file, with only its own files' times new.
    first = BASE | {"tests/test_a.py": 1.5}
    second = BASE | {"tests/test_b.py": 0.5, "tests/test_new.py": 9.0}

    assert merged(BASE, [first, second]) == {
        "tests/test_a.py": 1.5,
        "tests/test_b.py": 0.5,
        "tests/test_gone.py": 3.0,
        "tests/test_new.py": 9.0,
    }


def test_a_file_whose_time_did_not_change_keeps_it() -> None:
    assert merged(BASE, [dict(BASE), BASE | {"tests/test_b.py": 4.0}]) == BASE | {
        "tests/test_b.py": 4.0
    }


def test_a_shard_on_our_own_machine_keeps_its_times_on_blacksmiths_scale(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Its cores are slower: kept as they came, its files would deal as heavier than they are on
    # Blacksmith, and the next run's shards would come out uneven.
    base = {"tests/test_a.py": 10.0, "tests/test_b.py": 20.0, "tests/test_c.py": 30.0}
    recorded = {
        "engine-test-times-1": base | {"tests/test_a.py": 11.0},
        "engine-test-times-own-2": base | {"tests/test_b.py": 30.0, "tests/test_new.py": 3.0},
    }

    def gh(*command: str) -> str:
        if "view" in command:
            return '{"headSha": "abc", "conclusion": "success"}'
        if "api" in command:
            return "\n".join(recorded)
        return json.dumps(base)

    def download(command: list[str], check: bool) -> None:
        into = Path(command[command.index("--dir") + 1])
        for name, times in recorded.items():
            if command[command.index("--pattern") + 1] == durations_from_ci.ARTIFACTS:
                (into / name).mkdir(parents=True)
                (into / name / "durations.json").write_text(json.dumps(times))

    monkeypatch.setattr(durations_from_ci, "_output", gh)
    monkeypatch.setattr(durations_from_ci.subprocess, "run", download)
    monkeypatch.setattr(durations_from_ci, "DURATIONS", tmp_path / "durations.json")

    durations_from_ci.main(["123"])

    # The own shard took 1.5 times its files' dealt time: the new file's 3 s are 2 s here.
    assert json.loads((tmp_path / "durations.json").read_text()) == {
        "tests/test_a.py": 11.0,
        "tests/test_b.py": 20.0,
        "tests/test_c.py": 30.0,
        "tests/test_new.py": 2.0,
    }


def test_a_run_that_did_not_pass_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    # A failed shard keeps no times, so its files would quietly keep their old ones.
    def failed(*_: str) -> str:
        return '{"headSha": "abc", "conclusion": "failure"}'

    monkeypatch.setattr(durations_from_ci, "_output", failed)

    with pytest.raises(SystemExit, match="ended failure"):
        durations_from_ci.main(["123"])


def test_the_file_is_written_as_the_test_run_writes_it(tmp_path: Path) -> None:
    path = tmp_path / "durations.json"

    write(path, {"tests/test_b.py": 2.0, "tests/test_a.py": 1.0})

    assert path.read_text() == '{\n"tests/test_a.py": 1.0,\n"tests/test_b.py": 2.0\n}\n'
    assert json.loads(path.read_text()) == {"tests/test_a.py": 1.0, "tests/test_b.py": 2.0}


def test_the_desktops_times_are_its_files_from_every_shards_junit(tmp_path: Path) -> None:
    # A file is a top-level suite; its describe blocks are nested suites with times of their own.
    for shard, (name, secs) in enumerate(
        [("tests/a.test.ts", "0.25"), ("tests/b.test.tsx", "1.5")]
    ):
        folder = tmp_path / f"desktop-test-results-{shard + 1}"
        folder.mkdir()
        (folder / "node.xml").write_text(
            f'<testsuites><testsuite name="{name}" file="{name}" time="{secs}">'
            f'<testsuite name="a describe" file="{name}" time="0.01"/></testsuite></testsuites>'
        )

    assert desktop_times(tmp_path) == {"tests/a.test.ts": 250, "tests/b.test.tsx": 1500}


def test_the_desktops_file_is_written_as_bun_test_reads_it(tmp_path: Path) -> None:
    path = tmp_path / "bun-durations.json"

    write_desktop(path, {"tests/b.test.ts": 20, "tests/a.test.ts": 10})

    assert json.loads(path.read_text()) == {
        "version": 1,
        "files": {"tests/a.test.ts": 10, "tests/b.test.ts": 20},
    }
    assert list(json.loads(path.read_text())["files"]) == ["tests/a.test.ts", "tests/b.test.ts"]


def test_the_shards_start_from_the_times_their_run_dealt_them_by(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A shard writes the whole file over the times it was dealt by: read against the committed
    # file instead, every file the full run's times moved would look like the shard's own.
    dealt = tmp_path / "dealt" / "shard-times"
    dealt.mkdir(parents=True)
    (dealt / "engine.json").write_text(json.dumps(BASE))

    def committed(*_: str) -> str:
        pytest.fail("read the commit's file, not the times the run dealt by")

    monkeypatch.setattr(durations_from_ci, "_output", committed)

    assert durations_from_ci.started_from(tmp_path / "dealt", "abc") == BASE


def test_a_run_dealt_by_the_committed_times_starts_from_the_commits_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[tuple[str, ...]] = []

    def committed(*command: str) -> str:
        asked.append(command)
        return json.dumps(BASE)

    monkeypatch.setattr(durations_from_ci, "_output", committed)

    assert durations_from_ci.started_from(tmp_path / "none", "abc") == BASE
    assert asked == [("git", "show", "abc:tests/durations.json")]
