"""Tests that Rounds run 24/7 by default unless explicitly restricted, while WorkingDay keeps
default evening card survival intact (Phase 3 Item #14)."""

from pathlib import Path

from atlas import config, paths
from atlas.store import working_day


def test_working_day_keeps_default_card_end_unless_explicitly_configured(
    isolated_home: Path,
) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    assert working_day.current().end_hour == working_day.DEFAULT_DAY_END_HOUR

    paths.config_file().write_text(
        paths.config_file().read_text() + "proactivity:\n  rounds:\n    day_end_hour: 24\n"
    )
    assert working_day.current().end_hour == 24
