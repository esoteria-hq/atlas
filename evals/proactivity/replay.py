"""Direct Atlas replays through public HTTP/socket seams using synthetic providers."""

import os
import tempfile
import time
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import httpx
import httpx2

from atlas import bringing, config
from atlas.api.app import create_app
from atlas.harness.model_apis import api_of
from atlas.integrations.providers import Providers
from evals.proactivity.audit import AuditTransport
from evals.proactivity.fixtures import connect_crm, seed
from evals.proactivity.scoring import score
from evals.runner import vault_key
from tests.api.google_accounts import connect_microsoft
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.test_graph_events import ROUTE, SECRET
from tests.api.test_graph_mail_catchup import bind
from tests.fakes.clock import MovableClock
from tests.fakes.fake_hubspot import FakeHubSpot
from tests.fakes.fake_microsoft import FakeMicrosoft, OutlookMail


def settled(rpc: Rpc, *, prior: int, seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        tasks = rpc.call("task.list")["tasks"]
        if len(tasks) > prior and not any(task["status"] in {"ready", "running"} for task in tasks):
            return all(task["status"] in {"completed", "waiting"} for task in tasks)
        time.sleep(0.025)
    return False


def phase(
    rpc: Rpc,
    browser: Any,
    microsoft: FakeMicrosoft,
    clock: MovableClock,
    audit: AuditTransport,
    event: dict[str, Any],
    seconds: float,
    hubspot: FakeHubSpot,
) -> dict[str, Any]:
    prior_tasks = len(rpc.call("task.list")["tasks"])
    before = len(audit.records)
    source_start = (len(microsoft.requests), len(hubspot.requests))
    before_cards = {card["id"] for card in rpc.call("execution.list")["cards"]}
    microsoft.mailbox("rep@contoso.com").add(
        OutlookMail(
            event["id"],
            event["thread"],
            event["sender"],
            event["subject"],
            text=event["body"],
            folder=event.get("folder", "inbox"),
            received=clock().isoformat(),
        )
    )
    started = time.monotonic()
    receipt = browser.post(
        "/events/graph/" + ROUTE,
        json={
            "value": [
                {
                    "subscriptionId": "sub-mail",
                    "clientState": SECRET,
                    "tenantId": "tenant-one",
                    "changeType": "created",
                    "resource": "me/messages/" + event["id"],
                    "resourceData": {"id": event["id"], "@odata.etag": "fixture-" + event["id"]},
                }
            ]
        },
    )
    complete = receipt.status_code == 202 and settled(rpc, prior=prior_tasks, seconds=seconds)
    cards = [card for card in rpc.call("execution.list")["cards"] if card["id"] not in before_cards]
    records = [record for record in audit.records[before:] if not record["side_call"]]
    problems = score(
        event["expected"], cards, [record for record in audit.records if not record["side_call"]]
    )
    reads = [
        {"provider": "microsoft", "path": request.url.path}
        for request in microsoft.requests[source_start[0] :]
        if request.method == "GET"
    ]
    reads += [
        {"provider": "hubspot", "path": request.url.path}
        for request in hubspot.requests[source_start[1] :]
        if request.url.path.endswith("/search")
    ]
    for required in event["expected"].get("required_provider_reads", []):
        if not any(
            read["provider"] == required["provider"] and read["path"].endswith(required["path"])
            for read in reads
        ):
            problems.append("missing actual provider read: " + required["path"])
    waiting = [task for task in rpc.call("task.list")["tasks"] if task["status"] == "waiting"]
    owned_cards = {card["id"] for card in cards if card["needs_you"]}
    if any(task["id"] not in owned_cards for task in waiting):
        complete = False
    if not complete:
        problems.append("event execution did not finish or wait on a card")
    return {
        "event_id": event["id"],
        "complete": complete,
        "cards": cards,
        "problems": problems,
        "latency_seconds": time.monotonic() - started,
        "model_calls": len(records),
        "trace": records,
        "provider_reads": reads,
    }


def execute(
    model: str, case: dict[str, Any], audit: AuditTransport, key: str, seconds: float
) -> dict[str, Any]:
    clock = MovableClock(datetime(2026, 10, 9, 15, tzinfo=UTC))
    microsoft = FakeMicrosoft(clock)
    hubspot = FakeHubSpot(clock)
    blocked_public: list[str] = []

    def public_unavailable(request: httpx.Request) -> httpx.Response:
        blocked_public.append(str(request.url))
        return httpx.Response(503, json={"error": "No synthetic public-source fixture is defined."})

    providers = [microsoft.provider()] + ([hubspot.provider()] if case.get("crm_contacts") else [])
    app = create_app(
        openai=audit.client(key),
        providers=Providers(
            *providers,
            public_http=httpx.AsyncClient(transport=httpx.MockTransport(public_unavailable)),
        ),
        clock=clock,
        language_model=replace(config.language_model(), model=model),
        observe_sources=True,
        learn_your_voice=False,
    )
    with rep_client(app) as browser, browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        account = connect_microsoft(rpc, browser, microsoft, "rep@contoso.com")
        bootstrap_complete = settled(rpc, prior=0, seconds=seconds)
        if case.get("crm_contacts"):
            prior = len(rpc.call("task.list")["tasks"])
            connect_crm(rpc, browser, hubspot)
            bootstrap_complete = settled(rpc, prior=prior, seconds=seconds) and bootstrap_complete
        bootstrap_cards = rpc.call("execution.list")["cards"]
        seed(case, microsoft, hubspot, clock)
        bind(account)
        phases = [
            phase(rpc, browser, microsoft, clock, audit, event, seconds, hubspot)
            for event in case["events"]
        ]
        writes = [
            request.url.path
            for request in microsoft.requests
            if request.method not in {"GET", "HEAD"}
            and request.url.path != "/common/oauth2/v2.0/token"
        ]
        return {
            "bootstrap_complete": bootstrap_complete,
            "bootstrap_cards": bootstrap_cards,
            "phases": phases,
            "external_writes": writes + [request.url.path for request in hubspot.writes],
            "provider_reads": [
                {"provider": "microsoft", "path": request.url.path}
                for request in microsoft.requests
                if request.method == "GET"
            ]
            + [
                {"provider": "hubspot", "path": request.url.path}
                for request in hubspot.requests
                if request.url.path.endswith("/search")
            ],
            "blocked_public_requests": blocked_public,
            "cost": rpc.call("cost.read"),
        }


def run_case(
    model: str,
    case: dict[str, Any],
    *,
    upstream: httpx2.AsyncBaseTransport,
    mode: str,
    key: str = "sk-eval-synthetic",
    seconds: float = 12,
) -> dict[str, Any]:
    if mode not in {"live", "scripted"}:
        raise ValueError("Choose live or scripted provenance explicitly.")
    previous = os.environ.get("ATLAS_HOME")
    started = time.monotonic()
    audit = (
        AuditTransport(upstream, api_of(model).base_url)
        if mode == "live"
        else AuditTransport(upstream)
    )
    try:
        with tempfile.TemporaryDirectory(prefix="atlas-proactivity-eval-") as home:
            os.environ["ATLAS_HOME"] = home
            os.environ["ATLAS_VAULT_KEY"] = vault_key()
            if (level := case.get("bringing")) is not None:
                if level not in {"quiet", "balanced", "eager"}:
                    raise ValueError(f"Unsupported bringing level: {level!r}")
                bringing.save_level(level)
            result = execute(model, case, audit, key, seconds)
    finally:
        if previous is None:
            os.environ.pop("ATLAS_HOME", None)
        else:
            os.environ["ATLAS_HOME"] = previous
    complete = result["bootstrap_complete"] and all(phase["complete"] for phase in result["phases"])
    return {
        "case_id": case["id"],
        "model": model,
        "mode": mode,
        "execution_status": "complete" if complete else "incomplete",
        "judgment_status": "human_review_pending" if mode == "live" else "not_evaluated_scripted",
        "automatic_checks_passed": complete
        and not result["bootstrap_cards"]
        and not result["external_writes"]
        and not any(phase["problems"] for phase in result["phases"]),
        "latency_seconds": time.monotonic() - started,
        "model_calls": sum(not record["side_call"] for record in audit.records),
        "side_calls": sum(record["side_call"] for record in audit.records),
        "usage": [record["usage"] for record in audit.records],
        **result,
    }
