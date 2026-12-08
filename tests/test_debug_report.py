"""The debug report the user saves from Help: which logs go in, every text masked of known
secrets, and a cap that leaves a part out by name."""

import base64
import io
import os
import sqlite3
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from atlas import __version__, debug_report
from atlas.debug_report import Places
from atlas.store.sessions import Session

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
        "the first line\n"
        + line * (debug_report.ENGINE_LOG_TAIL // len(line) + 10)
        + "last line\n",
        newline="\n",
    )
    (at.service_logs / "chrome.log").write_text("chrome started\n", newline="\n")
    (tmp_path / "install.log").write_text("Atlas install: done\n", newline="\n")

    files = opened(debug_report.built(made=MADE, chat=None, desktop_log=None, places=at))

    assert {"README.txt", "engine.log", "chrome.log", "install.log"} <= files.keys()
    assert files["engine.log"].endswith(b"last line\n")
    assert len(files["engine.log"]) <= debug_report.ENGINE_LOG_TAIL
    assert files["engine.log"].startswith(b"a whole line "), "the tail starts at a whole line"
    assert b"the first line" not in files["engine.log"]
    assert files["chrome.log"] == b"chrome started\n"
    assert files["install.log"] == b"Atlas install: done\n"


def test_off_a_mac_the_readme_says_where_the_engines_log_is_instead(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(debug_report.sys, "platform", "linux")
    said = readme(
        debug_report.built(
            made=MADE, chat=None, desktop_log=None, places=places(tmp_path, mac=False)
        )
    )

    assert "engine.log" in said and "journalctl --user -u atlas" in said
    assert "chrome.log" in said and "journalctl --user -u atlas-chrome" in said


def test_service_logs_dir_finds_windows_and_non_systemd_linux_logs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from atlas import paths

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    assert paths.service_logs_dir(platform="win32") == tmp_path / "local" / "atlas" / "logs"

    install_root = tmp_path / "atlas-install"
    code = install_root / "code"
    code.mkdir(parents=True)
    (install_root / ".atlas-install").write_text("", encoding="utf-8")
    (install_root / "logs").mkdir()
    assert paths.service_logs_dir(platform="linux", code=code) == install_root / "logs"
    assert paths.service_logs_dir(platform="linux", code=tmp_path / "uninstalled" / "code") is None


def test_on_windows_missing_service_logs_do_not_mention_journalctl(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(debug_report.sys, "platform", "win32")
    said = readme(
        debug_report.built(
            made=MADE, chat=None, desktop_log=None, places=places(tmp_path, mac=False)
        )
    )

    assert "journalctl" not in said
    assert "engine.log" in said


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
    google = (
        "ya29.a0AfB_byC7xQ9kLmN2pR4sT6uV8wX0yZ1aB3cD5eF7gH9",
        "1//0gRefreshTOKEN-L9Irabcdefghij",
    )
    desktop = (
        f"sent {PLANTED}\nAuthorization: Bearer eyJhbGciOiJIUzI1NiJ9.payload.signature\n"
        f"Google said access_token {google[0]}, refresh {google[1]}\n"
    )

    files = opened(debug_report.built(made=MADE, chat=None, desktop_log=desktop, places=at))

    for name in ("desktop.log", "engine.log"):
        text = files[name].decode()
        assert PLANTED not in text, name
        assert "[REDACTED]" in text, name
    assert "eyJhbGciOiJIUzI1NiJ9" not in files["desktop.log"].decode()
    for token in google:
        assert token not in files["desktop.log"].decode(), token


def test_every_text_has_a_bare_token_and_a_sign_in_code_masked(tmp_path: Path) -> None:
    desktop = (
        'read client.json: {"server_url": "http://127.0.0.1:8700", "token": "Zq8mVvK2pN7x"}\n'
        "returned to https://127.0.0.1:8700/?code=4/0AfJohXkqXYZ123abc&scope=mail\n"
    )

    files = opened(
        debug_report.built(made=MADE, chat=None, desktop_log=desktop, places=places(tmp_path))
    )

    text = files["desktop.log"].decode()
    assert "Zq8mVvK2pN7x" not in text
    assert "4/0AfJohXkqXYZ123abc" not in text
    assert "?code=[REDACTED]&scope=mail" in text


def test_every_text_has_the_secret_in_an_admin_link_share_or_event_route_masked(
    tmp_path: Path,
) -> None:
    at = places(tmp_path)
    assert at.service_logs is not None
    admin, share, route = "acme." + "ab" * 32, "acme." + "cd" * 32, "ef" * 16
    (at.service_logs / "engine.log").write_text(
        f"Refused HEAD /connect/{admin} from 1.2.3.4: no token\n"
        "Refused HEAD /connect/… from 1.2.3.4: no token\n"
        f"Refused GET /events/google/{route}?x=1 from 1.2.3.4: no token\n"
        "Read /calendars/primary/events/abc123 for a wake\n"
        f"slack notice refused on route {route}: unknown binding\n"
        f"slack notice refused on route {route[:4]}…: unknown binding\n"
    )
    desktop = f"opened https://atlas.example/shared/{share}\n"

    files = opened(debug_report.built(made=MADE, chat=None, desktop_log=desktop, places=at))

    engine, desktop_log = files["engine.log"].decode(), files["desktop.log"].decode()
    for secret in (admin, share, route):
        assert secret not in engine + desktop_log, secret
    assert "HEAD /connect/[REDACTED] from" in engine
    assert "HEAD /connect/… from" in engine
    assert "GET /events/google/[REDACTED]?x=1" in engine
    assert "/calendars/primary/events/abc123" in engine
    assert "slack notice refused on route [REDACTED]: unknown" in engine
    assert f"slack notice refused on route {route[:4]}…: unknown" in engine
    assert "https://atlas.example/shared/[REDACTED]\n" in desktop_log


def test_a_route_or_link_secret_an_older_log_line_named_is_masked_by_its_shape(
    tmp_path: Path,
) -> None:
    at = places(tmp_path)
    assert at.service_logs is not None
    admin, route = "acme." + "ab" * 32, "ef" * 16
    (at.service_logs / "engine.log").write_text(
        f"google notice on route {route} left for Pub/Sub to deliver again: timeout\n"
        f"github notice refused on route={route}: bad signature\n"
        f"made the link {admin} for slack\n"
        f"google notice on route {route[:4]}… left for Pub/Sub to deliver again: timeout\n"
        f"read message {'0' * 32} for a wake\n"
    )

    engine = opened(debug_report.built(made=MADE, chat=None, desktop_log=None, places=at))[
        "engine.log"
    ].decode()

    for secret in (admin, route):
        assert secret not in engine, secret
    assert "google notice on route [REDACTED] left for Pub/Sub" in engine
    assert "github notice refused on route=[REDACTED]: bad" in engine
    assert "made the link acme.[REDACTED] for slack" in engine
    assert f"google notice on route {route[:4]}… left" in engine
    assert f"read message {'0' * 32} for a wake" in engine, "a hex id that names no route stays"


def test_crash_reports_stay_on_the_mac_and_readme_says_how_many_and_when(tmp_path: Path) -> None:
    at = places(tmp_path)
    at.crashes.mkdir()
    names = [f"202612{day:02d}T090000000000Z-1a2b3c4d-0.1.10.dmp" for day in (1, 2)]
    for name in names:
        (at.crashes / name).write_bytes(b"MDMP" + name.encode())
    for name, hours_ago in zip(names, (30, 1), strict=True):
        when = MADE.timestamp() - hours_ago * 3600
        os.utime(at.crashes / name, (when, when))
    old = at.crashes / "20261101T090000000000Z-1a2b3c4d-0.1.9.dmp"
    old.write_bytes(b"MDMP old")
    long_ago = (MADE - timedelta(days=20)).timestamp()
    os.utime(old, (long_ago, long_ago))

    report = debug_report.built(made=MADE, chat=None, desktop_log=None, places=at)

    files = opened(report)
    assert not [name for name in files if name.startswith("crash-reports/")]
    assert not [data for data in files.values() if data.startswith(b"MDMP")]
    said = files["README.txt"].decode()
    assert "2 in the last 14 days, the newest at 2026-12-03 13:02 UTC" in said
    assert "can't be masked" in said
    assert "not masked" not in said


def test_a_part_that_would_take_the_report_past_its_cap_is_left_out_by_name(
    tmp_path: Path,
) -> None:
    at = places(tmp_path)
    # Random letters barely shrink when zipped.
    noisy = base64.b64encode(os.urandom(300_000)).decode()

    report = debug_report.built(
        made=MADE, chat=None, desktop_log=noisy, places=at, most_bytes=200_000
    )

    files = opened(report)
    assert len(report) <= 200_000
    assert "desktop.log" not in files
    said = files["README.txt"].decode()
    assert "desktop.log" in said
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


def test_the_users_home_folder_reads_as_a_tilde_in_every_text_part(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "Users" / "dana-whitfield"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    at = places(home)
    assert at.service_logs is not None
    (at.service_logs / "engine.log").write_text(f"opened {home}/Documents/plan.pdf\n", newline="\n")

    desktop_log = f"saved {home}/Downloads/a.zip\nkept in {home}. Not in {home}-old or {home}.bak\n"

    report = debug_report.built(made=MADE, chat=None, desktop_log=desktop_log, places=at)

    files = opened(report)
    assert files["engine.log"] == b"opened ~/Documents/plan.pdf\n"
    assert files["desktop.log"] == (
        f"saved ~/Downloads/a.zip\nkept in ~. Not in {home}-old or {home}.bak\n".encode()
    )
    said = files["README.txt"].decode()
    assert str(Path("~", "Library", "Logs", "Atlas", "chrome.log")) in said
    for name, data in files.items():
        if name != "desktop.log":
            assert b"dana-whitfield" not in data, name


@pytest.mark.parametrize("words", [False, True])
def test_a_chat_with_no_runs_is_named_as_the_user_asked_for_it(
    tmp_path: Path, database_in_memory: sqlite3.Connection, words: bool
) -> None:
    at = places(tmp_path)
    session = Session("s1", "chat", "gpt", 0.0, 0.0, 0, title="Acme pilot")

    chat = debug_report.chat_trace(database_in_memory, session, at.key_file, words=words)
    said = readme(debug_report.built(made=MADE, chat=chat, desktop_log=None, places=at))

    assert "this chat has no runs yet" in said, said
    assert ("sent and answered" in said) == words, said
    assert ("without its words" in said) == (not words), said
