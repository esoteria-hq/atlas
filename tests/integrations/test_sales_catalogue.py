"""Complete native sales API discovery retains schemas and confines requests to vendor routes."""

import pytest

from atlas.integrations import sales_catalogue
from atlas.sales_apps import native_app
from atlas.sales_policy import operation_runs


@pytest.mark.parametrize("provider", ["clay", "hubspot", "pipedrive", "instantly"])
def test_published_operations_include_changes_and_have_valid_schemas(provider: str) -> None:
    operations = sales_catalogue.operations(provider)
    assert operations
    assert any(not operation.reads for operation in operations.values())
    for operation in operations.values():
        assert operation.path.startswith("/")
        assert operation.schema["additionalProperties"] is False
        assert operation.about
    app = native_app(provider)
    assert app is not None
    assert set(app.free) == {
        o.id
        for o in operations.values()
        if operation_runs(provider, o.id, method=o.method, path=o.path) == "reads"
    }
    assert set(app.never) == {
        o.id
        for o in operations.values()
        if operation_runs(provider, o.id, method=o.method, path=o.path) == "never"
    }


def test_instantly_contains_operations_outside_the_old_campaign_allowlist() -> None:
    operations = sales_catalogue.operations("instantly")
    assert len(operations) > 106
    assert any(o.method == "DELETE" and "/accounts/" in o.path for o in operations.values())


def test_salesforce_exposes_org_metadata_and_all_rest_verbs() -> None:
    operations = sales_catalogue.operations("salesforce")
    assert {"resources", "describe_objects", "describe_object", "query"} <= operations.keys()
    assert {o.method for o in operations.values()} >= {"GET", "POST", "PATCH", "PUT", "DELETE"}
    assert all("path" not in o.schema["properties"] for o in operations.values())
