"""Read dated cash scenarios as JSON on stdin and emit exact balances without confidence claims."""

import json
import sys
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any


def money(value: object) -> Decimal:
    amount = Decimal(str(value))
    if not amount.is_finite() or abs(amount) > Decimal("1000000000000000"):
        raise ValueError("Amounts must be finite and within the supported range.")
    if amount != amount.quantize(Decimal("0.01")):
        raise ValueError("Amounts must use whole cents; convert currency precision explicitly.")
    return amount


def forecast(request: dict[str, Any]) -> dict[str, Any]:
    """Compute supplied scenarios only; reject flows outside the inclusive dated horizon."""
    start = date.fromisoformat(request["as_of"])
    end = date.fromisoformat(request["through"])
    if start > end:
        raise ValueError("The forecast end must follow its opening date.")
    currency = request["currency"]
    if not isinstance(currency, str) or len(currency) != 3 or not currency.isalpha():
        raise ValueError("Provide a three-letter currency and use it for every amount.")
    opening = money(request["opening_balance"])
    scenarios = request["scenarios"]
    if not isinstance(scenarios, dict) or not 1 <= len(scenarios) <= 10:
        raise ValueError("Provide between one and ten named scenarios.")
    outcomes: dict[str, Any] = {}
    endings: list[Decimal] = []
    for name, flows in scenarios.items():
        if not isinstance(name, str) or not name.strip() or len(name) > 100:
            raise ValueError("Each scenario needs a short name.")
        if not isinstance(flows, list) or len(flows) > 10000:
            raise ValueError("Each scenario accepts at most 10,000 dated flows.")
        balance = minimum = opening
        minimum_date = start.isoformat()
        balances = [{"date": start.isoformat(), "balance": f"{opening:.2f}"}]
        dated: dict[date, Decimal] = {}
        for flow in flows:
            at = date.fromisoformat(flow["date"])
            if not start <= at <= end:
                raise ValueError("Every flow must be inside the forecast horizon.")
            dated[at] = dated.get(at, Decimal(0)) + money(flow["amount"])
        for at, amount in sorted(dated.items()):
            balance += amount
            balances.append({"date": at.isoformat(), "balance": f"{balance:.2f}"})
            if balance < minimum:
                minimum, minimum_date = balance, at.isoformat()
        endings.append(balance)
        outcomes[name] = {
            "balances": balances,
            "ending_balance": f"{balance:.2f}",
            "minimum_balance": f"{minimum:.2f}",
            "minimum_date": minimum_date,
        }
    return {
        "currency": currency.upper(),
        "as_of": start.isoformat(),
        "through": end.isoformat(),
        "scenarios": outcomes,
        "ending_range": {"minimum": f"{min(endings):.2f}", "maximum": f"{max(endings):.2f}"},
        "basis": "Supplied dated scenarios, not statistical confidence intervals.",
    }


if __name__ == "__main__":
    try:
        print(json.dumps(forecast(json.load(sys.stdin))))
    except (ValueError, InvalidOperation, KeyError, TypeError) as error:
        print(json.dumps({"error": str(error)}))
        sys.exit(1)
