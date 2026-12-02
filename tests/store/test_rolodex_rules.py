"""What an address says on its own: the company domain it belongs to, and whether only a robot
sends from it (audit 2026-11-16, issue 10: country domains)."""

import pytest

from atlas.store.rolodex_people import outside
from atlas.store.rolodex_rules import company_domain, robot_address


@pytest.mark.parametrize(
    ("address", "domain"),
    [
        ("dana@acme.com.sg", "acme.com.sg"),
        ("li@mail.corp.com.cn", "corp.com.cn"),
        ("g@dept.gov.uk", "dept.gov.uk"),
        ("ok@eng.acme.co.uk", "acme.co.uk"),
        ("ok@eng.acme.com", "acme.com"),
        ("u@gmail.com", None),
        ("x@localhost", None),
    ],
)
def test_a_company_is_known_by_its_registrable_domain_under_a_country_suffix(
    address: str, domain: str | None
) -> None:
    assert company_domain(address) == domain


def test_a_client_at_another_company_under_the_users_country_suffix_is_outside() -> None:
    assert outside("client@bigbank.com.sg", frozenset({"me@mycorp.com.sg"}))


@pytest.mark.parametrize(
    ("address", "robot"),
    [
        ("jane@news.co.uk", False),
        ("jane@news.com", False),
        ("jane@alerts.io", False),
        ("security@updates.linear.app", True),
        ("jane@notifications.x.com", True),
        ("team@mail.baseten.co", True),
        ("team@mail.acme.co.uk", True),
        ("team@mail.ru", False),
    ],
)
def test_a_notice_domain_is_a_robots_only_before_the_companys_own(
    address: str, robot: bool
) -> None:
    assert robot_address(address) is robot
