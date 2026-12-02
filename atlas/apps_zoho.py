"""Zoho sales and support APIs, their regional authorities and least-privilege product scopes."""

from atlas.apps_entry import ApiRoute, App, AppSetting, EsoteriasApp, WhoSignedIn

_REGIONS = (
    ("us", "United States", "zoho.com", "zohoapis.com"),
    ("eu", "Europe", "zoho.eu", "zohoapis.eu"),
    ("in", "India", "zoho.in", "zohoapis.in"),
    ("au", "Australia", "zoho.com.au", "zohoapis.com.au"),
    ("jp", "Japan", "zoho.jp", "zohoapis.jp"),
    ("ca", "Canada", "zohocloud.ca", "zohoapis.ca"),
    ("cn", "China", "zoho.com.cn", "zohoapis.com.cn"),
)
_DESK_REGIONS = (
    *_REGIONS,
    ("sa", "Saudi Arabia", "zoho.sa", "zohoapis.sa"),
    ("sg", "Singapore", "zoho.sg", "zohoapis.sg"),
    ("ae", "United Arab Emirates", "zoho.ae", "zohoapis.ae"),
)
CRM_MODULES = ("Leads", "Contacts", "Accounts", "Deals", "Tasks", "Notes")


def _region_setting(*, desk: bool) -> AppSetting:
    return AppSetting(
        "region",
        "Zoho data center",
        "Choose the region where your Zoho account is hosted.",
        "choice",
        "before_sign_in",
        "us",
        tuple((key, label) for key, label, _, _ in (_DESK_REGIONS if desk else _REGIONS)),
        identity=True,
    )


def _route(*, desk: bool) -> ApiRoute:
    rows = _DESK_REGIONS if desk else _REGIONS
    bases = {
        key: f"https://desk.{domain}/api/v1" if desk else f"https://www.{api}/crm/v8"
        for key, _, domain, api in rows
    }
    scopes = (
        (
            "Desk.basic.READ",
            "Desk.organization.READ",
            "Desk.tickets.READ",
            "Desk.tickets.CREATE",
            "Desk.tickets.UPDATE",
            "Desk.contacts.READ",
            "Desk.contacts.CREATE",
            "Desk.contacts.UPDATE",
            "Desk.agents.READ",
            "Desk.departments.READ",
            "Desk.search.READ",
        )
        if desk
        else (
            "ZohoCRM.users.READ",
            "ZohoCRM.org.READ",
            "ZohoCRM.settings.modules.READ",
            "ZohoCRM.settings.fields.READ",
            *(
                f"ZohoCRM.modules.{module.lower()}.{operation}"
                for module in CRM_MODULES
                for operation in ("READ", "CREATE", "UPDATE")
            ),
        )
    )
    product = "DESK" if desk else "CRM"
    return ApiRoute(
        base=bases["us"],
        hosts=tuple(base.split("/")[2] for base in bases.values()),
        auth="zoho",
        region_bases=bases,
        bound_parameters={"organizationId": "organization"} if desk else {},
        bound_headers={"orgId": "organization"} if desk else {},
        sign_in=EsoteriasApp(
            "https://accounts.zoho.com/oauth/v2/auth",
            "https://accounts.zoho.com/oauth/v2/token",
            scopes,
            (f"ATLAS_ZOHO_{product}_CLIENT_ID", f"ATLAS_ZOHO_{product}_CLIENT_SECRET"),
            authorities={key: f"https://accounts.{domain}" for key, _, domain, _ in rows},
            scope_separator=",",
            consent_asks=(("access_type", "offline"), ("prompt", "consent")),
            revocation_path="/oauth/v2/token/revoke",
        ),
    )


ZOHO_APPS: tuple[App, ...] = (
    App(
        id="zoho_crm",
        name="Zoho CRM",
        what="Sales records in your Zoho organization",
        shelf="crm",
        route=_route(desk=False),
        connects_by="sign_in",
        settings=(_region_setting(desk=False),),
        reads="your organization, current user, module/field metadata and sales records",
        may_change="Leads, contacts, accounts, deals, tasks and notes you ask to create or update",
        who_signed_in=WhoSignedIn(
            "get_current_user",
            account=("users.0.id",),
            address="users.0.email",
            name=("users.0.full_name",),
            arguments={"type": "CurrentUser"},
        ),
        free=(
            "get_current_user",
            "get_organization",
            "list_modules",
            "list_fields",
            *(
                f"{verb}_{module.lower()}"
                for module in CRM_MODULES
                for verb in ("list", "get", "search")
                if (verb, module) != ("search", "Notes")
            ),
        ),
        changes=tuple(
            f"{verb}_{module.lower()}" for module in CRM_MODULES for verb in ("create", "update")
        ),
        only_listed=True,
    ),
    App(
        id="zoho_desk",
        name="Zoho Desk",
        what="Tickets and customers in your help desk",
        shelf="projects",
        route=_route(desk=True),
        connects_by="sign_in",
        settings=(
            _region_setting(desk=True),
            AppSetting(
                "organization",
                "Organization ID",
                "From Zoho Desk Setup → Developer Space → API. Select this same portal on"
                " Zoho's consent page.",
                "text",
                "before_sign_in",
                identity=True,
            ),
        ),
        reads="tickets, threads, comments, contacts, accounts, departments and the current agent",
        may_change="Tickets, customers, notes and replies you request",
        who_signed_in=WhoSignedIn(
            "get_current_agent", account=("id",), address="emailId", name=("firstName", "lastName")
        ),
        free=(
            "get_current_agent",
            "get_organization",
            "list_departments",
            "list_agents",
            "list_tickets",
            "get_ticket",
            "search_tickets",
            "list_threads",
            "get_thread",
            "list_comments",
            "get_comment",
            "list_contacts",
            "get_contact",
            "search_contacts",
            "list_accounts",
            "get_account",
            "search_accounts",
        ),
        changes=(
            "create_ticket",
            "update_ticket",
            "create_contact",
            "update_contact",
            "create_account",
            "update_account",
            "add_comment",
            "send_reply",
        ),
        seen_by_others=("send_reply", "add_comment"),
        only_listed=True,
    ),
)
