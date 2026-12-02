"""Atlas works a page: click, type, choose, press keys, scroll, go back, use tabs, upload a file.
Every action answers the page as it stands once it has settled."""

import time
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from tests import page_view
from tests.conftest import ASKER, GIVE_UP_AFTER, service_on

type Json = dict[str, object]


def open_page(service: TestClient, url: str) -> Json:
    response = service.post("/browser/navigate", json={"url": url, **ASKER})
    assert response.status_code == 200, response.json()
    return response.json()


def ref_of(page: Json, role: str, name: str | None = None, *, identity: str = "") -> int:
    """The number the page view gives the `role` element named `name` (`page_view.ref`)."""
    return page_view.ref(str(page["snapshot"]), role, name, identity=identity)


def act(service: TestClient, verb: str, **body: object) -> Json:
    response = service.post(f"/browser/{verb}", json={**body, **ASKER})
    assert response.status_code == 200, response.json()
    return response.json()


def test_price_comparisons_keep_visible_strikethrough_when_billing_changes(
    service: TestClient, pages: str
) -> None:
    page = open_page(service, f"{pages}/offer-pricing.html")
    assert 'strikethrough: "$20"' in str(page["snapshot"])
    assert 'strikethrough: "$7"' not in str(page["snapshot"])
    assert 'strikethrough: "$999"' not in str(page["snapshot"])
    assert 'strikethrough: "$998"' not in str(page["snapshot"])
    assert 'strikethrough: "$997"' not in str(page["snapshot"])
    assert 'strikethrough: "$30"' in str(page["snapshot"])
    assert "$996" not in str(page["snapshot"]).split("Visible text formatting", 1)[-1]

    monthly = act(service, "click", ref=ref_of(page, "radio", "Pay monthly"))
    assert "$10" in str(monthly["snapshot"])
    assert 'strikethrough: "$20"' in str(monthly["snapshot"])


def test_typing_choosing_and_clicking_fill_and_save_a_form(service: TestClient, pages: str) -> None:
    page = open_page(service, f"{pages}/form.html")

    act(service, "type", ref=ref_of(page, "textbox", "Name"), text="Priya Rao")
    act(service, "select", ref=ref_of(page, "select", "Plan"), option="Team")
    saved = act(service, "click", ref=ref_of(page, "button", "Save lead"))

    assert "Saved Priya Rao on Team" in str(saved["snapshot"])


def test_a_number_from_an_earlier_snapshot_still_works_while_its_element_is_there(
    service: TestClient, pages: str
) -> None:
    page = open_page(service, f"{pages}/form.html")
    save = ref_of(page, "button", "Save lead")
    service.post("/browser/snapshot", json=ASKER)
    act(service, "type", ref=ref_of(page, "textbox", "Name"), text="Dana")

    saved = act(service, "click", ref=save)

    assert "Saved Dana on Starter" in str(saved["snapshot"])


def test_a_number_whose_element_is_gone_is_a_plain_error(service: TestClient, pages: str) -> None:
    page = open_page(service, f"{pages}/form.html")
    save = ref_of(page, "button", "Save lead")
    open_page(service, f"{pages}/next.html")

    response = service.post("/browser/click", json={"ref": save, **ASKER})

    assert response.status_code == 409
    assert response.json() == {
        "error": f"Element [{save}] isn't on the page any more: read the page again with "
        "ReadPageElements."
    }


def test_pressing_a_key_reaches_the_page(service: TestClient, pages: str) -> None:
    open_page(service, f"{pages}/form.html")

    page = act(service, "press", key="Escape")

    assert "Pressed Escape" in str(page["snapshot"])


def test_scrolling_down_brings_the_rest_of_the_page_into_view(
    service: TestClient, pages: str
) -> None:
    top = open_page(service, f"{pages}/form.html")

    act(service, "scroll", direction="down")
    page = act(service, "scroll", direction="down")

    assert "Bottom of the form" not in str(top["snapshot"])
    assert "Bottom of the form" in str(page["snapshot"])


def test_back_returns_to_the_page_before(service: TestClient, pages: str) -> None:
    page = open_page(service, f"{pages}/form.html")
    act(service, "click", ref=ref_of(page, "link", "Next page"))

    back = act(service, "back")

    assert back["title"] == "Lead form"


def test_a_link_that_opens_a_tab_can_be_listed_switched_to_and_closed(
    tmp_path: Path, pages: str
) -> None:
    # Normal multi-tab startup gets a generous deadline; timeout tests keep their short one.
    with service_on(tmp_path, give_up_after=10) as service:
        page = open_page(service, f"{pages}/form.html")
        act(service, "click", ref=ref_of(page, "link", "Open pricing in a new tab"))

        tabs = tabs_of(act(service, "tabs", action="list"))
        assert {"Lead form", "Acme pricing"} <= {tab["title"] for tab in tabs}
        pricing = next(tab["tab"] for tab in tabs if tab["title"] == "Acme pricing")

        switched = act(service, "tabs", action="switch", tab=pricing)
        assert cast(Json, switched["page"])["title"] == "Acme pricing"
        closed = tabs_of(act(service, "tabs", action="close", tab=pricing))
        assert "Acme pricing" not in {tab["title"] for tab in closed}


def tabs_of(answer: Json) -> list[dict[str, Any]]:
    return cast(list[dict[str, Any]], answer["tabs"])


def test_a_file_on_the_cloud_computer_can_be_attached_to_an_upload_field(
    service: TestClient, pages: str, data_dir: Path
) -> None:
    (data_dir / "work").mkdir(exist_ok=True)
    (data_dir / "work" / "leads.csv").write_text("name,plan\nPriya,Team\n")
    page = open_page(service, f"{pages}/form.html")

    uploaded = act(
        service,
        "upload",
        ref=ref_of(page, "file", "Attachment"),
        path=str(data_dir / "work" / "leads.csv"),
    )

    assert "Chosen leads.csv" in str(uploaded["snapshot"])


@pytest.mark.parametrize("path", ["/etc/hosts", "work/../browser-profile/Cookies"])
def test_only_files_in_the_downloads_and_work_folders_are_uploaded(
    service: TestClient, pages: str, data_dir: Path, path: str
) -> None:
    page = open_page(service, f"{pages}/form.html")
    target = path if path.startswith("/") else str(data_dir / path)

    response = service.post(
        "/browser/upload", json={"ref": ref_of(page, "file", "Attachment"), "path": target, **ASKER}
    )

    assert response.status_code == 404
    assert "work or downloads folder" in response.json()["error"]


def test_a_page_that_never_finishes_loading_is_given_up_on(data_dir: Path, pages: str) -> None:
    with service_on(data_dir, give_up_after=GIVE_UP_AFTER) as service:
        response = service.post("/browser/navigate", json={"url": f"{pages}/never-loads", **ASKER})

        assert response.status_code == 504
        assert response.json() == {
            "error": f"The page didn't settle within {GIVE_UP_AFTER:.0f} seconds. "
            "Inspect its current outcome before trying another action."
        }


def test_a_tab_that_crashed_is_opened_again_at_the_last_page(data_dir: Path, pages: str) -> None:
    # Successful recovery gets time for attachment; readiness-budget tests prove short deadlines.
    with service_on(data_dir, give_up_after=10) as service:
        open_page(service, f"{pages}/pricing.html")
        service.post("/browser/navigate", json={"url": "chrome://crash", **ASKER})
        recovered = service.post("/browser/snapshot", json=ASKER)
        assert recovered.status_code == 200, recovered.text
        page = recovered.json()
        assert page["title"] == "Acme pricing"
        assert page["notice"] == (
            f"The tab stopped answering, so Atlas opened {pages}/pricing.html again in a new one."
        )
        tabs = service.post("/browser/tabs", json={**ASKER, "action": "list"})
        assert tabs.status_code == 200, tabs.text
        assert len(tabs.json()["tabs"]) == 1


def test_an_action_the_browser_cant_do_keeps_its_reason(service: TestClient, pages: str) -> None:
    page = open_page(service, f"{pages}/form.html")

    response = service.post(
        "/browser/select",
        json={"ref": ref_of(page, "select", "Plan"), "option": "Platinum", **ASKER},
    )

    assert response.status_code == 502
    error = response.json()["error"]
    assert error.startswith("The browser couldn't do that: ")
    assert "Platinum" in error


def test_drag_one_element_onto_another(service: TestClient, pages: str) -> None:
    # Sweep prompt N05 (2026-10-21): with clicks only, Atlas couldn't swap two columns.
    page = open_page(service, f"{pages}/drag.html")
    dropped = act(
        service,
        "drag",
        ref=ref_of(page, "div", identity="a"),
        target=ref_of(page, "div", identity="b"),
    )
    assert dropped["title"] == "BA"  # the page writes its columns' order on a drop


def test_an_element_the_page_removed_is_gone_not_a_failure(service: TestClient, pages: str) -> None:
    # Sweep prompt D02 (2026-10-21): checking a click on an element the page had replaced
    # answered HTTP 500.
    page = open_page(service, f"{pages}/vanishing.html")
    ref = ref_of(page, "button", "Claim offer")
    time.sleep(2)
    gone = service.post("/browser/evidence", json={"ref": ref, **ASKER})
    assert gone.status_code == 409, gone.text
    assert "ReadPageElements" in gone.json()["error"]


def test_scroll_inside_one_box_by_screens(service: TestClient, pages: str) -> None:
    # browser-use scrolls a list inside the page by element and by pages; Atlas had only
    # whole-page screens.
    page = open_page(service, f"{pages}/scroll-box.html")
    scrolled = act(
        service, "scroll", direction="down", pages=2, ref=ref_of(page, "div", identity="box")
    )
    assert int(str(scrolled["title"])) > 0


def test_the_page_reads_as_clean_markdown_with_its_links(service: TestClient, pages: str) -> None:
    # browser-use's extract reads the page as Markdown; Atlas read numbered elements or fetched
    # the address again outside the browser, losing what only the browser shows.
    open_page(service, f"{pages}/pricing.html")
    read = service.post("/browser/read", json=ASKER)
    assert read.status_code == 200, read.text
    markdown = read.json()["markdown"]
    assert "$40 per seat" in markdown and "contact.html" in markdown, markdown


def test_a_long_page_reads_on_in_parts(service: TestClient, pages: str) -> None:
    open_page(service, f"{pages}/long-article.html")
    first = service.post("/browser/read", json=ASKER).json()
    assert first["chunks"] > 1 and first["next_start"], first["chunks"]
    assert "Section 1" in first["markdown"] and "Section 60" not in first["markdown"]
    last = first
    while last["next_start"]:
        last = service.post("/browser/read", json={**ASKER, "start": last["next_start"]}).json()
    assert "Section 60" in last["markdown"]


def test_search_find_and_scroll_to_words_on_the_live_page(service: TestClient, pages: str) -> None:
    # browser-use's search_page, find_elements and find_text, on the page as the browser has it.
    open_page(service, f"{pages}/long-article.html")
    searched = service.post("/browser/search", json={**ASKER, "pattern": "Section 42"})
    assert searched.status_code == 200, searched.text
    assert "Section 42" in searched.json()["text"]
    found = service.post("/browser/find", json={**ASKER, "selector": "h2", "most": 3})
    assert found.status_code == 200, found.text
    assert "Section 1" in found.json()["text"]
    none = service.post("/browser/find", json={**ASKER, "selector": "table.nowhere"})
    assert none.status_code == 200 and none.json()["text"] == "", none.text
    scrolled = service.post(
        "/browser/scroll", json={**ASKER, "direction": "down", "to_text": "Section 50"}
    )
    assert scrolled.status_code == 200, scrolled.text
    missing = service.post(
        "/browser/scroll", json={**ASKER, "direction": "down", "to_text": "No such words here"}
    )
    assert missing.status_code == 400


def test_a_dropdowns_options_are_listed(service: TestClient, pages: str) -> None:
    page = open_page(service, f"{pages}/form.html")
    ref = ref_of(page, "select", "Plan")
    listed = service.post("/browser/options", json={**ASKER, "ref": ref})
    assert listed.status_code == 200, listed.text
    assert listed.json()["text"].strip()
