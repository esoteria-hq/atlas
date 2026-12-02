"""The site a cloud computer input acts on, as Allow once's turn allowance matches it: the
registrable domain of the page the engine's live evidence names, never the model's words."""

import pytest

from atlas.tools.auto_review_calls import site_of


@pytest.mark.parametrize(
    ("evidence", "site"),
    [
        ({"url": "https://calendly.com/sam/30min"}, "calendly.com"),
        ({"url": "https://www.calendly.com/sam/30min/confirm"}, "calendly.com"),
        ({"url": "https://shop.acme.co.uk/basket"}, "acme.co.uk"),
        ({"url": "https://alice.github.io/notes"}, "alice.github.io"),
        ({"url": "http://192.168.0.1/admin"}, "192.168.0.1"),
        # A drag names its source page.
        ({"source": {"url": "https://app.hubspot.com/x"}, "target": {}}, "hubspot.com"),
    ],
)
def test_the_site_is_the_registrable_domain_of_the_page(
    evidence: dict[str, object], site: str
) -> None:
    assert site_of(evidence) == site


@pytest.mark.parametrize(
    "evidence",
    [None, {}, {"observation_id": "o1", "app": "editor"}, {"url": "about:blank"}, {"url": 3}],
)
def test_no_page_named_is_no_site(evidence: dict[str, object] | None) -> None:
    assert site_of(evidence) is None
