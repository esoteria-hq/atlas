"""The page view the model reads after every browser action: one line per numbered element with
its role, name, value, states and the hints it needs to act, `## ` headings, the page's visible
words between them, and `*` only before an element new since the last look."""

import re

from fastapi.testclient import TestClient

from cloud_computer.answer_hiding import HIDDEN
from tests.conftest import ASKER
from tests.page_view import line_of, ref, refs
from tests.test_private_fill import EMAIL, OWNER, PASSWORD, fill, opened
from tests.test_private_fill_hiding import CODE


def view_of(service: TestClient, url: str) -> str:
    page = service.post("/browser/navigate", json={**ASKER, "url": url})
    assert page.status_code == 200, page.text
    return str(page.json()["snapshot"])


def unnumbered(view: str) -> list[str]:
    return [re.sub(r"\*?\[\d+\]", "[]", line) for line in view.splitlines()]


def test_each_element_is_one_line_of_role_name_value_states_and_hints(
    service: TestClient, pages: str
) -> None:
    view = view_of(service, f"{pages}/page-view.html")

    assert unnumbered(view) == [
        "## Book a demo",
        "Tell us about your team.",
        '[] textbox "Work email" required type=email placeholder="you@company.com" maxlength=80',
        # An empty password box shows no value, as Grok Bot's does (sand-browser-driver.mjs:1686).
        '[] textbox "Password" type=password',
        '[] date "Preferred day" format=YYYY-MM-DD',
        '[] select "Team size" = "11-50" options(5): 1-10 | 11-50 | 51-200 | 201-1000 | … 1 more',
        '[] checkbox "I agree to the terms" checked (in [])',
        '[] checkbox "Send me news" unchecked (in [])',
        "Book later",
        '[] button "More options" collapsed',
        '[] button "Talk to sales" (in [])',
        "[] button #unnamed",
        '[] textbox "Notes"',
        "[] div scrollable (0.0 pages above, 2.1 pages below) #box",
        "Row one",
        "Row two",
        "Row three",
        "Row four",
        "Row five",
        '[] iframe "Calendar"',
        '[] button "Pick a time"',
        "--- end of frame ---",
    ]


def test_a_tables_cells_stay_apart_and_page_words_never_look_like_an_element(
    service: TestClient, pages: str
) -> None:
    view = view_of(service, f"{pages}/page-view-words.html")

    assert [re.sub(r"^\[\d+\]", "[]", line) for line in view.splitlines()] == [
        "## Plans",
        '[] row "Plan | Seats | Price"',
        "[] row",
        '[] cell "Pro"',
        '[] cell "10"',
        '[] cell "$40"',
        "Owner | Dana Reyes",
        r"\[3] Smith, 2020. Pricing for small teams.",
        r"As shown in \[12], most teams pick Pro.",
        '[] button "Buy Pro"',
    ]
    assert ref(view, "button", "Buy Pro") == refs(view)[-1], "a citation is not an element"
    assert len(refs(view)) == 6, view


def page_line(view: str) -> tuple[float, float]:
    found = re.fullmatch(
        r"Page: (\d+\.\d) pages above, (\d+\.\d) pages below(; scroll down to see more)?\.",
        view.splitlines()[0],
    )
    assert found, view[:300]
    return float(found[1]), float(found[2])


def test_a_tall_page_says_how_much_of_it_is_above_and_below_the_screen(
    service: TestClient, pages: str
) -> None:
    view = view_of(service, f"{pages}/long-article.html")
    above, below = page_line(view)

    scrolled = service.post("/browser/scroll", json={**ASKER, "direction": "down", "pages": 2})

    assert view.splitlines()[0].endswith("; scroll down to see more."), view[:300]
    assert above == 0.0 and below > 5, view[:300]
    assert scrolled.status_code == 200, scrolled.text
    after_above, after_below = page_line(scrolled.json()["snapshot"])
    assert 1.5 <= after_above <= 2.5 and after_below < below, (after_above, after_below)


def test_a_page_that_fits_the_screen_says_nothing_of_scrolling(
    service: TestClient, pages: str
) -> None:
    assert view_of(service, f"{pages}/pricing.html").splitlines()[0] == "## Pricing"


def test_a_typed_value_shows_on_its_fields_line(service: TestClient, pages: str) -> None:
    view = view_of(service, f"{pages}/page-view.html")

    typed = service.post(
        "/browser/type",
        json={**ASKER, "ref": ref(view, "textbox", "Work email"), "text": "dana@acme.com"},
    )

    assert typed.status_code == 200, typed.text
    assert line_of(typed.json()["snapshot"], "textbox", "Work email").endswith(
        'textbox "Work email" = "dana@acme.com" required focused type=email '
        'placeholder="you@company.com" maxlength=80'
    )


def test_only_elements_new_since_the_last_look_are_starred(service: TestClient, pages: str) -> None:
    view = view_of(service, f"{pages}/page-view.html")
    more = ref(view, "button", "More options")

    clicked = service.post("/browser/click", json={**ASKER, "ref": more})

    assert "*" not in view, "a page just opened is all new, so nothing on it is marked"
    assert clicked.status_code == 200, clicked.text
    after = str(clicked.json()["snapshot"])
    starred = [line for line in after.splitlines() if line.startswith("*")]
    assert len(starred) == 1 and starred[0].endswith('button "Add a guest"'), after
    assert line_of(after, "button", "More options") == (
        f'[{more}] button "More options" expanded focused'
    )
    assert set(refs(view)) <= set(refs(after)), "the elements still there keep their numbers"


def test_a_name_holding_a_privately_filled_value_is_not_shown(
    service: TestClient, pages: str
) -> None:
    opened(service, f"{pages}/private-card-remember.html")

    fill(
        service,
        pages,
        {
            "id": "code",
            "kind": "security_code",
            "target": {"label": "Security code"},
            "value": CODE,
        },
    )
    view = service.post("/browser/snapshot", json=OWNER)

    assert view.status_code == 200, view.text
    assert CODE not in view.json()["snapshot"]
    assert line_of(view.json()["snapshot"], "checkbox").endswith(" checkbox unchecked #remember")


def test_a_box_atlas_filled_shows_as_filled_with_its_value_hidden(
    service: TestClient, pages: str
) -> None:
    # Grok Bot's driver writes value="<redacted>" for a secret field holding anything, a field
    # its fill marked among them (sand-browser-driver.mjs:1686-1702); live run
    # 2026-11-16-20-25-09-31054 read a filled box drawn with no value as "empty".
    opened(service, f"{pages}/private-login.html")

    fill(
        service,
        pages,
        {"id": "username", "kind": "username", "target": {"label": "Email"}, "value": EMAIL},
        {"id": "password", "kind": "password", "target": {"label": "Password"}, "value": PASSWORD},
    )
    view = service.post("/browser/snapshot", json=OWNER)

    assert view.status_code == 200, view.text
    snapshot = view.json()["snapshot"]
    assert '] textbox "Email" = "<redacted>" ' in line_of(snapshot, "textbox", "Email") + " "
    assert '] textbox "Password" = "<redacted>" ' in line_of(snapshot, "textbox", "Password") + " "
    assert HIDDEN not in snapshot, "the view itself carried a value the answer had to hide"


def test_a_region_shows_an_empty_password_box_as_empty(service: TestClient, pages: str) -> None:
    # A region is refused while any field holds what a private fill typed (`check_capture`:
    # every field it types is marked `data-secret`), so it only ever shows an empty one.
    opened(service, f"{pages}/private-login.html")

    regions = service.post("/browser/regions", json=OWNER)
    assert regions.status_code == 200, regions.text
    form = next(row for row in regions.json()["regions"] if row["role"] == "form")
    region = service.post("/browser/read-region", json={**OWNER, "scope_id": form["scope_id"]})

    assert region.status_code == 200, region.text
    line = line_of(region.json()["snapshot"], "textbox", "Password")
    assert re.sub(r" \(in .*\)$", "", line).endswith('textbox "Password" type=password'), line


def test_a_card_box_atlas_filled_shows_as_filled_however_short_its_value(
    service: TestClient, pages: str
) -> None:
    opened(service, f"{pages}/private-card.html")

    fill(
        service,
        pages,
        {
            "id": "code",
            "kind": "security_code",
            "target": {"label": "Security code"},
            "value": CODE,
        },
    )
    view = service.post("/browser/snapshot", json=OWNER)

    assert view.status_code == 200, view.text
    snapshot = view.json()["snapshot"]
    assert '"Security code" = "<redacted>"' in line_of(snapshot, "textbox", "Security code")
    assert " = " not in line_of(snapshot, "textbox", "Card number"), "an empty box shows empty"
    assert CODE not in snapshot
