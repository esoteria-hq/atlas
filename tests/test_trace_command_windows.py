"""`atlas trace list` and `atlas trace timeline` in a window of time (`--since`, `--until`): only
that window's runs, oldest first, its failures, toolsets and side calls, what lies past the limit,
and an `--until` not after `--since` refused."""

from datetime import UTC, datetime
from pathlib import Path

from tests.fakes.fake_openai import FakeOpenAI
from tests.trace_command_cases import atlas, of_dana, refused, sessions_listed, write_up_read
from tests.trace_command_cases import dana as dana


def test_trace_list_until_leaves_out_the_side_calls_made_after_it(
    fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    # The side call is stamped by the transport's own clock, the real time.
    write_up_read(fake_openai)

    an_hour_ago = datetime.fromtimestamp(datetime.now(UTC).timestamp() - 3600, UTC)
    since = an_hour_ago.strftime("%Y-%m-%dT%H:%M")
    before = atlas(isolated_home, "trace", "list", "--jobs", "--until", since)
    around = atlas(
        isolated_home, "trace", "list", "--jobs", "--since", since, "--until", "2100-01-01"
    )

    assert "side:" not in before
    assert "side call write_up" in around


def test_trace_list_since_and_until_prints_only_that_windows_runs_oldest_first(
    dana: Path, isolated_home: Path
) -> None:
    window = ("--since", "2026-11-10T14:00", "--until", "2026-11-10T16:00")

    printed = atlas(isolated_home, "trace", "list", *of_dana(dana), *window)

    assert sessions_listed(printed) == ["at-1430", "at-1530"]
    assert len(printed.splitlines()) == 2
    assert printed.startswith("dana  2026-11-10 14:30:00  ")


def test_trace_list_in_a_window_says_when_more_runs_than_the_limit_shows(
    dana: Path, isolated_home: Path
) -> None:
    window = ("--since", "2026-11-10T14:00", "--until", "2026-11-10T17:00")

    printed = atlas(isolated_home, "trace", "list", *of_dana(dana), *window, "--limit", "2")

    assert sessions_listed(printed) == ["at-1430", "at-1530"]
    assert printed.splitlines()[-1] == "More not shown: --limit, or --since later."


def test_trace_list_until_alone_prints_the_last_runs_before_it_oldest_first(
    dana: Path, isolated_home: Path
) -> None:
    until = ("--until", "2026-11-10T16:00")

    printed = atlas(isolated_home, "trace", "list", *of_dana(dana), *until, "--limit", "2")

    assert sessions_listed(printed) == ["at-1430", "at-1530"]
    assert printed.splitlines()[-1] == "More not shown: --limit, or --until earlier."


def test_trace_list_until_keeps_failures_and_toolsets_to_the_window(
    dana: Path, isolated_home: Path
) -> None:
    root = of_dana(dana)
    early = ("--until", "2026-11-10T14:00")

    assert atlas(isolated_home, "trace", "list", *root, *early, "--failed") == "No failing runs.\n"
    assert sessions_listed(
        atlas(isolated_home, "trace", "list", *root, *early, "--trigger", "chat")
    ) == ["at-1300"]
    assert atlas(isolated_home, "trace", "list", *root, *early, "--toolset", "routine") == (
        "No runs found.\n"
    )


def test_trace_list_and_timeline_refuse_an_until_not_after_since(isolated_home: Path) -> None:
    window = ("--since", "2026-11-10T16:00", "--until", "2026-11-10T16:00")

    for action in ("list", "timeline"):
        assert refused(isolated_home, "trace", action, *window) == (
            2,
            "atlas trace: --until must be after --since\n",
        )


def test_trace_timeline_until_leaves_out_what_came_after_it(
    dana: Path, isolated_home: Path
) -> None:
    window = ("--since", "2026-11-10T14:00", "--until", "2026-11-10T15:00")

    printed = atlas(isolated_home, "trace", "timeline", *of_dana(dana), *window)

    run_id = printed.split("run ")[1].split()[0]
    assert printed.splitlines() == [
        f"2026-11-10 14:30:00  run {run_id} chat session at-1430",
        f"2026-11-10 14:30:09  ended {run_id} answered",
    ]
