"""atlas.card_kinds: one closed list of card kinds, which the wire takes as it is, and each
kind's facts in one record."""

import pytest
from pydantic import TypeAdapter, ValidationError

from atlas.api.contracts.approvals import ApprovalKind
from atlas.card_kinds import KINDS, CardKind, facts, in_family, request_kind


@pytest.mark.parametrize("kind", KINDS)
def test_the_wire_takes_every_kind_the_store_keeps(kind: CardKind) -> None:
    assert TypeAdapter(ApprovalKind).validate_python(kind) == kind


def test_the_wire_refuses_a_kind_the_store_doesnt_keep() -> None:
    with pytest.raises(ValidationError):
        TypeAdapter(ApprovalKind).validate_python("fax.send")


@pytest.mark.parametrize("kind", KINDS)
def test_a_chat_draft_and_only_a_chat_draft_has_a_name_for_its_wake(kind: CardKind) -> None:
    assert (facts(kind).draft_name is not None) == (kind in in_family("draft"))


def test_a_request_card_is_found_by_the_provider_whose_api_it_calls() -> None:
    assert request_kind("google") == "google.request"
    assert facts(request_kind("microsoft")).request_provider == "microsoft"
    with pytest.raises(KeyError):
        request_kind("slack")


@pytest.mark.parametrize("kind", KINDS)
def test_a_request_card_acts_through_the_connection_of_the_provider_whose_api_it_calls(
    kind: CardKind,
) -> None:
    provider = facts(kind).request_provider
    if provider is not None:
        assert facts(kind).account_providers == (provider,)
