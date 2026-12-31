"""SalesforceOrg ORDER BY handles string fields where some records have empty strings."""

from datetime import UTC, datetime

from tests.fakes.salesforce_org import SalesforceOrg, account


def test_order_by_string_column_with_empty_and_non_empty_values() -> None:
    now = datetime(2026, 5, 1, tzinfo=UTC)
    org = SalesforceOrg(lambda: now)
    org.add(account("001A", "Alpha", modified=now, industry="Software"))
    org.add(account("001B", "Beta", modified=now))
    org.add(account("001C", "Gamma", modified=now, industry="Fintech"))

    rows = org.query("SELECT Id, Industry FROM Account ORDER BY Industry ASC", every=False)

    assert [row["Id"] for row in rows] == ["001B", "001C", "001A"]
