"""Morning delivery time survives YAML persistence and fresh settings/routine reads."""

import pytest
import yaml

from atlas import config, paths
from tests.api.rpc import Rpc


@pytest.mark.parametrize(
    ("time", "said"),
    [
        ("00:00", "midnight"),
        ("06:00", "6 am"),
        ("09:30", "9:30 am"),
        ("09:59", "9:59 am"),
        ("12:00", "12 pm"),
        ("23:59", "11:59 pm"),
    ],
)
def test_saved_morning_time_round_trips_as_text_in_settings_and_routine(
    rpc: Rpc, time: str, said: str
) -> None:
    paths.config_file().write_text("# Keep my settings\nrep_name: Verification Rep\n")

    config.save_rep_timezone("Asia/Kolkata")
    saved = rpc.call("brief.configure", {"morning_time": time})

    assert saved["morning_time"] == time
    assert saved["timezone"] == "Asia/Kolkata"
    assert rpc.call("brief.settings")["morning_time"] == time
    morning = next(
        row for row in rpc.call("routine.list")["routines"] if row["id"] == "brief:morning"
    )
    assert morning["cadence"] == "Every day at " + said + " (Asia/Kolkata)"
    assert morning["enabled"] is True and morning["next_at"] is None
    written = paths.config_file().read_text()
    assert yaml.safe_load(written)["brief_morning_time"] == time
    assert written.startswith("# Keep my settings\nrep_name: Verification Rep\n")


def test_changing_delivery_time_replaces_only_that_setting(rpc: Rpc) -> None:
    for time in ["23:59", "00:00", "10:15"]:
        assert rpc.call("brief.configure", {"morning_time": time})["morning_time"] == time
        assert rpc.call("brief.settings")["morning_time"] == time
    assert paths.config_file().read_text().count("brief_morning_time:") == 1
