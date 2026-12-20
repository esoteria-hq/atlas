"""Tests that Rounds run 24/7 by default unless explicitly restricted, while WorkingDay keeps
default evening card survival intact (Phase 3 Item #14)."""

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from atlas import config, paths
from atlas.api.rounds import (
    _last_of_day,  # pyright: ignore[reportPrivateUsage] - tests schedule end-of-day math directly
    _slot,  # pyright: ignore[reportPrivateUsage] - tests schedule slot math directly
)
from atlas.config_proactivity import RoundSettings
from atlas.store import working_day


def test_default_round_settings_run_all_24_hours() -> None:
    settings = RoundSettings()
    assert settings.day_start_hour == 0
    assert settings.day_end_hour == 24

    zone = ZoneInfo("Asia/Kolkata")
    for hour in (0, 2, 7, 12, 19, 20, 21, 23):
        slot = _slot(settings, datetime(2026, 12, 20, hour, 15, tzinfo=zone))
        assert slot is not None
        assert slot.hour == hour
    assert _last_of_day(settings, datetime(2026, 12, 20, 23, 0, tzinfo=zone)) is True
    assert _last_of_day(settings, datetime(2026, 12, 20, 19, 0, tzinfo=zone)) is False


def test_explicit_round_hours_still_restrict_slots() -> None:
    settings = RoundSettings(day_start_hour=9, day_end_hour=21)
    zone = ZoneInfo("UTC")
    assert _slot(settings, datetime(2026, 12, 20, 8, 5, tzinfo=zone)) is None
    assert _slot(settings, datetime(2026, 12, 20, 9, 5, tzinfo=zone)) is not None
    assert _slot(settings, datetime(2026, 12, 20, 20, 5, tzinfo=zone)) is not None
    assert _slot(settings, datetime(2026, 12, 20, 21, 5, tzinfo=zone)) is None


def test_working_day_keeps_default_card_end_unless_explicitly_configured(
    isolated_home: Path,
) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    assert working_day.current().end_hour == working_day.DEFAULT_DAY_END_HOUR

    paths.config_file().write_text(
        paths.config_file().read_text() + "proactivity:\n  rounds:\n    day_end_hour: 24\n"
    )
    assert working_day.current().end_hour == 24
