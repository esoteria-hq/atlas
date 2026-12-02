"""The Account's Plan as the gateway answers it, not the engine: `GET /account/plan`, and the body
of the 402 a request gets when the Plan doesn't let it through
(docs/adr/2026-10-17-the-gateway-checks-plans-and-a-builder-makes-profiles.md). The gateway may not
import `atlas.api`, so it answers plain JSON this model checks (`tests/gateway/test_plans.py`)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

type PlanState = Literal["ok", "no-plan", "setting-up", "full", "locked"]
type PlanKind = Literal["paid", "free"]


class PlanView(BaseModel):
    """`plan`: "ok" (Atlas works), "no-plan" (Start your plan), "setting-up" (paid, being built),
    "full" (the server has no room; on the waiting list), "locked" (the Plan ended; the data is
    kept until `kept_until`). `kind` and `until` (Unix seconds: the paid period's end, or a Free
    plan's, null for none) and `since` (when it started) describe the Plan, null without one;
    `renews`: a paid Plan Stripe charges again at `until` (false once cancelled, and for a Free
    plan). `ended_at`: when a Locked Account's Plan ended. `payment_failed`: a renewal's payment
    failed and Atlas works for a few days more while the card is updated, until `works_until`.
    `manage`: the page that starts, restarts or manages the Plan. `price`: what a Plan costs, as
    Start your Atlas shows it ("$259 a month"), null where paying isn't set up or Stripe hasn't
    answered (and in a 402's body). `can_pay`: Esoteria takes payment on this server (Stripe and a
    price set up), whether or not the price was read."""

    model_config = ConfigDict(extra="forbid")
    plan: PlanState
    kind: PlanKind | None
    until: float | None
    since: float | None
    kept_until: float | None
    ended_at: float | None
    renews: bool
    payment_failed: bool
    works_until: float | None
    manage: str
    price: str | None
    can_pay: bool
