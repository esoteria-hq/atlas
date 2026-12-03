"""ci_times splits each CI job into waiting, setup and running, so a CI-speed PR quotes the
bucket it moved, and prices a run the way Blacksmith bills it."""

from typing import Any

from ci_times import Split, billed_vcpu_minutes, percentile, report, split
from own_runners import LABEL


def _step(name: str, start: str, end: str) -> dict[str, str]:
    return {
        "name": name,
        "started_at": f"2026-11-21T10:00:{start}Z",
        "completed_at": f"2026-11-21T10:00:{end}Z",
    }


def _job(name: str = "python-tests (1/8)", vcpus: int = 8) -> dict[str, Any]:
    return {
        "name": name,
        "conclusion": "success",
        "labels": [f"blacksmith-{vcpus}vcpu-ubuntu-2404"],
        "created_at": "2026-11-21T10:00:00Z",
        "started_at": "2026-11-21T10:00:07Z",
        "completed_at": "2026-11-21T10:00:55Z",
        "steps": [
            _step("Set up job", "07", "08"),
            _step("Run actions/checkout@abc", "08", "12"),
            _step("Run scripts/check python-tests --shard=1/8", "12", "50"),
            _step("Post Run actions/checkout@abc", "50", "55"),
        ],
    }


def test_a_job_splits_at_its_checking_steps() -> None:
    assert split(_job()) == Split(waiting=7, setup=5, running=38, after=5)


def test_a_job_with_no_checking_step_is_not_split() -> None:
    job = _job()
    job["steps"] = job["steps"][:2]

    assert split(job) is None


def test_a_rerun_job_created_after_it_started_is_not_split() -> None:
    # A re-run attempt keeps the first attempt's start but gets a new creation time.
    job = _job() | {"created_at": "2026-11-21T10:01:00Z"}

    assert split(job) is None


def test_blacksmith_bills_each_job_by_the_started_minute_times_its_vcpus() -> None:
    # 48 seconds on 8 vCPUs is one started minute: 8 vCPU-minutes.
    assert billed_vcpu_minutes(_job()) == 8
    assert billed_vcpu_minutes(_job(vcpus=2) | {"completed_at": "2026-11-21T10:01:08Z"}) == 4


def test_percentiles_interpolate_between_samples() -> None:
    assert percentile([10, 20, 30, 40], 50) == 25
    assert percentile([10, 20, 30, 40], 100) == 40


def test_the_report_names_each_job_kind_once_across_shards() -> None:
    run = {
        "event": "pull_request",
        "conclusion": "success",
        "created_at": "2026-11-21T10:00:00Z",
        "jobs": [_job("python-tests (1/8)"), _job("python-tests (2/8)")],
    }

    text = "\n".join(report([run], days=1.0))

    assert "PR result: p50 55 s, p95 55 s (1 runs)" in text
    assert text.count("python-tests (shard)") == 1
    assert "$0.03 a run" in text


def test_a_pull_requests_selected_shards_count_as_shards_of_the_same_job() -> None:
    run = {
        "event": "pull_request",
        "conclusion": "success",
        "created_at": "2026-11-21T10:00:00Z",
        "jobs": [_job("python-tests (1/2 selected)"), _job("python-tests (2/2 selected)")],
    }

    text = "\n".join(report([run], days=1.0))

    assert text.count("python-tests (shard)") == 1


def test_shards_on_our_own_machine_are_their_own_kind_and_bill_nothing() -> None:
    own = _job("python-tests (2/8 own)") | {"labels": [LABEL]}
    run = {
        "event": "merge_group",
        "conclusion": "success",
        "created_at": "2026-11-21T10:00:00Z",
        "jobs": [_job("python-tests (1/8)"), own],
    }

    text = "\n".join(report([run], days=1.0))

    assert text.count("python-tests (shard)") == text.count("python-tests (own shard)") == 1
    assert billed_vcpu_minutes(own) == 0


def test_github_runners_do_not_generate_blacksmith_charges() -> None:
    job = _job() | {"labels": ["ubuntu-24.04"]}

    assert billed_vcpu_minutes(job) == 0


def test_the_same_job_on_different_runners_has_separate_timing_rows() -> None:
    job = _job("python-static")
    run = {
        "event": "pull_request",
        "conclusion": "success",
        "created_at": "2026-11-21T10:00:00Z",
        "jobs": [job | {"labels": [LABEL]}, job | {"labels": ["ubuntu-24.04"]}],
    }

    text = "\n".join(report([run], days=1.0))

    assert text.count("python-static") == 2
    assert LABEL in text and "ubuntu-24.04" in text
    assert "Blacksmith compute: $0.00 a run" in text
