"""Scripted fake of Instantly's API v2, served to the engine's HTTP client in-process.

The fake is an httpx transport, so there is no network and no port: the engine's Instantly
provider is built on it (`fake.provider()`), and `fake.requests` records every request in order
(its method, path, query, the key it carried and the JSON body it sent).

    fake = FakeInstantly()
    fake.add_workspace("ws-acme", "Acme Outbound", key="key-acme")    # a key the rep could paste
    fake.add_webhook("ws-acme", "https://api.outboundsync.com/instantly/abc")
    germany = fake.add_campaign("ws-acme", "Germany", status=1, steps=[Step("Hi", "<p>Hi</p>")])
    fake.set_numbers(germany, emails_sent_count=120, reply_count_unique=6)    # its analytics
    fake.add_reply("ws-acme", germany, lead="anna@werk1.de", html="<p>Yes, let's talk</p>")
    fake.add_account("ws-acme", "priya@acme-mail.com")    # a sending account
    fake.add_lead("ws-acme", "jonas@werk2.de", campaign_id=germany)    # a teammate's lead
    fake.set_lead(germany, "anna@werk1.de", status=-1)    # Instantly marks her email bounced
    fake.answer("GET", "/api/v2/lead-lists", {"items": []})    # any other route

Instantly answers as its API v2 does (read 2026-10-10): every request carries the workspace's key as
`Authorization: Bearer`; `GET /api/v2/workspaces/current` answers the key's workspace (`id`, `name`,
`owner`); `GET /api/v2/campaigns` and `GET /api/v2/webhooks` answer a page of `items` and
`next_starting_after` (the last item's id while more follow; `limit`, `starting_after`), campaigns
narrowed by `search` (words in the name) and `status` (Instantly's number), those an AI Sales Agent
manages (`add_campaign(ai_sales_agent=True)`) left out unless `include_ai_sales_agent_campaigns` is
true ("excluded from the results by default", Instantly's OpenAPI description). `GET
/api/v2/campaigns/{id}` answers one, 404 for an id it doesn't know; `GET
/api/v2/campaigns/analytics` a list of each campaign's numbers (the workspace's, or the one `id`
names): `leads_count` the leads in it, every other count 0 unless set. `GET /api/v2/emails` pages
the workspace's emails newest first, narrowed by `campaign_id`, `email_type` (`received`, `sent`),
`is_unread`, `lead`, `min_timestamp_created`, `max_timestamp_created` and `mode`: the Unibox's
primary tab (`emode_focused`), its Others tab (`emode_others`) or both (`emode_all`); a reply is in
Others with `add_reply(focused=False)`. Instantly doesn't document what a request without `mode`
gets; the fake gives the primary tab alone, the example its description shows. `GET
/api/v2/accounts` pages the workspace's sending accounts (`fake.add_account`). `POST
/api/v2/campaigns` makes a campaign from its body, in draft (status 0) as Instantly makes every new
one; `PATCH /api/v2/campaigns/{id}` changes the fields it sends; `POST /api/v2/campaigns/{id}/pause`
and `/activate` set it paused (2) or active (1). `POST /api/v2/leads/add` adds up to 1,000 leads to
a campaign (400 over that, 404 for a campaign it doesn't know), skipping with `skip_if_in_workspace`
anyone already a lead anywhere in the workspace (`fake.add_lead`, as a teammate's campaign holds
them), and answers its counts (`leads_uploaded`, `skipped_count`, `invalid_email_count`,
`duplicate_email_count`, `duplicated_leads`, ...) and `created_leads` by their place in the request.
`POST /api/v2/leads/list` pages the workspace's leads (`limit`, `starting_after`), narrowed to one
campaign by `campaign`, each with the fields it was added with. `fake.leads_in(id)` and
`fake.campaign(id)` show what a campaign holds. Done-for-you orders (pre-warmed domains, the price
check, the order, the orders listed, a sending account's names and cancelling ordered mailboxes)
are `fake.orders`
(`tests/fakes/fake_instantly_orders.py`). A route given `fake.answer` answers that; one given
`fake.fail` is refused with Instantly's words. A route given `fake.cut_off` does what it says, then
drops the connection before answering; one given `fake.hold(method, path, hold)` waits at `hold` (a
`fake_openai.Hold`) before doing it; one given `fake.breaks(method, path)` raises an error that is
no provider's or network's (`Broken`), as a fault anywhere between Atlas and Instantly would.

A request with a key Instantly never gave, or one taken back (`fake.revoke(key)`, as the rep
deleting it in Instantly), is 401. A workspace whose plan has no API access
(`fake.without_api(workspace_id)`) answers every request 402; a key whose scopes don't reach
what was asked (`fake.scoped(key, "/api/v2/webhooks")`) is 403. Webhooks need Instantly's
Hypergrowth plan: a workspace without them (`fake.without_webhooks(...)`) answers that read 402
alone. `fake.busy(times, retry_after=)` answers the next `times` requests 429, as Instantly does
past its limits (100 a second, 6,000 a minute per workspace).
"""

import json
import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, cast

import httpx

from atlas.integrations.instantly import instantly_app
from atlas.integrations.providers import Provider
from tests.fakes.fake_instantly_orders import DoneForYou
from tests.fakes.fake_openai import Hold

type Json = dict[str, Any]

BASE = "https://api.instantly.ai/api/v2"


@dataclass(frozen=True)
class Recorded:
    method: str
    path: str
    params: dict[str, str]
    # The key the request carried; empty when it carried none.
    key: str
    # The JSON body it sent; None when it sent none.
    body: Any = None


@dataclass(frozen=True)
class Step:
    """One email of a campaign's sequence: its subject, its HTML body, and the days Instantly
    waits before the next one."""

    subject: str
    body: str
    delay: int = 3


@dataclass
class _Workspace:
    id: str
    name: str
    api: bool = True
    hypergrowth: bool = True
    webhooks: list[Json] = field(default_factory=list[Json])
    campaigns: list[Json] = field(default_factory=list[Json])
    emails: list[Json] = field(default_factory=list[Json])
    accounts: list[Json] = field(default_factory=list[Json])
    # Every lead in the workspace: its id, email (lowercase), campaign (None in no campaign) and
    # the other fields it was added with.
    leads: list[Json] = field(default_factory=list[Json])


class Broken(Exception):
    """A fault that is neither Instantly's answer nor the network's."""


class FakeInstantly(httpx.AsyncBaseTransport):
    def __init__(self) -> None:
        self.requests: list[Recorded] = []
        self._workspaces: dict[str, _Workspace] = {}
        # Each key Instantly gave, by the workspace it is for.
        self._keys: dict[str, str] = {}
        self._revoked: set[str] = set()
        # Paths a key's scopes don't reach.
        self._out_of_scope: dict[str, set[str]] = {}
        # How many ids it has handed out, so each is new.
        self._made = 0
        self._busy: list[float | None] = []
        # Each campaign's numbers, by its id, as Instantly's analytics name them.
        self._numbers: dict[str, Json] = {}
        self._answers: dict[tuple[str, str], Json | list[Json]] = {}
        self._failing: dict[tuple[str, str], tuple[int, str]] = {}
        self._cut_off: set[tuple[str, str]] = set()
        self._holds: dict[tuple[str, str], Hold] = {}
        self._breaking: set[tuple[str, str]] = set()
        self.orders = DoneForYou()

    def provider(self) -> Provider:
        """The engine's Instantly provider, on this transport."""
        return Provider(instantly_app(), httpx.AsyncClient(transport=self))

    def add_workspace(self, workspace_id: str, name: str, *, key: str) -> None:
        self._workspaces[workspace_id] = _Workspace(workspace_id, name)
        self.add_key(workspace_id, key)

    def add_key(self, workspace_id: str, key: str) -> None:
        """Another key for the workspace, as the rep makes one in Instantly's settings."""
        self._keys[key] = workspace_id

    def add_webhook(
        self, workspace_id: str, target: str, *, event_type: str = "all_events"
    ) -> None:
        hooks = self._workspaces[workspace_id].webhooks
        hooks.append(
            {
                "id": f"hook-{len(hooks) + 1}",
                "target_hook_url": target,
                "event_type": event_type,
                "campaign": None,
            }
        )

    def add_campaign(
        self,
        workspace_id: str,
        name: str,
        *,
        status: int = 0,
        steps: Sequence[Step] = (),
        accounts: Sequence[str] = (),
        stop_on_reply: bool = True,
        daily_limit: int | None = 50,
        days: Sequence[int] = (1, 2, 3, 4, 5),
        hours: tuple[str, str] = ("09:00", "17:00"),
        timezone: str = "Europe/Berlin",
        created: str = "2026-10-01T09:00:00.000Z",
        ai_sales_agent: bool = False,
    ) -> str:
        """A campaign in Instantly's shape, made by an AI Sales Agent when `ai_sales_agent`; its
        id (a UUID, as Instantly's are)."""
        self._made += 1
        campaign_id = str(uuid.UUID(int=self._made))
        self._workspaces[workspace_id].campaigns.append(
            {
                "id": campaign_id,
                "name": name,
                "status": status,
                "ai_sdr_id": str(uuid.uuid4()) if ai_sales_agent else None,
                "sequences": [
                    {
                        "steps": [
                            {
                                "type": "email",
                                "delay": step.delay,
                                "delay_unit": "days",
                                "variants": [{"subject": step.subject, "body": step.body}],
                            }
                            for step in steps
                        ]
                    }
                ],
                "email_list": list(accounts),
                "campaign_schedule": {
                    "start_date": None,
                    "end_date": None,
                    "schedules": [
                        {
                            "name": "Weekdays",
                            "timing": {"from": hours[0], "to": hours[1]},
                            "days": {str(day): True for day in days},
                            "timezone": timezone,
                        }
                    ],
                },
                "stop_on_reply": stop_on_reply,
                "daily_limit": daily_limit,
                "timestamp_created": created,
                "timestamp_updated": created,
            }
        )
        return campaign_id

    def add_account(self, workspace_id: str, email: str, *, status: int = 1) -> None:
        """A sending account in the workspace; `status` as Instantly's (1 active, 2 paused, -1
        a connection error)."""
        accounts = self._workspaces[workspace_id].accounts
        accounts.append({"email": email, "status": status, "warmup_status": 1})

    def add_lead(
        self, workspace_id: str, email: str, *, campaign_id: str | None = None, **fields: str
    ) -> None:
        """A lead already in the workspace, in `campaign_id` (a teammate's campaign) or none, with
        Instantly's other `fields` (`first_name`, `company_name`, ...)."""
        self._new_lead(self._workspaces[workspace_id], email, campaign_id, fields)

    def set_lead(self, campaign_id: str, email: str, **fields: Any) -> None:
        """The campaign's lead changed in Instantly: its `status` (-1 bounced, -2 unsubscribed),
        say, as Instantly marks a lead its email bounced for."""
        for workspace in self._workspaces.values():
            for lead in workspace.leads:
                if (lead["campaign"], lead["email"]) == (campaign_id, email.lower()):
                    lead.update(fields)

    def remove_lead(self, campaign_id: str, email: str) -> None:
        """The lead is taken out of the campaign in Instantly (by a teammate, say)."""
        for workspace in self._workspaces.values():
            workspace.leads = [
                lead
                for lead in workspace.leads
                if (lead["campaign"], lead["email"]) != (campaign_id, email.lower())
            ]

    def leads_in(self, campaign_id: str) -> list[str]:
        """The emails of the leads in the campaign, in the order they were added."""
        return [
            lead["email"]
            for workspace in self._workspaces.values()
            for lead in workspace.leads
            if lead["campaign"] == campaign_id
        ]

    def campaign(self, campaign_id: str) -> Json:
        """The campaign as Instantly holds it."""
        return next(
            c for w in self._workspaces.values() for c in w.campaigns if c["id"] == campaign_id
        )

    def set_status(self, campaign_id: str, status: int) -> None:
        """The campaign's status changed in Instantly (the rep launched it there: 1)."""
        self.campaign(campaign_id)["status"] = status

    def set_numbers(self, campaign_id: str, **numbers: int) -> None:
        """The campaign's analytics, by Instantly's names (`emails_sent_count`, `open_count`,
        `reply_count_unique`, `bounced_count`, ...)."""
        self._numbers.setdefault(campaign_id, {}).update(numbers)

    def add_reply(
        self,
        workspace_id: str,
        campaign_id: str | None,
        *,
        lead: str,
        frm: str | None = None,
        subject: str = "Re: a quick question",
        html: str | None = None,
        text: str | None = None,
        at: str = "2026-10-09T10:00:00.000Z",
        unread: bool = True,
        auto_reply: bool = False,
        to: str = "priya@acme-mail.com",
        focused: bool = True,
    ) -> str:
        """An email the lead sent back, as Instantly's unibox holds it, in its primary tab or,
        not `focused`, its Others tab; its id."""
        return self._add_email(
            workspace_id,
            {
                "campaign_id": campaign_id,
                "lead": lead,
                "subject": subject,
                "from_address_email": lead if frm is None else frm,
                "to_address_email_list": to,
                "eaccount": to,
                "body": {"text": text, "html": html},
                "timestamp_created": at,
                "timestamp_email": at,
                "ue_type": 2,
                "is_unread": 1 if unread else 0,
                "is_auto_reply": 1 if auto_reply else 0,
                "is_focused": 1 if focused else 0,
            },
        )

    def add_sent(
        self,
        workspace_id: str,
        campaign_id: str,
        *,
        lead: str,
        at: str,
        frm: str = "priya@acme-mail.com",
    ) -> str:
        """An email the campaign sent the lead; its id."""
        return self._add_email(
            workspace_id,
            {
                "campaign_id": campaign_id,
                "lead": lead,
                "subject": "A quick question",
                "from_address_email": frm,
                "to_address_email_list": lead,
                "eaccount": frm,
                "body": {"text": "Hello", "html": "<p>Hello</p>"},
                "timestamp_created": at,
                "timestamp_email": at,
                "ue_type": 1,
                "is_unread": 0,
                "is_auto_reply": 0,
                "is_focused": 1,
            },
        )

    def _add_email(self, workspace_id: str, email: Json) -> str:
        self._made += 1
        email_id = str(uuid.UUID(int=self._made))
        thread = email.get("thread_id") or f"thread-{email['lead']}"
        self._workspaces[workspace_id].emails.append({"id": email_id, "thread_id": thread, **email})
        return email_id

    def answer(self, method: str, path: str, body: Json | list[Json]) -> None:
        """Answer `method` `path` (such as "/api/v2/accounts") with `body`."""
        self._answers[(method, path)] = body

    def fail(self, method: str, path: str, status: int, message: str) -> None:
        """Refuse `method` `path` with `status` and Instantly's `message`, every time."""
        self._failing[(method, path)] = (status, message)

    def recover(self, method: str, path: str) -> None:
        """Restore a previously refused, cut off or broken route to normal provider behavior."""
        self._failing.pop((method, path), None)
        self._cut_off.discard((method, path))
        self._breaking.discard((method, path))

    def cut_off(self, method: str, path: str) -> None:
        """Do `method` `path`, then drop the connection before answering, every time."""
        self._cut_off.add((method, path))

    def hold(self, method: str, path: str, hold: Hold) -> None:
        """Wait at `hold` before doing `method` `path`."""
        self._holds[(method, path)] = hold

    def breaks(self, method: str, path: str) -> None:
        """Raise `Broken` instead of doing `method` `path`, every time."""
        self._breaking.add((method, path))

    def revoke(self, key: str) -> None:
        self._revoked.add(key)

    def without_api(self, workspace_id: str) -> None:
        self._workspaces[workspace_id].api = False

    def without_webhooks(self, workspace_id: str) -> None:
        self._workspaces[workspace_id].hypergrowth = False

    def scoped(self, key: str, *paths: str) -> None:
        """The key's scopes don't reach these paths."""
        self._out_of_scope.setdefault(key, set()).update(paths)

    def busy(self, times: int = 1, *, retry_after: float | None = None) -> None:
        self._busy.extend([retry_after] * times)

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        authorization = request.headers.get("authorization", "")
        key = authorization.removeprefix("Bearer ") if authorization.startswith("Bearer ") else ""
        path = request.url.path
        sent = json.loads(request.content) if request.content else None
        self.requests.append(Recorded(request.method, path, dict(request.url.params), key, sent))
        if self._busy:
            wait = self._busy.pop(0)
            headers = {"retry-after": str(int(wait))} if wait is not None else {}
            return _error(429, "Too Many Requests", "Rate limit exceeded", headers)
        workspace = self._workspaces.get(self._keys.get(key, ""))
        if workspace is None or key in self._revoked:
            return _error(401, "Unauthorized", "Invalid API key")
        if not workspace.api:
            return _error(402, "Payment Required", "Your current plan does not include API access.")
        if path in self._out_of_scope.get(key, set()):
            return _error(403, "Forbidden", "API key does not have the required scope")
        if request.method == "GET" and path == "/api/v2/workspaces/current":
            return _answer(
                {"id": workspace.id, "name": workspace.name, "owner": f"user-{workspace.id}"}
            )
        params = request.url.params
        if (request.method, path) in self._failing:
            status, message = self._failing[(request.method, path)]
            return _error(status, "Refused", message)
        if (request.method, path) in self._answers:
            return httpx.Response(200, json=self._answers[(request.method, path)])
        if request.method == "GET" and path == "/api/v2/campaigns":
            return _answer(_page(_campaigns(workspace.campaigns, params), params))
        if (request.method, path) in self._holds:
            await self._holds[(request.method, path)].reach()
        if (request.method, path) in self._breaking:
            raise Broken(f"The pretend Instantly broke on {request.method} {path}.")
        changed = self.orders.answer(workspace, request.method, path, sent, params)
        if changed is None:
            changed = self._change(workspace, request.method, path, sent)
        if (request.method, path) in self._cut_off:
            raise httpx.ReadError("The pretend Instantly dropped the connection.")
        if changed is not None:
            return changed
        if request.method == "POST" and path == "/api/v2/leads/list":
            return _answer(_leads_page(workspace.leads, body=sent or {}))
        if request.method == "GET" and path == "/api/v2/accounts":
            return _answer(_page(workspace.accounts, params, key="email"))
        if request.method == "GET" and path == "/api/v2/campaigns/analytics":
            return httpx.Response(200, json=self._analytics(workspace, params.get("id")))
        if request.method == "GET" and path.startswith("/api/v2/campaigns/"):
            campaign_id = path.removeprefix("/api/v2/campaigns/")
            found = next((c for c in workspace.campaigns if c["id"] == campaign_id), None)
            if found is None:
                return _error(404, "Not Found", "Campaign not found")
            return _answer(found)
        if request.method == "GET" and path == "/api/v2/emails":
            return _answer(_page(_emails(workspace.emails, params), params))
        if request.method == "GET" and path == "/api/v2/webhooks":
            if not workspace.hypergrowth:
                return _error(402, "Payment Required", "Webhooks need the Hypergrowth plan.")
            return _answer(_page(workspace.webhooks, request.url.params))
        return _error(404, "Not Found", f"Route {request.method}:{path} not found")

    def _change(
        self, workspace: _Workspace, method: str, path: str, sent: Any
    ) -> httpx.Response | None:
        """Instantly's answer to a change it offers; None for any other request."""
        body = cast(Json, sent) if isinstance(sent, dict) else {}
        if method == "POST" and path == "/api/v2/campaigns":
            self._made += 1
            made = {
                **body,
                "id": str(uuid.UUID(int=self._made)),
                "status": 0,
                "timestamp_created": "2026-10-09T15:00:00.000Z",
                "timestamp_updated": "2026-10-09T15:00:00.000Z",
            }
            workspace.campaigns.append(made)
            return _answer(made)
        if method == "POST" and path == "/api/v2/leads/add":
            return self._add_leads(workspace, body)
        lead_match = re.fullmatch(r"/api/v2/leads/([^/]+)", path)
        if lead_match and method in {"PATCH", "DELETE"}:
            lead = next((lead for lead in workspace.leads if lead["id"] == lead_match[1]), None)
            if lead is None:
                return _error(404, "Not Found", "Lead not found")
            if method == "DELETE":
                workspace.leads.remove(lead)
                return _answer({"deleted": True})
            lead.update({key: value for key, value in body.items() if key != "custom_variables"})
            if "custom_variables" in body:
                lead["payload"] = body["custom_variables"]
            return _answer(lead)
        match = re.fullmatch(r"/api/v2/campaigns/([^/]+)(/pause|/activate)?", path)
        if match is None or (method, match[2]) not in _CAMPAIGN_CHANGES:
            return None
        found = next((c for c in workspace.campaigns if c["id"] == match[1]), None)
        if found is None:
            return _error(404, "Not Found", "Campaign not found")
        if method == "PATCH":
            found.update(body)
        else:
            found["status"] = 2 if match[2] == "/pause" else 1
        return _answer(found)

    def _add_leads(self, workspace: _Workspace, body: Json) -> httpx.Response:
        campaign_id = body.get("campaign_id")
        if not any(c["id"] == campaign_id for c in workspace.campaigns):
            return _error(404, "Not Found", "Campaign not found")
        leads = cast(list[Json], body.get("leads") or [])
        if not 1 <= len(leads) <= 1000:
            return _error(400, "Bad Request", "body/leads must NOT have more than 1000 items")
        counts = dict.fromkeys(
            ("skipped_count", "invalid_email_count", "duplicate_email_count", "duplicated_leads"),
            0,
        )
        created: list[Json] = []
        seen: set[str] = set()
        for index, lead in enumerate(leads):
            email = str(lead.get("email") or "").strip().lower()
            in_workspace = {known["email"] for known in workspace.leads}
            here = {known["email"] for known in workspace.leads if known["campaign"] == campaign_id}
            if "@" not in email:
                counts["invalid_email_count"] += 1
            elif email in seen:
                counts["duplicate_email_count"] += 1
            elif body.get("skip_if_in_workspace") and email in in_workspace:
                counts["skipped_count"] += 1
            elif email in here:
                counts["duplicated_leads"] += 1
            else:
                fields = {
                    k: v
                    for k, v in lead.items()
                    if k != "email" and (isinstance(v, str) or k == "custom_variables")
                }
                lead_id = self._new_lead(workspace, email, str(campaign_id), fields)
                created.append({"index": index, "id": lead_id, "email": email})
            seen.add(email)
        return _answer(
            {
                "status": "success",
                "total_sent": len(leads),
                "leads_uploaded": len(created),
                "in_blocklist": 0,
                "blocklist_used": None,
                "incomplete_count": 0,
                "remaining_in_plan": 9_000,
                **counts,
                "created_leads": created,
            }
        )

    def _new_lead(
        self,
        workspace: _Workspace,
        email: str,
        campaign_id: str | None,
        fields: Json | None = None,
    ) -> str:
        self._made += 1
        lead_id = str(uuid.UUID(int=self._made))
        workspace.leads.append(
            {
                **{
                    key: value for key, value in (fields or {}).items() if key != "custom_variables"
                },
                "payload": (fields or {}).get("custom_variables", {}),
                "id": lead_id,
                "email": email.lower(),
                "campaign": campaign_id,
            }
        )
        return lead_id

    def _analytics(self, workspace: _Workspace, campaign_id: str | None) -> list[Json]:
        return [
            {
                "campaign_name": campaign["name"],
                "campaign_id": campaign["id"],
                "campaign_status": campaign["status"],
                **dict.fromkeys(_COUNTS, 0),
                "leads_count": sum(
                    1 for lead in workspace.leads if lead["campaign"] == campaign["id"]
                ),
                **self._numbers.get(campaign["id"], {}),
            }
            for campaign in workspace.campaigns
            if campaign_id is None or campaign["id"] == campaign_id
        ]


# The changes to one campaign the fake answers: (method, what follows its id).
_CAMPAIGN_CHANGES = {("PATCH", None), ("POST", "/pause"), ("POST", "/activate")}

# The numbers Instantly's campaign analytics give.
_COUNTS = (
    "leads_count",
    "contacted_count",
    "emails_sent_count",
    "open_count",
    "reply_count",
    "reply_count_unique",
    "link_click_count",
    "bounced_count",
    "unsubscribed_count",
    "completed_count",
)


def _campaigns(campaigns: list[Json], params: httpx.QueryParams) -> list[Json]:
    words, status = params.get("search", "").lower(), params.get("status")
    agents = params.get("include_ai_sales_agent_campaigns") == "true"
    return [
        c
        for c in campaigns
        if words in c["name"].lower()
        and (status is None or c["status"] == int(status))
        and (agents or c["ai_sdr_id"] is None)
    ]


def _emails(emails: list[Json], params: httpx.QueryParams) -> list[Json]:
    kinds = {"received": 2, "sent": 1}
    tabs = {"emode_all": (0, 1), "emode_others": (0,)}.get(params.get("mode", ""), (1,))
    after, before = params.get("min_timestamp_created"), params.get("max_timestamp_created")
    found = [
        e
        for e in emails
        if params.get("campaign_id") in (None, e["campaign_id"])
        and e["is_focused"] in tabs
        and kinds.get(params.get("email_type", ""), e["ue_type"]) == e["ue_type"]
        and (params.get("is_unread") != "true" or e["is_unread"])
        and params.get("lead") in (None, e["lead"])
        and (after is None or e["timestamp_created"] > after)
        and (before is None or e["timestamp_created"] < before)
    ]
    return sorted(found, key=lambda e: e["timestamp_created"], reverse=True)


def _leads_page(leads: list[Json], *, body: Json) -> Json:
    """A page of `/leads/list`: the leads of the campaign `body` names (every lead without one)."""
    campaign = body.get("campaign")
    found = [lead for lead in leads if campaign is None or lead["campaign"] == campaign]
    given = {"limit": str(body.get("limit", 100))}
    if body.get("starting_after"):
        given["starting_after"] = str(body["starting_after"])
    return _page(found, httpx.QueryParams(given))


def _page(items: list[Json], params: httpx.QueryParams, *, key: str = "id") -> Json:
    """One page of `items` after the one `starting_after` names (by `key`), and the last one's
    `key` on it while more follow."""
    limit = int(params.get("limit", "10"))
    after = params.get("starting_after")
    start = next((n + 1 for n, item in enumerate(items) if item[key] == after), 0)
    page = items[start : start + limit]
    more = start + limit < len(items)
    return {"items": page, "next_starting_after": page[-1][key] if more and page else None}


def _answer(body: Json) -> httpx.Response:
    return httpx.Response(200, json=body)


def _error(
    status: int, error: str, message: str, headers: dict[str, str] | None = None
) -> httpx.Response:
    return httpx.Response(
        status,
        content=json.dumps({"statusCode": status, "error": error, "message": message}),
        headers={"content-type": "application/json", **(headers or {})},
    )
