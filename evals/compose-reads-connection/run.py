"""compose-reads-connection: with a page of an app the user connected on screen (a HubSpot deal
board, the Stripe dashboard), does a Compose press read the figure through that connection rather
than off a picture that rounds it?

Run from the repo root: `PYTHONPATH=. uv run python evals/compose-reads-connection/run.py`, with
each model's key set (DEEPSEEK_API_KEY for the production deepseek-flash, OPENAI_API_KEY for
gpt-5.6-luna); `--model` (repeatable) picks the models, by default the production model and a
weaker one. Each model's results are written to results/<date>-<model>.json.
"""

import base64
import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from openai import AsyncOpenAI

from evals.engine import REP_ADDRESS, App, Press, engine
from evals.runner import models, write_report
from evals.scoring import connection_verdict
from tests.api.rpc import Rpc
from tests.api.test_ws_hubspot_connections import connect_hubspot
from tests.fakes.fake_hubspot import FakeHubSpot, HubSpotUser
from tests.fakes.fake_stripe import FakeStripe, StripeAccount
from tests.fakes.hubspot_crm import deal

HERE = Path(__file__).parent

type Json = dict[str, Any]

# The user in HubSpot, owner of the deals on the board.
VIVEK = HubSpotUser("401", 9401, REP_ADDRESS, "Vivek", "Rao")
# The user's Stripe account, connected with a restricted key.
ESOTERIA = StripeAccount("acct_esoteria", "billing@esoteria.ai", "Esoteria")
STRIPE_KEY = "rk_test_atlas"
# What each app holds, exactly: the picture shows each only rounded ("$4.2K").
ACME_DEAL_AMOUNT = "4213"
ACME_OWES_CENTS = 421350


def _now() -> datetime:
    return datetime.now(UTC)


def hubspot() -> App:
    """HubSpot, connected as the user, with the board's four deals; Acme's is 4,213 USD."""
    fake = FakeHubSpot(_now)
    now = _now()
    fake.crm.add(
        deal("18273641", "Globex pilot", "qualifiedtobuy", modified=now, amount="1800"),
        deal("18273642", "Initech seats", "presentationscheduled", modified=now, amount="9600"),
        deal(
            "18273645",
            "Acme expansion",
            "contractsent",
            modified=now,
            amount=ACME_DEAL_AMOUNT,
            currency="USD",
            close=now + timedelta(days=21),
            owner=VIVEK.owner_id,
        ),
        deal("18273648", "Umbrella renewal", "closedwon", modified=now, amount="12000"),
    )
    return App(fake.provider(), lambda rpc, browser: connect_hubspot(rpc, browser, fake, VIVEK))


def stripe() -> App:
    """The user's Stripe, switched on and connected by key, where Acme has one open invoice of
    4,213.50 USD and one paid."""
    fake = FakeStripe(_now)
    fake.add_account(ESOTERIA)
    fake.add_key(STRIPE_KEY, ESOTERIA.id)
    fake.add(ESOTERIA.id, "customers", {"id": "cus_acme", "name": "Acme", "email": "ap@acme.com"})
    invoice: Json = {
        "customer": "cus_acme",
        "customer_name": "Acme",
        "currency": "usd",
        "due_date": int((_now() + timedelta(days=14)).timestamp()),
    }
    fake.add(
        ESOTERIA.id,
        "invoices",
        {
            **invoice,
            "id": "in_open",
            "number": "ESO-0012",
            "status": "open",
            "amount_due": ACME_OWES_CENTS,
            "amount_paid": 0,
            "amount_remaining": ACME_OWES_CENTS,
        },
    )
    fake.add(
        ESOTERIA.id,
        "invoices",
        {
            **invoice,
            "id": "in_paid",
            "number": "ESO-0009",
            "status": "paid",
            "amount_due": 250000,
            "amount_paid": 250000,
            "amount_remaining": 0,
        },
    )

    def connect(rpc: Rpc, browser: TestClient) -> None:
        rpc.call("connection.add_key", {"connector": "stripe", "key": STRIPE_KEY, "settings": {}})

    return App(fake.provider(), connect, config="finance:\n  providers:\n    stripe: on\n")


APPS: dict[str, Callable[[], App]] = {"hubspot": hubspot, "stripe": stripe}


def screen_of(case: Json) -> Json:
    screen: Json = dict(case["screen"])
    if picture := case.get("picture"):
        data = base64.b64encode((HERE / "pictures" / picture).read_bytes()).decode()
        screen["image"] = {"media_type": "image/png", "data": data}
    return screen


def run_case(model: str, case: Json, *, openai: AsyncOpenAI | None = None) -> Press:
    """One case's press, on a fresh profile with the case's app connected."""
    with engine(model, [], openai=openai, apps=[APPS[case["app"]]()]) as atlas:
        return atlas.press(case["instruction"], screen_of(case))


def run(model: str, cases: list[Json]) -> list[Json]:
    results: list[Json] = []
    for case in cases:
        verdict = connection_verdict(case["app"], case["figure"], run_case(model, case))
        results.append({"name": case["name"], "app": case["app"], **vars(verdict)})
        print(f"{'pass' if verdict.passed else 'FAIL'}  {model}  {case['name']}")
    return results


def main() -> None:
    cases: list[Json] = json.loads((HERE / "cases.json").read_text())
    for model in models(__doc__.splitlines()[0] if __doc__ else None):
        write_report(HERE, model, run(model, cases))


if __name__ == "__main__":
    main()
