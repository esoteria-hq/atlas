// Sign-in consent hints and prerequisites for each OAuth connector.
import type { Provider } from "../../contract/generated";

export const SIGN_INS: Record<Provider, { hint: string; beforehand?: string; ticks: boolean }> = {
  dataverse: {
    hint: "Sign in to your company Dataverse environment and authorize Atlas.",
    ticks: false,
  },
  zoho_books: { hint: "Select the organization you entered, then authorize Atlas.", ticks: false },
  zoho_crm: { hint: "Sign in to your Zoho CRM account and authorize Atlas.", ticks: false },
  zoho_desk: {
    hint: "Select the same support portal as the organization ID you entered, then authorize Atlas.",
    ticks: false,
  },
  custom_mcp: { hint: "Sign in to your hosted MCP server.", ticks: false },
  google: {
    hint: "Pick your Google account, choose what Atlas may access, then press Continue.",
    ticks: true,
  },
  microsoft: {
    hint: "If your company's IT must approve Atlas first, Microsoft will say so.",
    ticks: true,
  },
  slack: {
    hint: "Pick the workspace at the top of Slack's page, then press Allow.",
    // Slack never sends the user back when they ask their admin instead, so Atlas says it first.
    beforehand:
      "If your company's Slack asks you to request approval, send the request; once your admin approves, connect Slack again here.",
    ticks: false,
  },
  figma: {
    hint: "Allow Figma REST access. Native editing needs separate approved access.",
    ticks: false,
  },
  linear: { hint: "Choose your Linear organization, then allow Atlas.", ticks: false },
  notion: { hint: "Choose your workspace and select the pages Atlas may access.", ticks: false },
  hubspot: { hint: "Pick your company's HubSpot account, then press Connect app.", ticks: false },
  salesforce: { hint: "Log in to your company's Salesforce, then press Allow.", ticks: false },
  pipedrive: {
    hint: "Pick your company's Pipedrive account, then press Allow and Install.",
    ticks: false,
  },
  github: {
    hint: "Authorize Atlas, then pick the repositories it may use in GitHub's Manage.",
    ticks: false,
  },
  apollo: { hint: "Sign in to Apollo if it asks, then press Allow.", ticks: false },
  reddit: {
    hint: "Allow identity and public read access for the approved application.",
    beforehand:
      "Your operator must record Reddit commercial access, rates and supported retention before connecting.",
    ticks: false,
  },
  attio: { hint: "Sign in to Attio if it asks, then allow Atlas.", ticks: false },
  // Close lets the user pick how much Atlas may do; its updates need the most.
  close: {
    hint: "Sign in to Close if it asks, then allow Atlas with the access it asks for, so it can update your records.",
    ticks: false,
  },
  folk: { hint: "Sign in to folk if it asks, then allow Atlas.", ticks: false },
  streak: { hint: "Sign in to Streak if it asks, then allow Atlas.", ticks: false },
  dayai: {
    hint: "Sign in to Day.ai if it asks, pick the workspace and assistant Atlas works as, then allow Atlas.",
    ticks: false,
  },
  affinity: { hint: "Sign in to Affinity if it asks, then allow Atlas.", ticks: false },
  hunter: { hint: "Sign in to Hunter if it asks, then allow Atlas.", ticks: false },
  prospeo: { hint: "Sign in to Prospeo if it asks, then allow Atlas.", ticks: false },
  rocketreach: { hint: "Sign in to RocketReach if it asks, then allow Atlas.", ticks: false },
  anymailfinder: {
    hint: "Sign in to Anymail Finder if it asks, pick your workspace, then allow Atlas.",
    ticks: false,
  },
  findymail: { hint: "Sign in to Findymail if it asks, then allow Atlas.", ticks: false },
  lusha: { hint: "Sign in to Lusha if it asks, then allow Atlas.", ticks: false },
  leadmagic: { hint: "Sign in to LeadMagic if it asks, then allow Atlas.", ticks: false },
  dropcontact: { hint: "Sign in to Dropcontact if it asks, then allow Atlas.", ticks: false },
  bouncer: {
    hint: "Sign in to Bouncer if it asks, pick your organization, then allow Atlas.",
    ticks: false,
  },
  theirstack: { hint: "Sign in to TheirStack if it asks, then allow Atlas.", ticks: false },
  storeleads: { hint: "Sign in to Store Leads if it asks, then allow Atlas.", ticks: false },
  explorium: { hint: "Sign in to Explorium if it asks, then allow Atlas.", ticks: false },
  monid: {
    hint: "Sign in to Monid if it asks, pick your workspace, then allow Atlas.",
    ticks: false,
  },
  treg: {
    hint: "Sign in to Treg if it asks, pick which team pays, then allow Atlas.",
    ticks: false,
  },
  activecampaign: {
    hint: "Log in to your ActiveCampaign account if it asks, then allow Atlas.",
    ticks: false,
  },
  copper: { hint: "Log in to Copper if it asks, then authorize Atlas.", ticks: false },
  tomba: { hint: "Sign in to Tomba if it asks, then allow Atlas.", ticks: false },
  // n8n shows Atlas nothing until its admin switches on MCP access and picks the workflows.
  n8n: {
    hint: "Sign in to your n8n if it asks, then allow Atlas.",
    beforehand:
      "Your n8n admin must first switch on MCP access, in Settings, Instance-level MCP, and make each workflow Atlas may use available in MCP.",
    ticks: false,
  },
  brex: {
    hint: "Sign in to Brex with your own login, then press Allow.",
    beforehand:
      "If Brex says AI assistants are off, ask a Brex admin to turn on Brex in AI assistants under Settings, then Beta features.",
    ticks: false,
  },
  mercury: {
    hint: "Sign in to Mercury with your own login, then press Allow. Atlas only reads Mercury.",
    ticks: false,
  },
  expensify: {
    hint: "Sign in to Expensify with your own login, then press Allow. Atlas only reads Expensify.",
    ticks: false,
  },
  navan: {
    hint: "Sign in to Navan with your company's single sign-on or your password, then press Allow.",
    beforehand:
      "If your company signs in to Navan through single sign-on, a Navan admin must first switch on MCP under Company, then Integrations.",
    ticks: false,
  },
  stripe: {
    hint: "Pick your Stripe account, then install Atlas's app. Atlas acts within what the app asks for.",
    beforehand:
      "Only a Stripe admin can install Atlas's Stripe App. If you aren't one, send your admin a link to sign in with, or ask them for a restricted key and paste it below instead.",
    ticks: false,
  },
  link: {
    hint: "Sign in to Link with your own wallet, then press Allow. Atlas asks you in Link before any purchase.",
    beforehand: "Link pays only for customers in the US and Canada.",
    ticks: false,
  },
  quickbooks: {
    hint: "Sign in to Intuit, pick your company, then press Connect.",
    beforehand:
      "Only a QuickBooks admin can connect Atlas. If you aren't one, send your admin a link to sign in with.",
    ticks: false,
  },
  xero: {
    hint: "Sign in to Xero, pick one organisation, then press Allow access.",
    beforehand:
      "Atlas connects one Xero organisation at a time. To connect another, press Connect again and pick it.",
    ticks: false,
  },
  ramp: {
    hint: "Sign in to Ramp with your own login, then press Allow. Atlas acts with your own Ramp permissions.",
    beforehand:
      "If Ramp says you can't connect, ask a Ramp admin to let you use Ramp MCP under Company, then Integrations.",
    ticks: false,
  },
  intercom: { hint: "Sign in to Intercom if it asks, then allow Atlas.", ticks: false },
  calendly: { hint: "Log in to Calendly if it asks, then allow Atlas.", ticks: false },
  fireflies: { hint: "Sign in to Fireflies if it asks, then allow Atlas.", ticks: false },
  dropbox: { hint: "Sign in to Dropbox if it asks, then allow Atlas.", ticks: false },
  gamma: {
    hint: "Sign in to Gamma if it asks, pick your workspace, then allow Atlas.",
    ticks: false,
  },
  canva: { hint: "Sign in to Canva if it asks, then allow Atlas.", ticks: false },
  miro: {
    hint: "Sign in to Miro if it asks, pick your team, then allow Atlas.",
    beforehand:
      "Miro connects one team at a time: picking another team here disconnects Miro's other apps from the first.",
    ticks: false,
  },
  // Atlassian takes sign-ins only from addresses the user's organization allows.
  atlassian: {
    hint: "Log in to Atlassian if it asks, pick your site, then press Accept.",
    beforehand:
      "If Atlassian says your organization admin must authorize Atlas, ask them to add Atlas under Rovo MCP server, Domain settings, then connect again.",
    ticks: false,
  },
  asana: {
    hint: "Log in to Asana if it asks, pick your workspace, then press Allow.",
    ticks: false,
  },
  // Every monday.com account's admin approves Atlas once.
  monday: {
    hint: "Log in to monday.com if it asks, then allow Atlas.",
    beforehand:
      "If monday.com says admin approval is required, press Request approval; once your admin approves Atlas, connect again here.",
    ticks: false,
  },
  clickup: {
    hint: "Log in to ClickUp if it asks, pick the workspaces Atlas may use, then allow Atlas.",
    ticks: false,
  },
  todoist: { hint: "Log in to Todoist if it asks, then press Agree.", ticks: false },
  airtable: {
    hint: "Log in to Airtable if it asks, choose the bases Atlas may use, then grant access.",
    ticks: false,
  },
  gusto: {
    hint: "Sign in to Gusto with your company admin login, then allow Atlas.",
    ticks: false,
  },
  docusign: {
    hint: "Sign in to DocuSign if it asks, then allow Atlas.",
    ticks: false,
  },
  x: {
    hint: "Sign in to X if it asks, then authorize Atlas.",
    ticks: false,
  },
  linkedin_publish: {
    hint: "Sign in to LinkedIn if it asks, then allow Atlas.",
    ticks: false,
  },
};
