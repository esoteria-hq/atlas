"""Zoho Books setup metadata; execution belongs to the guarded Finance client."""

from atlas.apps_entry import ApiRoute, App, AppSetting, EsoteriasApp

BOOKS_REGIONS = (
    ("us", "United States", "zoho.com", "zohoapis.com"),
    ("eu", "Europe", "zoho.eu", "zohoapis.eu"),
    ("in", "India", "zoho.in", "zohoapis.in"),
    ("au", "Australia", "zoho.com.au", "zohoapis.com.au"),
    ("jp", "Japan", "zoho.jp", "zohoapis.jp"),
    ("ca", "Canada", "zohocloud.ca", "zohoapis.ca"),
    ("cn", "China", "zoho.com.cn", "zohoapis.com.cn"),
    ("sa", "Saudi Arabia", "zoho.sa", "zohoapis.sa"),
    ("ae", "United Arab Emirates", "zoho.ae", "zohoapis.ae"),
)
SCOPES = (
    "ZohoBooks.settings.READ",
    *(
        f"ZohoBooks.{family}.{operation}"
        for family in ("contacts", "invoices", "estimates")
        for operation in ("READ", "CREATE", "UPDATE")
    ),
)
BOOKS_BASES = {key: f"https://www.{api}/books/v3" for key, _, _, api in BOOKS_REGIONS}
BOOKS_AUTHORITIES = {key: f"https://accounts.{domain}" for key, _, domain, _ in BOOKS_REGIONS}
BOOKS_APPS = (
    App(
        id="zoho_books",
        name="Zoho Books",
        finance_switch=True,
        what="Customers, invoices and estimate drafts",
        shelf="finance",
        connects_by="sign_in",
        route=ApiRoute(
            base=BOOKS_BASES["us"],
            hosts=tuple(f"www.{api}" for _, _, _, api in BOOKS_REGIONS),
            auth="zoho",
            region_bases=BOOKS_BASES,
            sign_in=EsoteriasApp(
                BOOKS_AUTHORITIES["us"] + "/oauth/v2/auth",
                BOOKS_AUTHORITIES["us"] + "/oauth/v2/token",
                SCOPES,
                ("ATLAS_ZOHO_BOOKS_CLIENT_ID", "ATLAS_ZOHO_BOOKS_CLIENT_SECRET"),
                authorities=BOOKS_AUTHORITIES,
                scope_separator=",",
                consent_asks=(("access_type", "offline"), ("prompt", "consent")),
                revocation_path="/oauth/v2/token/revoke",
            ),
        ),
        settings=(
            AppSetting(
                "region",
                "Zoho data center",
                "Where your Zoho Books account is hosted.",
                "choice",
                "before_sign_in",
                "us",
                tuple((key, label) for key, label, _, _ in BOOKS_REGIONS),
                identity=True,
            ),
            AppSetting(
                "organization",
                "Organization ID",
                "From Zoho Books Manage Organizations. Choose this same organization.",
                "text",
                "before_sign_in",
                identity=True,
            ),
        ),
        reads="your organization's customers, invoices, estimates, items, currencies and taxes",
        may_change=(
            "Customers and invoice/estimate drafts; every change waits for your Finance card"
        ),
        only_listed=True,
        who_signed_in=None,
    ),
)
