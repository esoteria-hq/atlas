"""How much of a Gemini plan is used, read from Antigravity's own answer (`gemini_usage`)."""

import json
import sys
from pathlib import Path
from typing import Any

import pytest

from atlas import config_coding_agents
from atlas.harness import gemini_usage, plan_usage
from atlas.harness.plan_windows import Window

pytestmark = pytest.mark.anyio

RESETS = "2026-12-28T00:00:00Z"
RESETS_AT = 1_798_416_000.0


def _bucket(window: str, left: float, **more: Any) -> dict[str, Any]:
    return {
        "id": f"gemini-{window}",
        "name": "Limit Remaining",
        "window": window,
        "remaining_fraction": left,
        "reset_time": RESETS,
        "disabled": False,
        **more,
    }


def _said(*groups: tuple[str, list[dict[str, Any]]]) -> dict[str, Any]:
    named = [{"name": name, "buckets": buckets} for name, buckets in groups]
    return {"status": "SUCCESS", "command": {"name": "usage", "data": {"groups": named}}}


@pytest.fixture(autouse=True)
def _nothing_read_yet() -> None:
    plan_usage.forget_readings()


def _agy(folder: Path, monkeypatch: pytest.MonkeyPatch, *, version: str, says: str) -> Path:
    """A stand-in `agy` of that version; the file it is asked for usage through is returned."""
    asked, path = folder / "asked", folder / "agy"
    path.write_text(
        f"#!{sys.executable}\nimport os, sys\n"
        "if sys.argv[1:] == ['--version']:\n"
        f"    print({version!r})\n"
        "elif sys.argv[1:] == ['usage', '--output-format', 'json']:\n"
        f"    open({str(asked)!r}, 'a').write(os.environ['AGY_CLI_DISABLE_AUTO_UPDATE'])\n"
        f"    print({says!r})\n"
        "else:\n    sys.exit(2)\n"
    )
    path.chmod(0o755)

    def find(_: str) -> Path:
        return path

    monkeypatch.setattr(config_coding_agents, "find_code_harness_binary", find)
    return asked


async def test_antigravitys_answer_is_the_plans_limits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    says = json.dumps(_said(("Gemini models", [_bucket("weekly", 0.25), _bucket("5h", 0.9)])))
    asked = _agy(tmp_path, monkeypatch, version="agy 1.6.2", says=says)

    reading = await plan_usage.read("gemini", "program", now=lambda: 100.0)

    assert reading is not None
    assert reading.windows == (
        Window("5-hour limit", 10.0, RESETS_AT),
        Window("Weekly limit", 75.0, RESETS_AT),
    )
    assert asked.read_text() == "true"


async def test_one_too_old_to_sign_in_silently_is_never_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Before 1.5.22 the same question may open the browser, or spend a turn."""
    asked = _agy(tmp_path, monkeypatch, version="1.5.21", says=json.dumps(_said()))

    assert await plan_usage.read("gemini", "program", now=lambda: 100.0) is None
    assert not asked.exists()


@pytest.mark.parametrize("says", ["", "Please sign in", "[]", '{"status": "ERROR"}'])
async def test_an_answer_that_says_nothing_of_the_plan_is_not_one_of_nothing_used(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, says: str
) -> None:
    _agy(tmp_path, monkeypatch, version="1.6.2", says=says)

    assert await plan_usage.read("gemini", "program", now=lambda: 100.0) is None


def test_another_models_limit_keeps_its_name_and_an_uncounted_one_is_left_out() -> None:
    said = _said(
        ("Claude and GPT models", [_bucket("weekly", 0.0)]),
        ("Gemini models", [_bucket("weekly", 1.0, disabled=True), _bucket("5h", 0.5)]),
    )

    assert gemini_usage.agy_windows(said) == (
        Window("5-hour limit", 50.0, RESETS_AT),
        Window("Weekly limit", 100.0, RESETS_AT, "Claude and GPT models"),
    )


@pytest.mark.parametrize("reset", ["1970-01-01T00:00:00Z", None, "soon"])
def test_a_limit_with_no_reset_due_says_none(reset: str | None) -> None:
    said = _said(("Gemini models", [_bucket("weekly", 1.0, reset_time=reset)]))

    assert gemini_usage.agy_windows(said) == (Window("Weekly limit", 0.0, None),)


async def test_the_reset_of_a_used_up_plan_is_the_last_of_its_used_up_limits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Another model's limit, days longer, is no reason to wait for it."""
    sooner = {"reset_time": "2026-12-23T03:00:00Z"}
    ours = ("Gemini models", [_bucket("weekly", 0.4), _bucket("5h", 0.0, **sooner)])
    others = ("Claude and GPT models", [_bucket("weekly", 0.0)])
    _agy(tmp_path, monkeypatch, version="1.6.2", says=json.dumps(_said(ours, others)))

    assert (
        await plan_usage.used_up_until("gemini", now=lambda: 100.0)
        == RESETS_AT - 5 * 86_400 + 10_800
    )


@pytest.mark.parametrize(
    ("version_text", "expected"),
    [
        ("agy 1.6.2", True),
        ("agy v1.6", True),
        ("v1.5.22-rc.1", True),
        ("agy 2.0", True),
        ("agy 1.5.21", False),
        ("agy 1.4", False),
        ("unknown", False),
    ],
)
def test_version_check_handles_two_part_v_prefix_and_prereleases(
    version_text: str, expected: bool
) -> None:
    assert gemini_usage.is_supported_version(version_text) is expected


async def test_agy_usage_tolerates_leading_diagnostic_lines_before_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = json.dumps(_said(("Gemini models", [_bucket("5h", 0.6)])))
    _agy(
        tmp_path,
        monkeypatch,
        version="agy v1.7",
        says=f"Warning: experimental command\n{payload}",
    )

    reading = await plan_usage.read("gemini", "program", now=lambda: 100.0)

    assert reading is not None
    assert reading.windows == (Window("5-hour limit", 40.0, RESETS_AT),)


def test_agy_windows_supports_newer_cli_window_names_used_fraction_and_numeric_reset() -> None:
    said = _said(
        (
            "Gemini models",
            [
                {"window": "daily", "used_fraction": 0.35, "reset_time": RESETS_AT},
                {"window": "7d", "used_percent": 42, "reset_time": RESETS},
                {"window": "2h", "remaining_fraction": 0.75, "reset_time": RESETS},
            ],
        )
    )

    assert gemini_usage.agy_windows(said) == (
        Window("2-hour limit", 25.0, RESETS_AT),
        Window("Daily limit", 35.0, RESETS_AT),
        Window("Weekly limit", 42.0, RESETS_AT),
    )


def test_installed_reflects_whether_agy_binary_is_present(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _missing(_cmd: str) -> Path | None:
        return None

    def _present(_cmd: str) -> Path | None:
        return tmp_path / "agy"

    monkeypatch.setattr(config_coding_agents, "find_code_harness_binary", _missing)
    assert gemini_usage.installed() is False
    monkeypatch.setattr(config_coding_agents, "find_code_harness_binary", _present)
    assert gemini_usage.installed() is True
