"""Dataverse sales metadata limits records to known tables, scalar business columns and types."""

import math
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, cast
from uuid import UUID

from atlas.integrations.errors import ProviderError

type Json = dict[str, Any]

FIELDS: dict[str, frozenset[str]] = {
    "lead": frozenset(
        {
            "subject",
            "firstname",
            "lastname",
            "companyname",
            "emailaddress1",
            "telephone1",
            "jobtitle",
            "description",
        }
    ),
    "contact": frozenset(
        {
            "firstname",
            "lastname",
            "emailaddress1",
            "telephone1",
            "mobilephone",
            "jobtitle",
            "description",
        }
    ),
    "account": frozenset(
        {"name", "accountnumber", "websiteurl", "telephone1", "description", "numberofemployees"}
    ),
    "opportunity": frozenset(
        {"name", "description", "estimatedvalue", "estimatedclosedate", "closeprobability"}
    ),
    "task": frozenset(
        {
            "subject",
            "description",
            "scheduledstart",
            "scheduledend",
            "percentcomplete",
            "actualdurationminutes",
        }
    ),
    "annotation": frozenset({"subject", "notetext"}),
}
_READ_FIELDS = frozenset({"createdon", "modifiedon", "statecode", "statuscode", "versionnumber"})
_SCALARS = frozenset(
    {
        "String",
        "Memo",
        "Boolean",
        "Integer",
        "BigInt",
        "Double",
        "Decimal",
        "Money",
        "DateTime",
        "Uniqueidentifier",
    }
)
_NAME = re.compile(r"[a-z][a-z0-9_]{0,99}")


def logical_name(value: object) -> str:
    if not isinstance(value, str) or value not in FIELDS:
        raise ProviderError(
            "not_allowed", "Choose a supported sales table: " + ", ".join(FIELDS) + "."
        )
    return value


@dataclass(frozen=True)
class SalesTable:
    logical: str
    entity_set: str
    primary_id: str
    concurrency: bool
    columns: dict[str, Json]

    def column(self, name: str, *, operation: str = "read") -> Json:
        """Return verified column metadata or refuse a field outside supported business access."""
        data = self.columns.get(name)
        allowed = (
            FIELDS[self.logical]
            if operation != "read"
            else FIELDS[self.logical] | _READ_FIELDS | {self.primary_id}
        )
        permission = {
            "read": "IsValidForRead",
            "create": "IsValidForCreate",
            "update": "IsValidForUpdate",
        }[operation]
        if name not in allowed or data is None or data.get(permission) is not True:
            raise ProviderError(
                "not_allowed", f"{name} is not a supported {operation} column of {self.logical}."
            )
        if operation != "read" and data.get("AttributeType") not in _SCALARS:
            raise ProviderError(
                "not_allowed",
                "This column needs a separately supported relationship or choice operation.",
            )
        return data

    def fields(self, values: Json, *, operation: str) -> Json:
        for name, value in values.items():
            checked_value(self.column(name, operation=operation), value)
        return values


def from_answers(logical: str, definition: Json, attributes: Json) -> SalesTable:
    """Accept only the selected table's normal entity-set and column identifiers."""
    entity, primary = definition.get("EntitySetName"), definition.get("PrimaryIdAttribute")
    if (
        definition.get("LogicalName") != logical
        or not isinstance(entity, str)
        or _NAME.fullmatch(entity) is None
        or not isinstance(primary, str)
        or _NAME.fullmatch(primary) is None
    ):
        raise ProviderError("failed", "Dataverse returned an invalid sales table definition.")
    rows = attributes.get("value")
    if not isinstance(rows, list):
        raise ProviderError("failed", "Dataverse returned no column definitions.")
    columns: dict[str, Json] = {}
    for item in cast(list[object], rows):
        if isinstance(item, dict):
            data = cast(Json, item)
            name = data.get("LogicalName")
            if isinstance(name, str) and _NAME.fullmatch(name):
                columns[name] = data
    return SalesTable(
        logical, entity, primary, definition.get("IsOptimisticConcurrencyEnabled") is True, columns
    )


def checked_value(column: Json, value: object) -> None:
    """Validate scalar business data before it reaches a record write or filter."""
    kind = column.get("AttributeType")
    required = column.get("RequiredLevel", {})
    if value is None:
        if isinstance(required, dict) and cast(Json, required).get("Value") == "SystemRequired":
            raise ProviderError("failed", "A system-required column cannot be null.")
        return
    valid = False
    if kind in {"String", "Memo"}:
        valid = isinstance(value, str) and len(value) <= 100_000
        maximum = column.get("MaxLength")
        valid = valid and (not isinstance(maximum, int) or len(cast(str, value)) <= maximum)
    elif kind == "Boolean":
        valid = isinstance(value, bool)
    elif kind in {"Integer", "BigInt", "Double", "Decimal", "Money"}:
        valid = (
            isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)
        )
        if kind in {"Integer", "BigInt"}:
            valid = valid and isinstance(value, int)
        if valid and isinstance(value, int | float):
            for key, lower in (("MinValue", True), ("MaxValue", False)):
                bound = column.get(key)
                if isinstance(bound, int | float):
                    valid = valid and (value >= bound if lower else value <= bound)
    elif kind in {"DateTime", "Uniqueidentifier"} and isinstance(value, str):
        try:
            if kind == "DateTime":
                datetime.fromisoformat(value.replace("Z", "+00:00"))
            else:
                UUID(value)
            valid = True
        except ValueError:
            pass
    if not valid:
        raise ProviderError(
            "failed",
            f"{column.get('LogicalName', 'The column')} needs a valid {kind} value"
            " within its limits.",
        )


def filter_literal(column: Json, value: object) -> str:
    checked_value(column, value)
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        if column.get("AttributeType") == "Uniqueidentifier":
            return str(UUID(value))
        return (
            value
            if column.get("AttributeType") in {"DateTime", "Uniqueidentifier"}
            else "'" + value.replace("'", "''") + "'"
        )
    return str(value)
