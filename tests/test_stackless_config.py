"""Stackless configuration disables invalid prices and preserves block-form profile settings."""

import pytest
import yaml

from atlas import business_address, config, paths


@pytest.mark.parametrize("section", ["true", "42", "[blitz_result]", "{blitz_result: true}"])
def test_invalid_price_list_shape_disables_service(section: str) -> None:
    paths.config_file().write_text(f"price_list: {section}\n")
    assert config.price_list() is None


def test_saving_a_block_address_preserves_other_settings_and_comments() -> None:
    path = paths.config_file()
    path.write_text(
        "# Profile settings\nrep_name: Dana\nbusiness_address:\n"
        "  company: Acme\n  address: |\n    1 Main St\n    Austin, TX\n"
        "# Keep the share\nblitz_share:\n  requests_a_second: 2\n  records_a_month: 100\n"
    )

    saved = business_address.save_business_address("Acme & Co", "2 New St, Austin, TX")

    assert business_address.business_address() == saved
    assert config.rep_name() == "Dana"
    assert config.blitz_share() == config.BlitzShare(requests_a_second=2, records_a_month=100)
    assert "# Profile settings" in path.read_text() and "# Keep the share" in path.read_text()
    assert yaml.safe_load(path.read_text())["business_address"]["address"] == saved.address
