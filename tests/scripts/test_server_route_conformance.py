"""Deployment smoke leaves routes alone; CI proves ownership on fresh profiles."""

import importlib
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest


@pytest.fixture
def conformance(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    directory = Path(__file__).resolve().parents[2] / "infra/server/conformance"
    monkeypatch.setattr(sys, "path", [str(directory), *sys.path])
    return importlib.import_module("infra.server.conformance.run")


def broker(
    monkeypatch: pytest.MonkeyPatch, conformance: ModuleType, *, refuse_claim: bool = False
) -> list[tuple[str, dict[str, str]]]:
    calls: list[tuple[str, dict[str, str]]] = []

    def probe(prefix: list[str], kind: str, target: Path, raw: str) -> dict[str, Any]:
        user, request = prefix[2], json.loads(raw)
        calls.append((user, request))
        if user == "atlas-gateway":
            return {"error": "Only Atlas's profiles may use the route broker."}
        if "profile" in request:
            return {"error": "A profile routes only its own notices."}
        if request["op"] == "forget":
            return {"forgotten": True}
        if user == "atlas-bob":
            return {"error": "That route belongs to another profile."}
        if refuse_claim:
            return {"error": "This profile holds as many routes as it may."}
        return {"callback_url": f"https://atlas.example/events/graph/{request['route']}"}

    monkeypatch.setitem(conformance._route_broker_checks.__globals__, "_probe", probe)
    return calls


def test_deployment_smoke_never_claims_or_forgets_an_existing_profiles_routes(
    conformance: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = broker(monkeypatch, conformance, refuse_claim=True)
    for _, check in conformance._route_broker_checks(
        conformance.Profile("alice"), conformance.Profile("bob")
    ):
        check()
    assert len(calls) == 2
    assert all(user == "atlas-gateway" or "profile" in request for user, request in calls)


def test_ci_ownership_probe_cleans_up_only_its_own_connection(
    conformance: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = broker(monkeypatch, conformance)
    checks = conformance._route_broker_checks(
        conformance.Profile("alice"), conformance.Profile("bob"), create=True
    )
    checks[-1][1]()
    (owner, claim), (other, competing), (cleaner, forgotten) = calls
    assert (owner, other, cleaner) == ("atlas-alice", "atlas-bob", "atlas-alice")
    assert claim == competing
    assert claim["connection_id"] == f"conformance-{claim['route']}"
    assert forgotten == {"op": "forget", "connection_id": claim["connection_id"]}


def test_failed_probe_setup_reports_the_refusal_without_claiming_as_another_profile(
    conformance: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = broker(monkeypatch, conformance, refuse_claim=True)
    checks = conformance._route_broker_checks(
        conformance.Profile("alice"), conformance.Profile("bob"), create=True
    )
    with pytest.raises(conformance.Failed, match="This profile holds as many routes as it may"):
        checks[-1][1]()
    assert len(calls) == 1
    assert calls[0][0] == "atlas-alice"
