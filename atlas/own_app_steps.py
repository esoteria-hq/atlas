"""How the user registers their own app with each vendor whose sign-in takes one, by native
connector id, for an Atlas with no client of Esoteria's there (a Self-hosted Atlas): the vendor's
page, the steps in plain words, and where the user pastes a token instead of a client. Each
connector entry names its own (`atlas.native_connectors`). Data only, a leaf like the entries
(docs/adr/2026-11-30-a-self-hosted-atlas-connects-apps-through-the-users-own-app.md)."""

from dataclasses import dataclass


@dataclass(frozen=True, kw_only=True)
class PastedToken:
    """The token the user's own app shows once installed, pasted in place of a sign-in where the
    vendor returns a sign-in only to an https address, which a Self-hosted Atlas doesn't have
    (Slack). The app is made from the manifest its sign-in gives (`integrations.providers`)."""

    # As the vendor's page names it.
    name: str
    # What it starts with, which tells it from the vendor's other tokens.
    prefix: str


@dataclass(frozen=True, kw_only=True)
class OwnAppSteps:
    """How the user registers their own app with the vendor, for an Atlas with no client of
    Esoteria's (a Self-hosted Atlas): the vendor's page where the app is made, then the steps in
    plain words. The page the steps sit on gives the return address to register beside them and,
    where `lists_scopes`, the scopes Atlas asks for, which the vendor wants added by name; where
    the user pastes the app's `token` instead, it gives the app's manifest and takes the token."""

    console: str
    steps: tuple[str, ...]
    lists_scopes: bool = False
    # None where the user pastes the app's client ID and secret and Atlas signs in through it.
    token: PastedToken | None = None


OWN_APPS: dict[str, OwnAppSteps] = {
    # HubSpot takes http only for localhost (developers.hubspot.com, app configuration).
    "hubspot": OwnAppSteps(
        console="https://developers.hubspot.com/",
        steps=(
            "Sign in to a HubSpot developer account, which is free, and create an app.",
            "On its Auth page, add the return address below as a redirect URL.",
            "Add the scopes listed below as required, and the optional ones as optional.",
            "Copy the client ID and client secret from the Auth page into the fields below.",
            "When Atlas opens HubSpot, install the app as a Super Admin of your account.",
        ),
        lists_scopes=True,
    ),
    "salesforce": OwnAppSteps(
        console="https://login.salesforce.com/",
        steps=(
            "In Salesforce Setup, open External Client App Manager and press New External"
            " Client App.",
            "Turn on OAuth, paste the return address below as the callback URL, and add the"
            " scopes listed below.",
            "Copy the consumer key and consumer secret into the fields below.",
            "A new app can take a few minutes before Salesforce lets it sign in.",
        ),
        lists_scopes=True,
    ),
    "xero": OwnAppSteps(
        console="https://developer.xero.com/app/manage",
        steps=(
            "In Xero's developer portal, under My Apps, press New app and choose Web app.",
            "Paste the return address below as the redirect URI and create the app.",
            "Under Configuration, press Generate a secret, then copy the client ID and the"
            " secret into the fields below.",
        ),
    ),
    # A Web application client takes a localhost return address with its path
    # (developers.google.com/identity/protocols/oauth2/web-server); an External app left in
    # Testing ends each sign-in after 7 days (developers.google.com/identity/protocols/oauth2).
    "google": OwnAppSteps(
        console="https://console.cloud.google.com/auth/clients",
        steps=(
            "In Google Cloud, create a project for Atlas, or pick one of yours.",
            "Under APIs and services, Library, enable the Gmail, Google Calendar, Google"
            " Drive, Google Docs, Google Sheets, Google Slides, People, Tasks, Google Meet"
            " REST and Google Forms APIs.",
            "Under Google Auth Platform, Branding, give the app a name. Choose Internal if"
            " yours is a Google Workspace account; otherwise choose External, add yourself"
            " as a test user, then under Audience press Publish app, or Google ends your"
            " sign-in after 7 days.",
            "Under Data Access, add the scopes listed below.",
            "Under Clients, press Create client, choose Web application, and add the return"
            " address below under Authorized redirect URIs.",
            "Copy the client ID and secret Google shows into the fields below. Google shows"
            " the secret only once.",
        ),
        lists_scopes=True,
    ),
    # Microsoft takes http only for localhost (learn.microsoft.com, Redirect URI restrictions).
    "microsoft": OwnAppSteps(
        console="https://entra.microsoft.com/",
        steps=(
            "Sign in to Microsoft Entra with your work account or a free Azure account, open"
            " App registrations and press New registration.",
            "Name it Atlas and, under Supported account types, choose accounts in any"
            " organizational directory and personal Microsoft accounts.",
            "Under Redirect URI, choose Web, paste the return address below, then press Register.",
            "Copy the Application (client) ID from Overview into the field below.",
            "Under Certificates and secrets, press New client secret and copy its Value into"
            " the field below.",
        ),
    ),
    # Slack's sign-in returns only to https (docs.slack.dev, Installing with OAuth), so the
    # user installs their own app and pastes its user token; with token rotation off, as its
    # manifest has it, the token never expires.
    "slack": OwnAppSteps(
        console="https://api.slack.com/apps",
        steps=(
            "On Slack's apps page, press Create New App, choose From a manifest, and pick your"
            " workspace.",
            "Choose JSON, replace Slack's example with the manifest below, then press Next and"
            " Create.",
            "Press Install to Workspace and allow what it asks.",
            "Under OAuth & Permissions, copy the User OAuth Token into the field below.",
        ),
        token=PastedToken(name="User OAuth Token", prefix="xoxp-"),
    ),
    # A private Figma app needs no review (developers.figma.com, OAuth apps).
    "figma": OwnAppSteps(
        console="https://www.figma.com/developers/apps",
        steps=(
            "In Figma's developer apps, create a new app in your team.",
            "Under OAuth credentials, add the return address below as a redirect URL.",
            "Under OAuth scopes, tick the scopes listed below.",
            "Copy the client ID and client secret into the fields below. Figma shows the"
            " secret only once.",
            "Publish the app as private to your team, which Figma doesn't review.",
        ),
        lists_scopes=True,
    ),
    # A public connection works unlisted, with no review (developers.notion.com,
    # Authorization); Notion takes http for localhost alone, never 127.0.0.1.
    "notion": OwnAppSteps(
        console="https://app.notion.com/developers/connections",
        steps=(
            "In Notion's developer page, press New connection and choose OAuth.",
            "Add the return address below as a redirect URI, and under Installable in choose"
            " Any workspace.",
            "Copy the client ID and client secret from its Configuration tab into the fields"
            " below.",
        ),
    ),
    "linear": OwnAppSteps(
        console="https://linear.app/settings/api/applications/new",
        steps=(
            "In Linear's settings, under API, create a new OAuth application named Atlas.",
            "Add the return address below as a callback URL and save it.",
            "Copy the client ID and client secret Linear shows into the fields below.",
        ),
    ),
    "quickbooks": OwnAppSteps(
        console="https://developer.intuit.com/app/developer/myapps",
        steps=(
            "In the Intuit Developer Portal, create a QuickBooks Online app.",
            "Under Keys & credentials, add the return address below as a Redirect URI.",
            "Copy the Client ID and Client Secret into the fields below.",
        ),
    ),
    "dropbox": OwnAppSteps(
        console="https://www.dropbox.com/developers/apps/create",
        steps=(
            "In Dropbox App Console, choose Scoped access and Full Dropbox, and create an app.",
            "Under Settings, add the return address below under OAuth 2 Redirect URIs.",
            "Under Permissions, tick the scopes listed below and press Submit.",
            "Copy the App key as Client ID and App secret as Client Secret into the fields below.",
        ),
        lists_scopes=True,
    ),
    "canva": OwnAppSteps(
        console="https://www.canva.com/developers/integrations/connect-api",
        steps=(
            "In the Canva Developer Portal, create a Connect API integration.",
            "Under Authentication, add the return address below as an Authorized redirect URL.",
            "Under Scopes, enable the scopes listed below.",
            "Copy the Client ID and generated Client Secret into the fields below.",
        ),
        lists_scopes=True,
    ),
    "asana": OwnAppSteps(
        console="https://app.asana.com/0/my-apps",
        steps=(
            "In Asana's developer console, press Create new app.",
            "Under OAuth, add the return address below as a Redirect URL.",
            "Copy the Client ID and Client Secret into the fields below.",
        ),
    ),
    "copper": OwnAppSteps(
        console="https://developer.copper.com/",
        steps=(
            "In Copper's developer portal, create an OAuth application for Atlas.",
            "Add the return address below as a Redirect URI and enable the scope listed below.",
            "Copy the Client ID and Client Secret into the fields below.",
        ),
        lists_scopes=True,
    ),
    "dataverse": OwnAppSteps(
        console="https://entra.microsoft.com/",
        steps=(
            "In Microsoft Entra, open App registrations and press New registration.",
            "Under Redirect URI, choose Web, paste the return address below, and press Register.",
            "Under API permissions, add Dynamics CRM (user_impersonation) delegated permission.",
            "Copy the Application (client) ID and create a new client secret under Certificates"
            " and secrets, then paste both into the fields below.",
        ),
    ),
    "zoho_books": OwnAppSteps(
        console="https://api-console.zoho.com/",
        steps=(
            "In the Zoho API Console, press Add Client and choose Server-based Applications.",
            "Paste the return address below as an Authorized Redirect URI and press Create.",
            "Copy the Client ID and Client Secret from the Client Secret tab into the fields"
            " below.",
        ),
    ),
    "zoho_crm": OwnAppSteps(
        console="https://api-console.zoho.com/",
        steps=(
            "In the Zoho API Console, press Add Client and choose Server-based Applications.",
            "Paste the return address below as an Authorized Redirect URI and press Create.",
            "Copy the Client ID and Client Secret from the Client Secret tab into the fields"
            " below.",
        ),
    ),
    "zoho_desk": OwnAppSteps(
        console="https://api-console.zoho.com/",
        steps=(
            "In the Zoho API Console, press Add Client and choose Server-based Applications.",
            "Paste the return address below as an Authorized Redirect URI and press Create.",
            "Copy the Client ID and Client Secret from the Client Secret tab into the fields"
            " below.",
        ),
    ),
}
