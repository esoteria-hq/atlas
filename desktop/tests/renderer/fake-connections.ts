// The rep's connections as the fake engine (fake-engine.ts) lists them: each provider's consent
// page, and a connection's view made the way the engine sends it.
import type { ConnectionView, Provider } from "../../src/contract/generated";

/** Each provider's consent page, as the engine answers connection.start; for an app at the rep's
 * own address, its path there. */
export const SIGN_IN_PAGES: Record<Provider, string> = {
  dataverse: "https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
  zoho_books: "https://accounts.zoho.com/oauth/v2/auth",
  zoho_crm: "https://accounts.zoho.com/oauth/v2/auth",
  zoho_desk: "https://accounts.zoho.com/oauth/v2/auth",
  custom_mcp: "Custom MCP",
  reddit: "Reddit",
  linear: "https://linear.app/oauth/authorize",
  figma: "https://www.figma.com/oauth",
  github: "https://github.com/login/oauth/authorize",
  google: "https://accounts.google.com/o/oauth2/v2/auth",
  microsoft: "https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
  slack: "https://slack.com/oauth/v2/authorize",
  notion: "https://api.notion.com/v1/oauth/authorize",
  hubspot: "https://app.hubspot.com/oauth/authorize",
  salesforce: "https://login.salesforce.com/services/oauth2/authorize",
  pipedrive: "https://oauth.pipedrive.com/oauth/authorize",
  apollo: "https://mcp.apollo.io/mcp/oauth_metadata/redirect_to_authorize",
  attio: "https://app.attio.com/oidc/authorize",
  close: "https://app.close.com/oauth2/authorize/",
  folk: "https://app.folk.app/oauth/authorize",
  streak: "https://api.streak.com/oauth2/start",
  dayai: "https://day.ai/integrations/authorize",
  affinity: "https://login.affinity.co/auth/oauth2/authorize",
  hunter: "https://hunter.io/oauth/authorize",
  prospeo: "https://prod.prospeo.io/api/v2/oauth/authorize",
  rocketreach: "https://rocketreach.co/mcp-oauth/authorize",
  anymailfinder: "https://api.anymailfinder.com/oauth/authorize",
  findymail: "https://app.findymail.com/oauth/authorize",
  lusha: "https://auth.lusha.com/oauth-ui/authorize",
  leadmagic: "https://clerk.leadmagic.io/oauth/authorize",
  dropcontact: "https://mcp.dropcontact.com/authorize",
  bouncer: "https://api.usebouncer.com/mcp/oauth2/authorize",
  theirstack: "https://api.theirstack.com/mcp/authorize",
  storeleads: "https://storeleads.app/oauth2/authorize",
  explorium: "https://mcp-v2.explorium.ai/authorize",
  activecampaign: "/oauth/authorize",
  copper: "https://app.copper.com/oauth/authorize",
  tomba: "https://app.tomba.io/oauth/authorize",
  n8n: "/mcp-oauth/authorize",
  brex: "https://accounts-api.brex.com/oauth2/default/v1/authorize",
  mercury: "https://mcp.mercury.com/authorize",
  expensify: "https://www.expensify.com/oauth/authorize",
  navan: "https://login.navan.com/authorize",
  ramp: "https://mcp.ramp.com/oauth/authorize?auth_level=auto",
  stripe: "https://marketplace.stripe.com/oauth/v2/authorize",
  quickbooks: "https://appcenter.intuit.com/connect/oauth2",
  link: "https://login.link.com/auth",
  xero: "https://login.xero.com/identity/connect/authorize",
  intercom: "https://mcp.intercom.com/authorize",
  calendly: "https://calendly.com/oauth/authorize",
  fireflies: "https://api.fireflies.ai/authorize",
  dropbox: "https://www.dropbox.com/oauth2/authorize",
  gamma: "https://auth.gamma.app/oauth/authorize",
  canva: "https://www.canva.com/api/oauth/authorize",
  miro: "https://mcp.miro.com/authorize",
  atlassian: "https://auth.atlassian.com/authorize",
  asana: "https://app.asana.com/-/oauth_authorize",
  monday: "https://auth.monday.com/oauth2/authorize",
  clickup: "https://mcp.clickup.com/oauth/authorize",
  todoist: "https://todoist.com/oauth/authorize",
  airtable: "https://airtable.com/oauth2/v1/authorize",
};

/** What a test says of a connection: its provider and address, and anything else it sets. */
export type ConnectionFields = Pick<ConnectionView, "provider" | "address"> &
  Partial<ConnectionView>;

/** A connected account as connection.list sends it: connected, with no name, products,
 * workspace, CRM account, settings, notice or admin who connected it unless `fields` give them. */
export function connectionView(id: string, fields: ConnectionFields): ConnectionView {
  return {
    id,
    name: "",
    state: "connected",
    products: [],
    problem: null,
    workspace: null,
    crm_account: null,
    settings: {},
    notice: null,
    connected_by: null,
    ...fields,
  };
}
