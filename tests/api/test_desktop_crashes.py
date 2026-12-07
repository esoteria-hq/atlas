"""The desktop's crash reports reach the user's own Atlas server, privately, and only the newest are
kept (docs/adr/2026-11-02-desktop-crash-reports-go-to-the-users-own-server.md)."""

import stat
from datetime import timedelta

from fastapi.testclient import TestClient

from atlas import paths
from atlas.api.desktop_crashes import KEPT_CRASHES, MAX_CRASH_BYTES
from tests.fakes.clock import MovableClock

DESKTOP = {"X-Atlas-Client-Version": "0.1.10"}


def kept() -> list[str]:
    return sorted(path.name for path in paths.desktop_crashes_dir().glob("*.dmp"))


def test_the_desktop_sends_a_crash_report_and_the_server_keeps_it_privately(
    client: TestClient, browser: TestClient
) -> None:
    assert browser.post("/client/crashes", content=b"MDMP").status_code == 401

    response = client.post("/client/crashes", content=b"MDMP crash", headers=DESKTOP)

    assert response.status_code == 200
    [name] = kept()
    assert response.json() == {"id": name.removesuffix(".dmp")}
    assert name.endswith("-0.1.10.dmp")
    report = paths.desktop_crashes_dir() / name
    assert report.read_bytes() == b"MDMP crash"
    assert stat.S_IMODE(report.stat().st_mode) == 0o600


def test_a_report_too_big_or_empty_is_refused_and_nothing_is_kept(client: TestClient) -> None:
    too_big = client.post("/client/crashes", content=b"x" * (MAX_CRASH_BYTES + 1), headers=DESKTOP)
    empty = client.post("/client/crashes", content=b"", headers=DESKTOP)

    assert (too_big.status_code, empty.status_code) == (413, 400)
    assert kept() == []
    assert list(paths.desktop_crashes_dir().glob("*")) == []


def test_only_the_newest_reports_are_kept(client: TestClient, clock: MovableClock) -> None:
    sent: list[str] = []
    for n in range(KEPT_CRASHES + 2):
        clock.now += timedelta(seconds=1)
        report = client.post("/client/crashes", content=f"MDMP {n}".encode(), headers=DESKTOP)
        sent.append(report.json()["id"])

    assert kept() == sorted(f"{id}.dmp" for id in sent[2:])


def test_a_version_that_is_no_version_is_refused_and_a_missing_one_kept_as_unknown(
    client: TestClient,
) -> None:
    refused = client.post(
        "/client/crashes", content=b"MDMP", headers={"X-Atlas-Client-Version": "../x"}
    )
    assert refused.status_code == 426
    assert kept() == []

    response = client.post("/client/crashes", content=b"MDMP")

    assert response.status_code == 200
    [name] = kept()
    assert name.endswith("-unknown.dmp")
    assert [p.parent for p in paths.atlas_home().rglob("*.dmp")] == [paths.desktop_crashes_dir()]


def test_a_folder_left_open_to_others_is_made_private_again(client: TestClient) -> None:
    paths.desktop_crashes_dir().mkdir(parents=True)
    paths.desktop_crashes_dir().chmod(0o755)

    client.post("/client/crashes", content=b"MDMP", headers=DESKTOP)

    assert stat.S_IMODE(paths.desktop_crashes_dir().stat().st_mode) == 0o700
