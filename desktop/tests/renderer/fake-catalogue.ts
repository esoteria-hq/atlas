// The engine's connector catalogue as the fake engine (fake-engine.ts) lists it in connector.list:
// every connector, and Apollo, Hunter, Store Leads, Copper, n8n, Nutshell, Icypeas, Coresignal,
// Instantly and Clay, which a test adds when it wants them.
import type { ConnectorView } from "../../src/contract/generated";

/** A connector as the engine's catalogue has it, before whether it is offered and the rep's
 * connections under it; `admin_invite` when only an admin may connect it (none said: false). */
export type ConnectorEntry = EntryOf<ConnectorView>;
/** Each kind of connector's entry on its own, so an entry's id stays tied to how it connects. */
type EntryOf<C> = C extends unknown
  ? Omit<C, "offered" | "connections" | "admin_invite"> & { admin_invite?: boolean }
  : never;

/** Apollo as the engine's catalogue has it: a test that wants it adds it to `connectorEntries`. */
export const APOLLO: ConnectorEntry = {
  id: "apollo",
  name: "Apollo",
  what: "Finds people and their work emails",
  shelf: "find_people",
  connects_by: "sign_in",
  key_help: null,
  settings: [],
  reads: "people and companies, your Apollo contacts and your credits",
  may_draft: "Email lookups, which spend your credits",
};

/** Hunter as the apps table has it: a sign-in through its MCP server, on Find people. */
export const HUNTER: ConnectorEntry = {
  id: "hunter",
  name: "Hunter",
  what: "Finds work emails, on your credits",
  shelf: "find_people",
  connects_by: "sign_in",
  key_help: null,
  settings: [],
  reads: "people and their emails at a company, your leads and lists, and your credits",
  may_draft:
    "Changes to your leads and lists you ask for, email lookups, which spend your credits, and sequences, which start only on your yes",
};

/** Store Leads as the apps table has it: a sign-in through its MCP server, on Research, only for
 * its Pro plan. */
export const STORE_LEADS: ConnectorEntry = {
  id: "storeleads",
  name: "Store Leads",
  what: "Finds online stores",
  shelf: "research",
  connects_by: "sign_in",
  key_help: null,
  settings: [],
  reads:
    "online stores and their apps, technologies and products (needs a Store Leads Pro plan or above)",
  may_draft: null,
};

/** Copper as the apps table has it: a sign-in through its API, with the app Esoteria registers
 * with Copper, on CRM. */
export const COPPER: ConnectorEntry = {
  id: "copper",
  name: "Copper",
  what: "People, companies, leads, deals",
  shelf: "crm",
  connects_by: "sign_in",
  key_help: null,
  settings: [],
  reads:
    "your people, companies, leads, opportunities, projects and tasks, and the activity logged on them",
  may_draft: "Changes to your records, tasks and logged activity you ask for",
};

/** Asana as the apps table has it: a sign-in through its own MCP server as the app Esoteria
 * registers there, on Projects and tasks. */
export const ASANA: ConnectorEntry = {
  id: "asana",
  name: "Asana",
  what: "Tasks, projects and portfolios",
  shelf: "projects",
  connects_by: "sign_in",
  key_help: null,
  settings: [],
  reads: "your tasks, projects, portfolios and their status updates in the workspace you pick",
  may_draft: "Tasks, comments and status updates you ask for",
};

/** n8n as the apps table has it: a sign-in at the rep's own address, which it asks first, on
 * Automation. */
export const N8N: ConnectorEntry = {
  id: "n8n",
  name: "n8n",
  what: "Your own workflows, run when you ask",
  shelf: "automation",
  connects_by: "sign_in",
  key_help: null,
  settings: [
    {
      id: "address",
      label: "Your n8n address",
      help: "The address you open n8n at, on n8n's cloud or your company's own, such as https://acme.app.n8n.cloud. Atlas signs in there.",
      kind: "text",
      choices: [],
      asked: "before_sign_in",
      default: null,
    },
  ],
  reads:
    "the workflows your n8n admin made available to Atlas, their runs, your projects and data tables, and your credentials' names (an n8n admin must switch on MCP access, then make each workflow available in MCP)",
  may_draft: "Workflows you ask Atlas to run, build or change",
};

/** Nutshell as the apps table has it: a key through its API, on CRM, with the rep's login email
 * asked beside it. */
export const NUTSHELL: ConnectorEntry = {
  id: "nutshell",
  name: "Nutshell",
  what: "Companies, people and leads",
  shelf: "crm",
  connects_by: "key",
  key_help: {
    words:
      "In Nutshell, open Setup, then API keys, and create a key. Paste it here with the email you sign in to Nutshell with.",
    link: "https://app.nutshell.com/setup/api-key",
  },
  settings: [
    {
      id: "email",
      label: "Your Nutshell login email",
      help: "Nutshell takes your key together with the email you sign in with.",
      kind: "text",
      choices: [],
      asked: "with_key",
      default: null,
    },
  ],
  reads: "your companies, people and leads, their activity, notes and tasks, and your pipelines",
  may_draft: "Changes to your records, tasks, notes and activity you ask for",
};

/** Icypeas as the apps table has it: a key through its API, on Find people. */
export const ICYPEAS: ConnectorEntry = {
  id: "icypeas",
  name: "Icypeas",
  what: "Finds work emails and profiles",
  shelf: "find_people",
  connects_by: "key",
  key_help: {
    words:
      "In Icypeas, open API in the sidebar, switch API access on, then copy your key and paste it here.",
    link: "https://app.icypeas.com",
  },
  settings: [],
  reads: "people's work emails and profiles, companies, your searches and your credits",
  may_draft:
    "Email searches and checks, profile lookups and people and company searches, which spend your credits only on your yes",
};

/** Coresignal as the apps table has it: a key through its API, on Research. */
export const CORESIGNAL: ConnectorEntry = {
  id: "coresignal",
  name: "Coresignal",
  what: "Company and people records",
  shelf: "research",
  connects_by: "key",
  key_help: {
    words:
      "In Coresignal's dashboard, copy your key from API keys on its home page, and paste it here.",
    link: "https://dashboard.coresignal.com",
  },
  settings: [],
  reads:
    "companies, people and job postings, their posts and headcount over time, and your credits",
  may_draft:
    "Lookups of companies, people, jobs and posts, which spend your credits only on your yes",
};

/** Twilio as the apps table has it: a key, with its API Key SID, the account, the SMS number and
 * the account's private Auth Token, which verifies callbacks, asked beside it. */
export const TWILIO: ConnectorEntry = {
  id: "twilio",
  name: "Twilio",
  what: "SMS for your selected Twilio number",
  shelf: "outreach",
  connects_by: "key",
  key_help: {
    words:
      "Use a US1 Twilio API Key Secret and its SK-prefixed API Key SID. The key needs message read/send and incoming-number read permissions. Your account Auth Token separately verifies signed callbacks and is kept private. Receiving also needs the callback URL configured on your Twilio number; connecting does not change it.",
    link: "https://console.twilio.com/us1/account/keys-credentials/api-keys",
  },
  settings: [
    {
      id: "api_key_sid",
      label: "API Key SID",
      help: "Starts with SK.",
      kind: "text",
      choices: [],
      asked: "with_key",
      default: null,
    },
    {
      id: "account_sid",
      label: "Account SID",
      help: "The AC-prefixed account that owns this number.",
      kind: "text",
      choices: [],
      asked: "with_key",
      default: null,
    },
    {
      id: "from_number",
      label: "SMS number",
      help: "Your Twilio-owned SMS number in E.164 format, such as +14155550100.",
      kind: "text",
      choices: [],
      asked: "with_key",
      default: null,
    },
    {
      id: "webhook_auth_token",
      label: "Account Auth Token",
      help: "Your account's private Auth Token verifies inbound and delivery callbacks. It is not your API Key Secret.",
      kind: "text",
      choices: [],
      asked: "with_key",
      default: null,
      secret: true,
    },
  ],
  reads: "SMS messages and status for your selected account and number",
  may_draft: "The exact SMS recipient and message you approve",
};

/** WhatsApp Business as the apps table has it: a key, with the business account's, phone's and
 * Meta app's ids and the app's private App Secret, which verifies callbacks, asked beside it. */
export const WHATSAPP_BUSINESS: ConnectorEntry = {
  id: "whatsapp_business",
  name: "WhatsApp Business",
  what: "Messages for your business phone",
  shelf: "outreach",
  connects_by: "key",
  key_help: {
    words:
      "Use a system-user token with WhatsApp business management and messaging access. Use a Meta app dedicated to this phone connection, subscribed to this WABA. Its App Secret verifies callbacks and stays private. Configure the callback after connecting.",
    link: "https://developers.facebook.com/apps/",
  },
  settings: [
    {
      id: "waba",
      label: "WhatsApp Business Account ID",
      help: "The WABA that owns this phone.",
      kind: "text",
      choices: [],
      asked: "with_key",
      default: null,
    },
    {
      id: "phone",
      label: "Phone Number ID",
      help: "The numeric API ID, not the displayed phone number.",
      kind: "text",
      choices: [],
      asked: "with_key",
      default: null,
    },
    {
      id: "app_id",
      label: "Meta App ID",
      help: "An app dedicated to this phone connection.",
      kind: "text",
      choices: [],
      asked: "with_key",
      default: null,
    },
    {
      id: "app_secret",
      label: "Meta App Secret",
      help: "Used only to verify this app and signed callbacks.",
      kind: "text",
      choices: [],
      asked: "with_key",
      default: null,
      secret: true,
    },
  ],
  reads: "your selected WABA, phone, approved templates and received callback evidence",
  may_draft: "The exact business text or approved template message you review",
};

/** Brex as the engine's catalogue has it: a sign-in on the Finance shelf, changes on Finance cards. */
export const BREX: ConnectorEntry = {
  id: "brex",
  name: "Brex",
  what: "Card spend, receipts and trips",
  shelf: "finance",
  connects_by: "sign_in",
  key_help: null,
  settings: [],
  reads: "your card expenses, cards, limits, trips and business accounts",
  may_draft: "Memos, attendees and receipts on your expenses, each only on your yes",
};

/** Instantly as the engine's catalogue has it: a key, and the CRM question once the key is good. */
export const INSTANTLY: ConnectorEntry = {
  id: "instantly",
  name: "Instantly",
  what: "Your campaigns, their numbers and replies",
  shelf: "outreach",
  connects_by: "key",
  key_help: {
    words:
      "In Instantly, open Settings, then Integrations, then API Keys. Press Create API Key, give it all scopes, and paste it here.",
    link: "https://app.instantly.ai/app/settings/integrations",
  },
  settings: [
    {
      id: "crm_recording",
      label: "Does something already record your Instantly emails in your CRM?",
      help: "Such as OutboundSync, a Zapier zap or a Make scenario. Atlas won't log the same emails twice.",
      kind: "choice",
      choices: [
        { value: "yes", label: "Yes" },
        { value: "no", label: "No" },
        { value: "not_sure", label: "Not sure" },
      ],
      asked: "after_key",
      default: null,
    },
  ],
  reads: "your campaigns, their numbers and the replies",
  may_draft: "Campaigns, which launch only on your yes",
};

/** Clay as the engine's catalogue has it: a key, with its research function and credits per company
 * asked beside it. */
export const CLAY: ConnectorEntry = {
  id: "clay",
  name: "Clay",
  what: "Enrichment waterfalls and AI research",
  shelf: "research",
  connects_by: "key",
  key_help: {
    words:
      "In Clay, open Settings, then Account, then API keys. Create a key and paste it here. Research needs a paid Clay plan: Launch, Growth or Enterprise.",
    link: "https://app.clay.com/workspaces/~/settings/account?accountTab=api-keys-beta",
  },
  settings: [
    {
      id: "function_id",
      label: "Your Atlas research function's id",
      help: "Build it once in Clay: open Functions, press New function and name it Atlas research. Give it three inputs, company_name, company_domain and question. Add an AI web research step (Claygent) that answers the question with Yes, No or Unclear, why, and the web address it found it at. Set its outputs to answer, why and source. Then open its Details, turn on API access and copy its id, which starts with t_.",
      kind: "text",
      choices: [],
      asked: "with_key",
      default: null,
    },
    {
      id: "credits_per_company",
      label: "Credits it costs per company",
      help: "Shown next to the AI model in your function: 1 on Helium, 3 on Argon. Atlas estimates research with it before you approve.",
      kind: "number",
      choices: [],
      asked: "with_key",
      default: "1",
    },
  ],
  reads: "your research function's answers and your credit balance",
  may_draft: "Research runs, which spend your credits",
};

/** The engine's connectors, as connector.list lists them. */
export const CONNECTORS: ConnectorEntry[] = [
  ...(["hubspot", "salesforce"] as const).map((id): ConnectorEntry => ({
    id,
    name: { hubspot: "HubSpot", salesforce: "Salesforce" }[id],
    what: {
      hubspot: "Contacts, companies, deals, activity",
      salesforce: "Contacts, accounts, opportunities, activity",
    }[id],
    shelf: "crm",
    connects_by: "sign_in",
    key_help: null,
    settings: [],
    reads: {
      hubspot: "your contacts, companies, deals and their activity",
      salesforce: "your contacts, accounts, opportunities and their activity",
    }[id],
    may_draft: "Changes to your own records you ask for",
  })),
  {
    id: "pipedrive",
    name: "Pipedrive",
    what: "Deals, people, organizations, activity",
    shelf: "crm",
    connects_by: "sign_in_or_key",
    key_help: {
      words: "In Pipedrive, open Personal preferences, then API, and copy your personal API token.",
      link: "https://app.pipedrive.com/settings/api",
    },
    settings: [],
    reads: "your people, organizations, deals and their activity",
    may_draft: "Changes to your own records you ask for",
  },
  {
    id: "google",
    name: "Google",
    what: "Gmail, Calendar, Drive, Docs, Sheets, Contacts",
    shelf: "mail_and_calendar",
    connects_by: "sign_in",
    key_help: null,
    settings: [],
    reads: "Gmail, Calendar, Drive, Contacts, Tasks, Meet, Chat and Forms",
    may_draft: "Emails and invites",
  },
  {
    id: "microsoft",
    name: "Microsoft 365",
    what: "Outlook, Calendar, OneDrive, Teams",
    shelf: "mail_and_calendar",
    connects_by: "sign_in",
    key_help: null,
    settings: [],
    reads: "Outlook, Calendar, OneDrive, Contacts, To Do, OneNote and Teams",
    may_draft: "Emails and invites",
  },
  {
    id: "slack",
    name: "Slack",
    what: "Your channels and messages; sends what you ask",
    shelf: "chat",
    connects_by: "sign_in",
    key_help: null,
    settings: [],
    reads: "the messages and channels you can see",
    may_draft: "Messages",
  },
  {
    id: "notion",
    name: "Notion",
    what: "Only the pages you share",
    shelf: "docs",
    connects_by: "sign_in_or_key",
    key_help: {
      words:
        "In Notion, make an internal integration and copy its secret. Atlas sees only the pages you share with it: on each page, open the menu, then Connections, and add it.",
      link: "https://www.notion.so/profile/integrations",
    },
    settings: [],
    reads: "the pages you share with Atlas",
    may_draft: "Pages and the words added to them",
  },
  {
    id: "github",
    name: "GitHub",
    what: "Repositories, pull requests and issues",
    shelf: "code",
    connects_by: "sign_in_or_key",
    key_help: {
      words:
        "On GitHub, make a fine-grained personal access token for the repositories Atlas may use, with read and write on their contents, issues and pull requests.",
      link: "https://github.com/settings/personal-access-tokens/new",
    },
    settings: [],
    reads: "pull requests, issues, code and CI in the repositories you give it",
    may_draft:
      "Issues and labels; pull requests and comments after you approve. Code changes go to coding jobs",
  },
];

export const LINEAR: ConnectorEntry = {
  id: "linear",
  name: "Linear",
  what: "Issues and projects; changes what you ask",
  shelf: "code",
  connects_by: "sign_in_or_key",
  key_help: {
    words: "In Linear, open Settings, then Security & access, and make a personal API key.",
    link: "https://linear.app/settings/account/security",
  },
  settings: [],
  reads: "your issues and projects when asked",
  may_draft: "Issues, projects and comments you ask for",
};
export const FIGMA: ConnectorEntry = {
  id: "figma",
  name: "Figma",
  what: "Design files and frames; comments when you ask",
  shelf: "docs",
  connects_by: "sign_in_or_key",
  key_help: {
    words:
      "In Figma, open Settings, then Security, and make a personal access token that reads files and writes comments.",
    link: "https://www.figma.com/settings",
  },
  settings: [],
  reads: "design files and selected frames when asked",
  may_draft: "Comments and replies; native editing is unavailable",
};

/** Stripe as the engine's catalogue has it: Esoteria's Stripe App, or a restricted key. */
export const STRIPE: ConnectorEntry = {
  id: "stripe",
  name: "Stripe",
  what: "Customers, invoices, payments, subscriptions",
  shelf: "finance",
  connects_by: "sign_in_or_key",
  key_help: {
    words:
      "In Stripe, open Developers, then API keys, and press Create restricted key. Choose that an AI agent will use it, name it Atlas, and give it Read on customers, invoices, charges, payment intents, subscriptions, payment links, disputes, balance, products and prices, and Write on what Atlas may change for you. Then paste it here.",
    link: "https://dashboard.stripe.com/apikeys",
  },
  settings: [],
  reads:
    "your customers, invoices and whether they're paid, charges, refunds, disputes, subscriptions, payment links, products, prices and balance",
  may_draft:
    "Customers and invoices made, finalized, sent or voided; payment links; refunds; subscriptions cancelled or moved to another price; each only on your yes",
  admin_invite: true,
};
