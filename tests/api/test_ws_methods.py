"""The /ws method table: every method the contract names is answered, and nothing else is."""

import pytest

from atlas.api.contracts.registry import METHODS
from atlas.api.ws import HANDLERS
from tests.api.rpc import Rpc, RpcError

METHOD_NOT_FOUND = -32601


def test_every_method_in_the_contract_has_a_handler_and_every_handler_a_contract(
    rpc: Rpc,
) -> None:
    unanswered: list[str] = []
    for method in sorted(set(METHODS) | set(HANDLERS)):
        try:
            rpc.call(method, {})
        except RpcError as refused:
            if refused.code == METHOD_NOT_FOUND:
                unanswered.append(method)

    assert unanswered == []


@pytest.mark.parametrize(
    "params,expected",
    [
        ({}, "Name: Field required."),
        ({"name": 7}, "Name: Input should be a valid string."),
    ],
)
def test_invalid_field_has_guidance_without_repeating_input_or_schema(
    rpc: Rpc, params: dict[str, object], expected: str
) -> None:
    with pytest.raises(RpcError) as refused:
        rpc.call("rep.rename", params)
    assert refused.value.code == -32602
    assert refused.value.message == expected
    assert "input_value" not in refused.value.message
    assert "errors.pydantic.dev" not in refused.value.message


@pytest.mark.parametrize(
    "method,params,expected",
    [
        (
            "approval.decide",
            {"approval_id": "probe", "decision": "approve", "edits": {"subject": 123}},
            "Check edits and try again.",
        ),
        (
            "connection.start",
            {"provider": "google", "settings": {"PRIVATE_TEST_MARKER": ["x"]}},
            "Check settings and try again.",
        ),
        ("skill.import", {"files": {"PRIVATE_FILENAME_MARKER": 123}}, "Check files and try again."),
        (
            "rep.rename",
            {"name": "QA", "PRIVATE_TEST_MARKER": "secret"},
            "Remove unsupported fields and try again.",
        ),
    ],
)
def test_invalid_nested_or_unknown_fields_never_expose_union_branches_or_provided_keys(
    rpc: Rpc, method: str, params: dict[str, object], expected: str
) -> None:
    with pytest.raises(RpcError) as refused:
        rpc.call(method, params)
    assert refused.value.code == -32602
    assert refused.value.message == expected


@pytest.mark.parametrize(
    "method,params,expected",
    [
        (
            "prompt.submit",
            {"session_id": "probe", "text": "Read", "file_ids": ["PRIVATE_FILE_MARKER"] * 21},
            "File ids: Use at most 20 items.",
        ),
        (
            "task.answer",
            {"task_id": "probe", "text": "Read", "file_ids": ["PRIVATE_FILE_MARKER"] * 11},
            "File ids: Use at most 10 items.",
        ),
        (
            "webhook.create",
            {"routine_id": "PRIVATE_ROUTINE_MARKER", "fields": []},
            "Fields: Use at least 1 item.",
        ),
    ],
)
def test_collection_limits_keep_numeric_guidance_without_input_or_schema(
    rpc: Rpc, method: str, params: dict[str, object], expected: str
) -> None:
    with pytest.raises(RpcError) as refused:
        rpc.call(method, params)
    assert refused.value.code == -32602
    assert refused.value.message == expected
    assert "PRIVATE_" not in refused.value.message
    assert "input_value" not in refused.value.message
    assert "errors.pydantic.dev" not in refused.value.message
