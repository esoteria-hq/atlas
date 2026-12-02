"""The rep's clock: what the cloud computer starts for a task keeps the time zone the rep's profile
names on its requests (`Atlas-Rep-Timezone`); a name that isn't a zone this machine has is
ignored, and the last good one stays."""

from fastapi.testclient import TestClient

from tests.conftest import ASKER

ZONE = "Atlas-Rep-Timezone"
CLOCK = 'echo "TZ=$TZ"; date +%z'


def run(service: TestClient, command: str, zone: str | None = None) -> str:
    response = service.post(
        "/terminal/run",
        json={"command": command, "timeout": 10, **ASKER},
        headers={ZONE: zone} if zone is not None else {},
    )
    assert response.status_code == 200, response.json()
    return str(response.json()["output"])


def test_a_command_keeps_the_clock_of_the_zone_the_profile_names(service: TestClient) -> None:
    assert run(service, CLOCK, "Asia/Tokyo") == "TZ=Asia/Tokyo\n+0900\n"


def test_a_page_in_chrome_keeps_the_clock_of_the_zone_the_profile_names(
    service: TestClient, pages: str
) -> None:
    response = service.post(
        "/browser/navigate",
        json={"url": f"{pages}/clock.html", **ASKER},
        headers={ZONE: "Asia/Tokyo"},
    )

    assert response.status_code == 200, response.json()
    assert "Zone: Asia/Tokyo" in str(response.json()["snapshot"])


def test_until_the_profile_names_a_zone_commands_keep_the_machines_own(
    service: TestClient,
) -> None:
    assert run(service, 'echo "TZ=$TZ"') == "TZ=\n"


def test_a_name_that_isnt_a_zone_here_is_ignored_and_the_last_good_one_stays(
    service: TestClient,
) -> None:
    run(service, "true", "Asia/Tokyo")

    for said in (
        "../../../../etc/passwd",
        "Asia/../../../../etc/passwd",
        "Asia/../Asia/Kolkata",
        "/usr/share/zoneinfo/Asia/Kolkata",
        "Asia/Nowhere",
        "zone1970.tab",
        "leapseconds",
        "Asia/Tokyo extra",
        "America/Argentina/Buenos_Aires/Deeper",
        "",
    ):
        assert run(service, CLOCK, said) == "TZ=Asia/Tokyo\n+0900\n", said
