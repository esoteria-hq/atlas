// Connector browsing uses business categories independently of execution shelves and skill packages.
import type { ConnectorShelf as EngineShelf, McpPresetView } from "../../../contract/generated";
import { type Connector, connectorId } from "../../api/connectors";
import type { IconName } from "../../components/icon";

export const CATEGORIES = [
  { id: "communication", name: "Communication", icon: "chat" },
  { id: "sales", name: "Sales", icon: "sales" },
  { id: "marketing", name: "Marketing", icon: "marketing" },
  { id: "finance", name: "Finance", icon: "finance" },
  { id: "productivity", name: "Productivity", icon: "doc" },
  { id: "support", name: "Customer support", icon: "headset" },
  { id: "operations", name: "Operations", icon: "ops" },
  { id: "hr", name: "HR and recruiting", icon: "people" },
  { id: "research", name: "Research", icon: "research" },
  { id: "data", name: "Data and analytics", icon: "scale" },
  { id: "design", name: "Design and media", icon: "pen" },
  { id: "engineering", name: "Engineering", icon: "eng" },
  { id: "automation", name: "Automation", icon: "bolt" },
] as const satisfies readonly { id: string; name: string; icon: IconName }[];

export type Category = (typeof CATEGORIES)[number]["id"];

const SHELF_CATEGORY = {
  mail_and_calendar: "communication",
  chat: "communication",
  crm: "sales",
  find_people: "sales",
  outreach: "marketing",
  finance: "finance",
  docs: "productivity",
  projects: "productivity",
  code: "engineering",
  research: "research",
  automation: "automation",
} satisfies Record<EngineShelf, Category>;
const SHELF_ALIASES: Readonly<Record<string, Category>> = {
  ...SHELF_CATEGORY,
  meetings: "productivity",
};
const NATIVE_CATEGORY: Readonly<Record<string, Category>> = {
  figma: "design",
  canva: "design",
  gamma: "design",
  miro: "design",
  clay: "sales",
  theirstack: "sales",
  storeleads: "sales",
  coresignal: "sales",
  linear: "productivity",
  zoho_desk: "support",
  twilio: "communication",
  whatsapp_business: "communication",
  agentmail: "communication",
  okta: "operations",
  onepassword: "operations",
  gusto: "hr",
  docusign: "operations",
  x: "marketing",
  linkedin_publish: "marketing",
  datadog: "engineering",
  pagerduty: "engineering",
  aws: "engineering",
  intercom: "support",
  bigquery: "data",
  snowflake: "data",
  google_analytics: "data",
  google_search_console: "data",
  shopify: "marketing",
  google_ads: "marketing",
  meta_ads: "marketing",
  square: "finance",
  instagram: "marketing",
  plaid: "finance",
  mixpanel: "data",
  box: "productivity",
  zoom: "communication",
  workday: "hr",
};
export const connectorCategory = (c: Connector): Category =>
  NATIVE_CATEGORY[connectorId(c)] ?? categoryForShelf(c.shelf);

/** A hosted app's category is the engine's (`work_areas.hosted_category`), which also places its
 * cards' area. */
export const presetCategory = (p: McpPresetView): Category => p.business;

/** Resolve old shelf links as well as current category links, without changing account routing. */
export function categoryForShelf(shelf: string): Category {
  return CATEGORIES.find((c) => c.id === shelf)?.id ?? SHELF_ALIASES[shelf] ?? "productivity";
}

/** Whether a link's word names a kind of app, or an engine shelf of them. */
export const namesCategory = (word: string): boolean =>
  CATEGORIES.some((c) => c.id === word) || Object.hasOwn(SHELF_ALIASES, word);

export const categoryName = (id: Category): string =>
  CATEGORIES.find((c) => c.id === id)?.name ?? id;

export function matchesPreset(preset: McpPresetView, words: string): boolean {
  return `${preset.name} ${preset.about} ${preset.category} ${categoryName(presetCategory(preset))}`
    .toLowerCase()
    .includes(words.trim().toLowerCase());
}
