// Connector browsing uses business categories independently of execution shelves and skill packages.
import type { ConnectorShelf as EngineShelf, McpPresetView } from "../../../contract/generated";
import type { Connector } from "../../api/connectors";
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
};
const HOSTED_CATEGORY: Readonly<Record<string, Category>> = {
  communications: "communication",
  sales: "sales",
  research: "research",
  productivity: "productivity",
  data: "data",
  design: "design",
  engineering: "engineering",
  automation: "automation",
};
const HOSTED_SERVICE_CATEGORY: Readonly<Record<string, Category>> = {
  "airops-grok-plugin": "marketing",
  athenahq: "marketing",
  profound: "marketing",
  "ryze-ai": "marketing",
  migma: "marketing",
  nitrosend: "marketing",
  "qrstuff-mcp-server": "marketing",
  "fast-io": "productivity",
  allo: "communication",
  speko: "communication",
  "listen-labs": "research",
  usertesting: "research",
  "tubealfred-youtube": "research",
  "pi-security": "engineering",
  githits: "engineering",
  readme: "engineering",
  tinyfish: "automation",
  atlan: "data",
  flexport: "operations",
  freightright: "operations",
  envoy: "operations",
  raisely: "finance",
  aleph: "finance",
  daloopa: "finance",
  monid: "research",
  "sp-global": "finance",
  "you--you-finance": "finance",
  revenuecat: "finance",
  beehiiv: "marketing",
  brevo: "marketing",
  buffer: "marketing",
  clickfunnels: "marketing",
  "customer-io": "marketing",
  kit: "marketing",
  klaviyo: "marketing",
  mailerlite: "marketing",
  postiz: "marketing",
  zernio: "marketing",
  ahrefs: "marketing",
  semrush: "marketing",
  webflow: "marketing",
  wix: "marketing",
  "wordpress-com": "marketing",
  plain: "support",
  kapa: "support",
  ashby: "hr",
  greenhouse: "hr",
  workable: "hr",
  "windmill-hr": "hr",
  upwork: "hr",
  feishu: "communication",
  lark: "communication",
  basecamp: "productivity",
  smartsheet: "productivity",
  excalidraw: "design",
  "cloudinary--cloudinary-asset-mgmt": "design",
  "cloudinary--cloudinary-env-config": "design",
  "cloudinary--cloudinary-smd": "design",
  context7: "engineering",
  "context-dev": "engineering",
  postman: "engineering",
  prisma: "engineering",
};

export const connectorCategory = (c: Connector): Category =>
  NATIVE_CATEGORY[c.connector ?? c.id] ?? categoryForShelf(c.shelf);

export const presetCategory = (p: McpPresetView): Category =>
  HOSTED_SERVICE_CATEGORY[p.id] ??
  HOSTED_SERVICE_CATEGORY[p.service_id] ??
  HOSTED_CATEGORY[p.category] ??
  "productivity";

/** Resolve old shelf links as well as current category links, without changing account routing. */
export function categoryForShelf(shelf: string): Category {
  return CATEGORIES.find((c) => c.id === shelf)?.id ?? SHELF_ALIASES[shelf] ?? "productivity";
}

export const categoryName = (id: Category): string =>
  CATEGORIES.find((c) => c.id === id)?.name ?? id;

export function matchesPreset(preset: McpPresetView, words: string): boolean {
  return `${preset.name} ${preset.about} ${preset.category} ${categoryName(presetCategory(preset))}`
    .toLowerCase()
    .includes(words.trim().toLowerCase());
}
