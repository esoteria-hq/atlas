"""Each app of the apps table reached through its own API, as `FakeRestVendor` serves it: Copper,
signing in through the app Esoteria registers with it, and Tomba, signing in by registering
itself at its own authorization server; and Nutshell, Icypeas, FullEnrich, ZeroBounce, Coresignal
and Smartlead, connected with a key the user pastes, each testing it with its own free read; as
their docs lay them out."""

from datetime import timedelta
from typing import Any

from tests.fakes.fake_mcp_vendor import VendorUser
from tests.fakes.fake_rest_vendor import RestVendor

type Json = dict[str, Any]

# Tomba's allowances in its account read, as a Growth plan has them.
TOMBA_SEARCHES = 5000.0
TOMBA_VERIFICATIONS = 5000.0


def _copper_user(user: VendorUser, _used: float) -> Json:
    """Copper's `GET /users/me`: the user's id, name and email."""
    return {
        "id": int(user.team) if user.team.isdigit() else 159258,
        "name": user.name,
        "email": user.email,
    }


def _tomba_account(user: VendorUser, used: float) -> Json:
    """Tomba's `GET /me` for `user`, with `used` search credits used: its allowances, its use,
    and its API secret, which Atlas never passes on."""
    first, _, last = user.name.partition(" ")
    return {
        "data": {
            "user_id": int(user.team) if user.team.isdigit() else 4242,
            "email": user.email,
            "first_name": first,
            "last_name": last,
            "secret_token": "ts_secret-of-the-account",
            "intercom_user_jwt": "a-support-chat-token",
            "requests": {
                "domains": {"available": TOMBA_SEARCHES, "used": used},
                "verifications": {"available": TOMBA_VERIFICATIONS, "used": 12},
                "count": {"available": 100, "used": 0},
            },
        }
    }


COPPER = RestVendor(
    app="copper",
    signs_in="esoterias_app",
    authorize_url="https://app.copper.com/oauth/authorize",
    token_url="https://app.copper.com/oauth/token",
    scopes=("developer/v1/all",),
    account_method="getUser",
    account=_copper_user,
    client_id="esoterias-copper-client",
    client_secret="esoterias-copper-secret",
    required_headers={"X-PW-Application": "developer_api"},
)

TOMBA = RestVendor(
    app="tomba",
    signs_in="registers_itself",
    authorize_url="https://app.tomba.io/oauth/authorize",
    token_url="https://api.tomba.io/v1/oauth/token",
    scopes=("read", "search", "verify", "enrich", "leads"),
    account_method="Account",
    account=_tomba_account,
    issuer="https://api.tomba.io",
    register_url="https://api.tomba.io/v1/oauth/register",
    revoke_url="https://api.tomba.io/v1/oauth/revoke",
    token_life=timedelta(minutes=15),
)


def _nutshell_pipelines(user: VendorUser, _used: float) -> Json:
    """Nutshell's `GET /stagesets` for `user`, in the instance their team names: its pipelines,
    and the instance making the request."""
    return {
        "meta": {"instanceId": user.team},
        "links": {},
        "stagesets": [{"id": "1-stagesets", "type": "stagesets", "name": "Sales", "default": True}],
    }


def _icypeas_searches(_user: VendorUser, _used: float) -> Json:
    """Icypeas's `POST /bulk-single-searchs/read`: the user's latest search, read without cost."""
    return {"success": True, "items": [], "total": 0, "sorts": [[], []]}


BLITZ_RECORDS = 1000.0


def _blitz_key_info(user: VendorUser, used: float) -> Json:
    """Blitz's `GET /v2/account/key-info`: validity, account id and records remaining, free."""
    return {
        "valid": True,
        "id": user.team or "blitz-acct-1",
        "records_remaining": max(0.0, BLITZ_RECORDS - used),
        "next_reset_at": "2026-11-01T00:00:00Z",
        "max_requests_per_seconds": 10,
        "limits": [],
        "active_plans": ["start"],
    }


def _coresignal_jobs(_user: VendorUser, _used: float) -> list[int]:
    """Coresignal's job search by a query: the ids of the jobs it matches."""
    return [413077211]


NUTSHELL = RestVendor(
    app="nutshell",
    signs_in="key",
    account_method="getListOfPipelines",
    account=_nutshell_pipelines,
    key_refused={"message": "Invalid username or API key"},
)

ICYPEAS = RestVendor(
    app="icypeas",
    signs_in="key",
    account_method="readSearches",
    account=_icypeas_searches,
    key_refused={
        "message": "Unauthorized access",
        "error": "UnauthorizedAccessError",
        "status": 401,
    },
)

BLITZ = RestVendor(
    app="blitz",
    signs_in="key",
    account_method="get_key_info",
    account=_blitz_key_info,
    key_refused={"error": "Invalid API key"},
)

# Coresignal's monthly credits on a Starter plan.
CORESIGNAL_CREDITS = 12000.0

CORESIGNAL = RestVendor(
    app="coresignal",
    signs_in="key",
    account_method="search_base_job_query",
    account=_coresignal_jobs,
    key_refused={"detail": "Invalid API key"},
    credits_header="x-credits-remaining",
    allowance=CORESIGNAL_CREDITS,
)


def _smartlead_campaigns(_user: VendorUser, _used: float) -> list[Json]:
    """Smartlead's `GET /campaigns/`: the user's campaigns, listed without cost."""
    return [{"id": 3021, "name": "Q4 founders", "status": "DRAFTED"}]


SMARTLEAD = RestVendor(
    app="smartlead",
    signs_in="key",
    account_method="getCampaigns",
    account=_smartlead_campaigns,
    key_refused={"message": "Invalid API Key"},
)

# The credits on a FullEnrich and a ZeroBounce account.
FULLENRICH_CREDITS = 5000.0
ZEROBOUNCE_CREDITS = 2000.0


def _fullenrich_credits(_user: VendorUser, used: float) -> Json:
    """FullEnrich's `GET /account/credits`: the credits the key can spend, read without cost."""
    return {"balance": FULLENRICH_CREDITS - used}


def _zerobounce_credits(_user: VendorUser, used: float) -> Json:
    """ZeroBounce's `GET /getcredits`: the credits left, read without cost."""
    return {"Credits": ZEROBOUNCE_CREDITS - used}


FULLENRICH = RestVendor(
    app="fullenrich",
    signs_in="key",
    account_method="getAccountCredits",
    account=_fullenrich_credits,
    key_refused={"code": "error.api.key", "message": "Unknown api key"},
)

# ZeroBounce answers a key it doesn't know with HTTP 200 and -1 credits (its Credit Balance page).
ZEROBOUNCE = RestVendor(
    app="zerobounce",
    signs_in="key",
    account_method="getCredits",
    account=_zerobounce_credits,
    key_refused={"Credits": -1},
    key_refused_status=200,
)

API_VENDORS = (
    COPPER,
    TOMBA,
    NUTSHELL,
    ICYPEAS,
    BLITZ,
    FULLENRICH,
    ZEROBOUNCE,
    CORESIGNAL,
    SMARTLEAD,
)
