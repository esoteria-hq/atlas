"""Chrome's profile lives in the data folder, so a site stays signed in across restarts."""

from pathlib import Path

from tests.conftest import ASKER, service_on


def test_a_site_signed_into_is_still_signed_in_after_the_service_restarts(
    tmp_path: Path, pages: str
) -> None:
    with service_on(tmp_path) as first:
        first.post("/browser/navigate", json={"url": f"{pages}/remember-me.html#sign-in", **ASKER})

    with service_on(tmp_path) as second:
        page = second.post(
            "/browser/navigate", json={"url": f"{pages}/remember-me.html", **ASKER}
        ).json()

    assert "Signed in as Dana" in page["snapshot"]
