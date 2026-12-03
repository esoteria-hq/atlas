"""The debug report the user saves from Help: which logs go in on a Mac and elsewhere, the newest
crash reports, every text masked of known secrets, and a cap that leaves a part out by name."""

import io
import os
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from atlas import __version__, debug_report
from atlas.debug_report import Places

MADE = datetime(2026, 12, 3, 14, 2, tzinfo=UTC)
PLANTED = "acme-planted-9f8e7d6c5b4a"


def places(tmp_path: Path, *, mac: bool = True) -> Places:
    logs = tmp_path / "Library" / "Logs" / "Atlas"
    logs.mkdir(parents=True)
    return Places(
        service_logs=logs if mac else None,
        install_log=tmp_path / "install.log",
        crashes=tmp_path / "desktop-crashes",
        key_file=tmp_path / "keys.env",
    )


def opened(report: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(report)) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def readme(report: bytes) -> str:
    return opened(report)["README.txt"].decode()


def test_on_a_mac_it_holds_the_tail_of_the_engines_log_chromes_log_and_the_installers(
    tmp_path: Path,
) -> None:
    at = places(tmp_path)
    assert at.service_logs is not None
    line = "a whole line " + "x" * 80 + "\n"
    (at.service_logs / "engine.log").write_text(
        "the first line\n" + line * (debug_report.ENGINE_LOG_TAIL // len(line) + 10) + "last line\n"
    )
    (at.service_logs / "chrome.log").write_text("chrome started\n")
    (tmp_path / "install.log").write_text("Atlas install: done\n")

    files = opened(debug_report.built(made=MADE, chat=None, desktop_log=None, places=at))

    assert {"README.txt", "engine.log", "chrome.log", "install.log"} <= files.keys()
    assert files["engine.log"].endswith(b"last line\n")
    assert len(files["engine.log"]) <= debug_report.ENGINE_LOG_TAIL
    assert files["engine.log"].startswith(b"a whole line "), "the tail starts at a whole line"
    assert b"the first line" not in files["engine.log"]
    assert files["chrome.log"] == b"chrome started\n"
    assert files["install.log"] == b"Atlas install: done\n"


def test_off_a_mac_the_readme_says_where_the_engines_log_is_instead(tmp_path: Path) -> None:
    said = readme(
        debug_report.built(
            made=MADE, chat=None, desktop_log=None, places=places(tmp_path, mac=False)
        )
    )

    assert "engine.log" in said and "journalctl --user -u atlas" in said
    assert "chrome.log" in said and "journalctl --user -u atlas-chrome" in said


def test_the_readme_says_what_it_is_when_it_was_made_and_that_issues_are_public(
    tmp_path: Path,
) -> None:
    said = readme(
        debug_report.built(made=MADE, chat=None, desktop_log="a line\n", places=places(tmp_path))
    )

    assert said.startswith("Atlas debug report\n")
    assert "2026-12-03 14:02 UTC" in said
    assert f"Atlas {__version__}" in said
    assert "GitHub issues are public" in said
    assert "desktop.log" in said
    assert "trace.txt" in said and "no chat was included" in said
    assert "crash-reports/ (the desktop's crash reports): none in the last 14 days" in said


def test_every_text_has_the_key_files_values_and_credential_shapes_masked(
    tmp_path: Path,
) -> None:
    at = places(tmp_path)
    assert at.service_logs is not None
    at.key_file.write_text(f"ACME_SERVICE_TOKEN={PLANTED}\nexport SHORT=abc\n")
    (at.service_logs / "engine.log").write_text(f'{{"msg": "called acme with {PLANTED}"}}\n')
    desktop = f"sent {PLANTED}\nAuthorization: Bearer eyJhbGciOiJIUzI1NiJ9.payload.signature\n"

    files = opened(debug_report.built(made=MADE, chat=None, desktop_log=desktop, places=at))

    for name in ("desktop.log", "engine.log"):
        text = files[name].decode()
        assert PLANTED not in text, name
        assert "[REDACTED]" in text, name
    assert "eyJhbGciOiJIUzI1NiJ9" not in files["desktop.log"].decode()


def test_the_newest_crash_reports_of_the_last_two_weeks_go_in(tmp_path: Path) -> None:
    at = places(tmp_path)
    at.crashes.mkdir()
    names = [f"202612{day:02d}T090000000000Z-1a2b3c4d-0.1.10.dmp" for day in range(1, 8)]
    for name in names:
        (at.crashes / name).write_bytes(b"MDMP" + name.encode())
    old = at.crashes / "20261101T090000000000Z-1a2b3c4d-0.1.9.dmp"
    old.write_bytes(b"MDMP old")
    long_ago = (MADE - timedelta(days=20)).timestamp()
    os.utime(old, (long_ago, long_ago))

    files = opened(debug_report.built(made=MADE, chat=None, desktop_log=None, places=at))

    crashes = sorted(name for name in files if name.startswith("crash-reports/"))
    assert crashes == [f"crash-reports/{name}" for name in names[-debug_report.CRASHES :]]
    assert files[crashes[-1]] == b"MDMP" + names[-1].encode()


def test_a_part_that_would_take_the_report_past_its_cap_is_left_out_by_name(
    tmp_path: Path,
) -> None:
    at = places(tmp_path)
    at.crashes.mkdir()
    # Random bytes don't shrink when zipped.
    (at.crashes / "20261203T090000000000Z-1a2b3c4d-0.1.10.dmp").write_bytes(os.urandom(300_000))

    report = debug_report.built(
        made=MADE, chat=None, desktop_log="a line\n", places=at, most_bytes=200_000
    )

    files = opened(report)
    assert len(report) <= 200_000
    assert "desktop.log" in files
    assert not [name for name in files if name.startswith("crash-reports/")]
    said = files["README.txt"].decode()
    assert "crash-reports/20261203T090000000000Z-1a2b3c4d-0.1.10.dmp" in said
    assert "would pass" in said


@pytest.mark.parametrize("platform", ["darwin", "linux"])
def test_this_computers_places_are_the_profiles(platform: str, isolated_home: Path) -> None:
    here = Places.here(platform)

    assert here.key_file == isolated_home / "keys.env"
    assert here.crashes == isolated_home / "desktop-crashes"
    assert (here.service_logs is None) == (platform != "darwin")


def test_off_an_installed_atlas_the_readme_says_there_is_no_installers_log(
    tmp_path: Path,
) -> None:
    at = places(tmp_path)
    developers = Places(at.service_logs, None, at.crashes, at.key_file)

    said = readme(debug_report.built(made=MADE, chat=None, desktop_log=None, places=developers))

    assert "install.log (the installer's last run): the installer didn't set up this Atlas" in said
