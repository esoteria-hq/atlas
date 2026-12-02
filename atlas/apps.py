"""The apps table (`.scratch/more-apps/spec.md`, `.scratch/vendor-mcp-apps/spec.md`): every CRM,
prospecting, scheduling, document and project app Atlas reaches beyond its own connectors, one entry
each and data only: its id (its provider's), name, shelf, route, how the rep connects it, what its
tile says, where its key is and the settings it asks, whether it is switched off and why, and its
sheet: the actions it never offers, its free reads and free changes, those that spend credits or
launch a campaign, and its free reads of the balance and of who is signed in. What an entry holds is
`atlas.apps_entry`; the entries live by shelf in its siblings (`apps_crm`, `apps_find_people` with
`apps_find_people_api`, `apps_research`, `apps_outreach`, `apps_automation`,
`apps_mail_and_calendar`, `apps_docs`, `apps_projects`), and this is the one table they make, with
its lookups.

Shared by the providers (`atlas.integrations`), the connectors (`atlas.api`), the tools and the
store's provider names, which the import rules keep apart, so it imports nothing of Atlas but its
own parts. An app that signs in, through its MCP server or its API, is its entry here and its id
in the wire's `Provider` (`atlas/api/contracts/connections.py`), one connected with a key its id
in the wire's `KeyProvider`; `tests/test_apps.py` checks that they agree and that the connections
table takes it.
"""

from atlas.apps_automation import AUTOMATION_APPS
from atlas.apps_books import BOOKS_APPS
from atlas.apps_crm import CRM_APPS
from atlas.apps_dataverse import DATAVERSE_APPS
from atlas.apps_docs import DOCS_APPS
from atlas.apps_entry import ApiAuth as ApiAuth
from atlas.apps_entry import ApiRoute as ApiRoute
from atlas.apps_entry import App as App
from atlas.apps_entry import AppSetting as AppSetting
from atlas.apps_entry import AppShelf as AppShelf
from atlas.apps_entry import AskedFor as AskedFor
from atlas.apps_entry import BalanceInAnswers as BalanceInAnswers
from atlas.apps_entry import BalanceRead as BalanceRead
from atlas.apps_entry import CampaignStatus as CampaignStatus
from atlas.apps_entry import Cap as Cap
from atlas.apps_entry import CreditAction as CreditAction
from atlas.apps_entry import EsoteriasApp as EsoteriasApp
from atlas.apps_entry import HowItConnects as HowItConnects
from atlas.apps_entry import KeyCheck as KeyCheck
from atlas.apps_entry import KeyHelp as KeyHelp
from atlas.apps_entry import LaunchAction as LaunchAction
from atlas.apps_entry import McpRoute as McpRoute
from atlas.apps_entry import RegistersItself as RegistersItself
from atlas.apps_entry import SettingAsked as SettingAsked
from atlas.apps_entry import SettingKind as SettingKind
from atlas.apps_entry import WhoSignedIn as WhoSignedIn
from atlas.apps_find_people import FIND_PEOPLE_APPS
from atlas.apps_mail_and_calendar import MAIL_AND_CALENDAR_APPS
from atlas.apps_mail_knowledge_apis import MAIL_KNOWLEDGE_API_APPS
from atlas.apps_outreach import OUTREACH_APPS
from atlas.apps_projects import PROJECT_APPS
from atlas.apps_research import RESEARCH_APPS
from atlas.apps_research_apis import RESEARCH_API_APPS
from atlas.apps_twilio import TWILIO_APPS
from atlas.apps_web_apis import WEB_API_APPS
from atlas.apps_whatsapp import WHATSAPP_APPS
from atlas.apps_zoho import ZOHO_APPS

# Every app, shelf by shelf, in the order the Connectors page lists them within a shelf.
APPS: tuple[App, ...] = (
    *CRM_APPS,
    *FIND_PEOPLE_APPS,
    *RESEARCH_APPS,
    *OUTREACH_APPS,
    *AUTOMATION_APPS,
    *MAIL_AND_CALENDAR_APPS,
    *DOCS_APPS,
    *PROJECT_APPS,
    *WEB_API_APPS,
    *RESEARCH_API_APPS,
    *DATAVERSE_APPS,
    *BOOKS_APPS,
    *MAIL_KNOWLEDGE_API_APPS,
    *TWILIO_APPS,
    *WHATSAPP_APPS,
    *ZOHO_APPS,
)


def app_named(app_id: str) -> App | None:
    """The app with this id, as the table has it now; None when it isn't one."""
    return next((app for app in APPS if app.id == app_id), None)


def switched_off(app_id: str) -> str | None:
    """While the app with this id is switched off, why the rep can't connect it, in their words;
    None for any other provider."""
    app = app_named(app_id)
    if app is None or app.switched_off is None:
        return None
    return f"Atlas can't connect {app.name} until {app.name} allows apps like Atlas to use it."


def signs_in_through_mcp(app: App) -> bool:
    """Whether the rep connects `app` by signing in on its MCP server's sign-in page, at an address
    of its own or at the rep's."""
    return app.connects_by in ("sign_in", "address_then_sign_in") and isinstance(
        app.route, McpRoute
    )


def signs_in_through_api(app: App) -> bool:
    """Whether the rep connects `app` by signing in to its API: through the app Esoteria
    registers with the vendor (Copper), or one the profile registers itself (Tomba)."""
    return (
        app.connects_by == "sign_in"
        and isinstance(app.route, ApiRoute)
        and app.route.sign_in is not None
    )


def connects_with_key(app: App) -> bool:
    """Whether the rep connects `app` with a key they paste, which every call carries: to its API
    (Nutshell, Icypeas, FullEnrich, ZeroBounce, Coresignal, Smartlead), or as the bearer on its MCP
    server (SignalHire)."""
    return app.connects_by == "key"


def signs_in(app: App) -> bool:
    """Whether the rep connects `app` by signing in, through its MCP server or its API."""
    return signs_in_through_mcp(app) or signs_in_through_api(app)


def address_asked(app: App) -> AppSetting | None:
    """The setting in which the rep gives `app` their own address, asked before its sign-in, for
    an app at the rep's own address (n8n); None for any other."""
    if app.connects_by != "address_then_sign_in":
        return None
    return next((setting for setting in app.settings if setting.asked == "before_sign_in"), None)
