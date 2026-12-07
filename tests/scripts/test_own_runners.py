"""A run gives our CI machine the engine test shards and ci.yml's other Linux checks while its
free slots hold every one of them, and GitHub's runners otherwise."""

import json
import time
import urllib.error
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import own_runners
import pytest
from own_runners import LABEL, Get, routed, up

NOW = datetime(2026, 11, 27, 12, 0, 0, tzinfo=UTC)
ME = 500
PLAN = [{"shard": str(i), "name": f"{i}/8", "tests": f"--shard={i}/8"} for i in range(1, 9)]
LONG = 3600.0


def at(seconds_ago: float) -> str:
    return (NOW - timedelta(seconds=seconds_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


def runner(status: str = "online", busy: bool = False, label: str = LABEL) -> dict[str, Any]:
    return {"status": status, "busy": busy, "labels": [{"name": "self-hosted"}, {"name": label}]}


def shard(status: str, created_ago: float = 5, label: str = LABEL) -> dict[str, Any]:
    return {
        "name": "python-tests (3/8 own)",
        "status": status,
        "labels": [label],
        "created_at": at(created_ago),
    }


def takes(
    runners: list[dict[str, Any]], jobs: list[dict[str, Any]] | None = None, needed: int = 1
) -> bool:
    return up(runners, jobs or [], NOW, needed)[0]


def test_a_free_runner_takes_a_run_of_one_job() -> None:
    assert takes([runner(), runner(busy=True), runner(status="offline")])
    assert not takes([runner(status="offline"), runner(busy=True)])


def test_a_run_takes_the_machine_only_when_its_free_slots_hold_every_job() -> None:
    # A shard waiting for a slot made a run on the machine slower than one on GitHub's machines.
    assert takes([runner()] * 8, needed=8)
    assert not takes([runner()] * 8, needed=9)
    assert not takes([runner()] * 8, [shard("queued")], needed=8)


def test_a_full_machine_with_a_long_line_leaves_the_run_to_github() -> None:
    line = [shard("in_progress")] * 8 + [shard("queued", created_ago=LONG)] * 16

    taken, why = up([runner(busy=True)] * 8, line, NOW, 1)

    assert not taken
    assert "no room" in why


def test_the_machine_is_down_when_none_of_its_runners_is_online() -> None:
    taken, why = up([runner(status="offline")] * 8, [], NOW, 1)

    assert not taken
    assert "none of its 8 runners is online" in why


def test_runners_without_the_machines_label_are_not_the_machine() -> None:
    assert not takes([runner(label="blacksmith-8vcpu-ubuntu-2404")])


def test_a_job_waiting_while_nothing_runs_on_the_machine_means_it_is_down() -> None:
    # Its runners can still show online a while after it went down.
    taken, why = up([runner()] * 8, [shard("queued", created_ago=own_runners.STUCK + 1)], NOW, 1)

    assert not taken
    assert "down" in why


def test_a_job_that_has_only_just_started_waiting_does_not_take_the_machine_out() -> None:
    assert takes([runner()] * 8, [shard("queued", created_ago=own_runners.STUCK - 1)])


def test_a_job_running_before_its_runner_shows_busy_still_shows_the_machine_works() -> None:
    line = [shard("in_progress"), shard("queued", created_ago=LONG)]

    assert takes([runner()] * 8, line)


def test_jobs_waiting_for_blacksmith_say_nothing_about_the_machine() -> None:
    hosted = shard("queued", created_ago=LONG, label="blacksmith-8vcpu-ubuntu-2404")

    assert takes([runner()] * 8, [hosted])


def test_every_shard_goes_to_the_machine_named_so_its_job_and_times_say_it() -> None:
    plan = routed(PLAN)

    assert plan[0] == {
        "shard": "own-1",
        "name": "1/8 own",
        "tests": "--shard=1/8",
        "runs-on": LABEL,
    }
    assert [each["runs-on"] for each in plan] == [LABEL] * len(PLAN)


def forbidden() -> urllib.error.HTTPError:
    return urllib.error.HTTPError("x", 403, "Forbidden", {}, None)  # pyright: ignore[reportArgumentType] - headers are never read


@pytest.fixture(autouse=True)
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(own_runners, "DEADLINE", 1.0)
    monkeypatch.setattr(own_runners, "REQUEST_SECONDS", 0.05)
    monkeypatch.setattr(own_runners, "RETRY_PAUSE", 0.01)


def api(answers: dict[str, Any], asked: list[tuple[str, str]], delay: float = 0.0) -> Get:
    def get(path: str, token: str) -> dict[str, Any]:
        asked.append((path, token))
        time.sleep(delay)
        for prefix, answer in answers.items():
            if prefix in path:
                if isinstance(answer, list):
                    turns = cast(list[Any], answer)
                    answer = turns.pop(0) if len(turns) > 1 else turns[0]
                if isinstance(answer, Exception):
                    raise answer
                return answer
        raise AssertionError(path)

    return get


# Room for the plan's shards and the other checks, with another run's jobs running elsewhere.
GITHUB: dict[str, Any] = {
    "/actions/runners": {"runners": [runner()] * 20},
    "status=in_progress": {"workflow_runs": [{"id": ME}, {"id": 400}]},
    "status=queued": {"workflow_runs": [{"id": 401}]},
    "runs/400/jobs": {"jobs": [shard("in_progress", label="ubuntu-24.04")] * 8},
    "runs/401/jobs": {"jobs": []},
}


@pytest.fixture
def ci(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    output = tmp_path / "output"
    for name, value in {
        "SHARDS": json.dumps(PLAN),
        "OTHER_JOBS": "9",
        "GH_TOKEN": "run-token",
        "RUNNERS_TOKEN": "runners-token",
        "GITHUB_REPOSITORY": "esoteria-hq/atlas",
        "GITHUB_RUN_ID": str(ME),
        "GITHUB_OUTPUT": str(output),
    }.items():
        monkeypatch.setenv(name, value)
    return output


def outputs(output: Path) -> dict[str, str]:
    return dict(line.split("=", 1) for line in output.read_text().splitlines())


def written(output: Path) -> list[dict[str, str]]:
    return json.loads(outputs(output)["shards"])


def test_a_machine_with_room_takes_every_shard_and_the_other_checks(ci: Path) -> None:
    assert own_runners.main(api(GITHUB, [])) == 0

    assert [shard.get("runs-on") for shard in written(ci)] == [LABEL] * len(PLAN)
    assert outputs(ci)["machine"] == LABEL


def test_a_busy_machine_leaves_the_run_to_github_without_reading_its_job_list(ci: Path) -> None:
    busy = GITHUB | {"/actions/runners": {"runners": [runner(busy=True)] * 8 + [runner()] * 8}}
    asked: list[tuple[str, str]] = []

    assert own_runners.main(api(busy, asked)) == 0

    assert asked == [("repos/esoteria-hq/atlas/actions/runners?per_page=100", "runners-token")]
    assert outputs(ci) == {"shards": json.dumps(PLAN)}


def test_an_online_idle_machine_checks_if_its_jobs_are_stuck(ci: Path) -> None:
    idle: dict[str, Any] = GITHUB | {
        "runs/400/jobs": {"jobs": []},
        "runs/401/jobs": {"jobs": [shard("queued", created_ago=10**8)] * 8},
    }
    asked: list[tuple[str, str]] = []

    assert own_runners.main(api(idle, asked)) == 0

    tokens = {path.split("?")[0].rsplit("/", 1)[-1]: token for path, token in asked}
    assert tokens["runners"] == "runners-token"
    assert tokens["runs"] == tokens["jobs"] == "run-token"
    assert outputs(ci) == {"shards": json.dumps(PLAN)}


def test_a_run_with_no_engine_tests_still_takes_the_machine_for_its_other_checks(
    ci: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SHARDS", "[]")

    assert own_runners.main(api(GITHUB, [])) == 0

    assert outputs(ci) == {"shards": "[]", "machine": LABEL}


def test_a_pull_request_from_a_fork_never_reaches_the_machine(
    ci: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("HEAD_REPOSITORY", "someone/atlas")
    asked: list[tuple[str, str]] = []

    assert own_runners.main(api(GITHUB, asked)) == 0

    assert not ci.exists()
    assert not asked
    assert "from a fork" in capsys.readouterr().out


def test_a_pull_request_from_this_repositorys_own_branch_still_takes_the_machine(
    ci: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HEAD_REPOSITORY", "esoteria-hq/atlas")

    assert own_runners.main(api(GITHUB, [])) == 0

    assert outputs(ci)["machine"] == LABEL


@pytest.mark.parametrize(
    "failure",
    [
        forbidden(),
        urllib.error.URLError("no route"),
        TimeoutError("timed out"),
        json.JSONDecodeError("bad", "", 0),
        KeyError("runners"),
    ],
)
def test_any_error_leaves_every_shard_on_github(
    ci: Path, failure: Exception, capsys: pytest.CaptureFixture[str]
) -> None:
    get = api(GITHUB | {"/actions/runners": failure}, [])

    assert own_runners.main(get) == 0

    assert not ci.exists()
    assert "every job runs on GitHub-hosted runners" in capsys.readouterr().out


def test_no_runners_token_leaves_every_shard_on_github(
    ci: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RUNNERS_TOKEN", "")

    assert own_runners.main(api(GITHUB, [])) == 0

    assert not ci.exists()


def test_a_slow_github_leaves_every_shard_on_github_within_the_deadline(
    ci: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(own_runners, "DEADLINE", 0.2)
    started = time.monotonic()

    assert own_runners.main(api(GITHUB, [], delay=1.0)) == 0

    assert time.monotonic() - started < 0.9
    assert not ci.exists()


def test_a_machine_that_is_down_leaves_every_shard_on_github(
    ci: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    down = GITHUB | {"/actions/runners": {"runners": [runner(status="offline")] * 8}}

    asked: list[tuple[str, str]] = []
    assert own_runners.main(api(down, asked)) == 0

    assert asked == [("repos/esoteria-hq/atlas/actions/runners?per_page=100", "runners-token")]
    assert outputs(ci) == {"shards": json.dumps(PLAN)}
    assert "0 of 8 engine test shards run on our machine" in capsys.readouterr().out


def test_a_read_that_times_out_is_asked_again_and_the_run_still_takes_the_machine(
    ci: Path,
) -> None:
    asked: list[tuple[str, str]] = []
    slow_once = [TimeoutError("The read operation timed out"), GITHUB["/actions/runners"]]

    assert own_runners.main(api(GITHUB | {"/actions/runners": slow_once}, asked)) == 0

    assert outputs(ci)["machine"] == LABEL
    assert sum("/actions/runners" in path for path, _ in asked) == 2


def test_a_wrong_token_is_not_asked_again(ci: Path) -> None:
    asked: list[tuple[str, str]] = []

    assert own_runners.main(api(GITHUB | {"/actions/runners": forbidden()}, asked)) == 0

    assert not ci.exists()
    assert sum("/actions/runners" in path for path, _ in asked) == 1


def test_a_line_that_cant_be_read_leaves_the_runners_answer_standing(
    ci: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    unread = GITHUB | {"runs/400/jobs": forbidden()}

    assert own_runners.main(api(unread, [])) == 0

    assert outputs(ci)["machine"] == LABEL
    assert "the line of jobs went unread" in capsys.readouterr().out


def test_with_its_line_unread_a_machine_with_no_runner_online_is_still_down(ci: Path) -> None:
    down = GITHUB | {
        "/actions/runners": {"runners": [runner(status="offline")] * 8},
        "status=queued": TimeoutError("timed out"),
    }

    asked: list[tuple[str, str]] = []
    assert own_runners.main(api(down, asked)) == 0

    assert asked == [("repos/esoteria-hq/atlas/actions/runners?per_page=100", "runners-token")]
    assert outputs(ci) == {"shards": json.dumps(PLAN)}


def test_a_run_of_a_few_jobs_takes_a_machine_with_room_for_just_those(
    ci: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The evidence check sends the machine one job, not ci.yml's shards and nine other checks.
    monkeypatch.setenv("SHARDS", "[]")
    monkeypatch.setenv("OTHER_JOBS", "1")
    one_free = GITHUB | {"/actions/runners": {"runners": [runner(busy=True)] * 7 + [runner()]}}

    assert own_runners.main(api(one_free, [])) == 0

    assert outputs(ci) == {"shards": "[]", "machine": LABEL}
