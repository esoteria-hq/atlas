// The mark a skill wears wherever it is listed: the app's own logo when it works in one app, else
// one icon. Every skill Atlas brings itself has its icon chosen by hand; one that Work also offers
// as a start wears that start's. The user's own, and a teammate's, take theirs from their name.
import type { SkillView } from "../../../contract/generated";
import type { IconName } from "../../components/icon";
import {
  FINANCE_STARTERS,
  MARKETING_STARTERS,
  OPERATIONS_STARTERS,
  SALES_STARTERS,
} from "../work/area-starters";

/** Work's starts, by the skill each rests on. A flag there would say it is the user's move. */
const BY_START: ReadonlyMap<string, IconName> = new Map(
  [SALES_STARTERS, MARKETING_STARTERS, FINANCE_STARTERS, OPERATIONS_STARTERS]
    .flat()
    .flatMap(({ skill, mark }) =>
      mark ? [[skill, mark === "flag" ? "plan" : mark] as const] : [],
    ),
);

const BY_HAND: readonly (readonly [icon: IconName, skills: readonly string[]])[] = [
  ["invoice", ["import-receipt"]],
  ["cal", ["meeting-brief"]],
  ["bed", ["accommodation-booking", "guest-travel-and-hotels"]],
  ["bell", ["proactive-sales", "playbook-account-signals"]],
  ["book", ["sales-enablement"]],
  ["branch", ["source-control", "test-before-merge"]],
  ["browser", ["frontend-design"]],
  ["camera", ["image-search", "smb-product-shots", "style-tryon", "find-the-clippable-moments"]],
  ["card", ["purchases", "credit-card-max"]],
  ["chat", ["messaging", "text"]],
  ["crm", ["account-management", "crm-work"]],
  ["dashboard", ["campaign-review", "data-analysis", "data-visualization", "health-review"]],
  ["doc", ["documents", "docx", "kitchen-table-newspaper"]],
  ["watch", ["playbook-watchlist"]],
  ["eye", ["accessibility-pass", "public-share-security-audit"]],
  ["file", ["pdf"]],
  ["flight", ["flight-tracking", "trip-transport"]],
  ["folder", ["media-library"]],
  ["frame", ["pptx", "slides"]],
  ["globe", ["trip-planning"]],
  ["sheet", ["xlsx", "map-an-export"]],
  ["headset", ["customer-service"]],
  ["home", ["home-search", "control-home-robot", "control-matic", "control-navimow"]],
  ["legal", ["contract-review"]],
  ["list", ["form-design", "grocery-shopping"]],
  ["mails", ["reply-handling"]],
  ["marketing", ["campaign"]],
  ["mic", ["generate-podcast", "voice"]],
  ["ops", ["store-operations"]],
  ["parcel", ["food-ordering", "orders-and-returns", "late-shipment-follow-up"]],
  ["pen", ["signature-workflow", "drawing-pictures"]],
  ["person", ["seller-context"]],
  ["place", ["place-discovery", "rideshare"]],
  ["plan", ["playbook-weekly-planner", "workout-planning"]],
  ["quote", ["social-publishing"]],
  ["repeat", ["subscription-management"]],
  ["research", ["account-research", "wide-research"]],
  ["deals", ["deal-management"]],
  ["scale", ["mortgage-comparison"]],
  ["server", ["data-query"]],
  ["sun", ["morning-brief", "houseplant-care-card", "houseplant-care-first-run"]],
  ["table", ["restaurant-recommendations"]],
  ["tag", ["marketplaces", "shopping"]],
  ["tasks", ["task-management", "hand-off-the-fixes", "next-steps-to-tickets", "promise-tracker"]],
  ["term", ["code-changes", "prove-plugin-local"]],
  ["ticket", ["event-tickets"]],
  ["trend", ["fitness-tracking"]],
  ["upload", ["file-hosting"]],
  ["wave", ["music-discovery", "spoken-audio"]],
  ["work", ["job-search"]],
];

const CHOSEN: ReadonlyMap<string, IconName> = new Map(
  BY_HAND.flatMap(([icon, names]) => names.map((name) => [name, icon] as const)),
);

/** Words in a skill's name, the most telling first; each is matched from the start of a word. */
const BY_WORD: readonly (readonly [RegExp, IconName])[] = [
  [/\b(getting started|setup|set up|onboard\w*|bootstrap|connect\w*|import)\b/, "plug"],
  [/\b(e-?mails?|inbox|newsletter|outreach|first touch|cold)\b/, "mail"],
  [/\b(calendar|schedul\w*|week ahead|standup|run of show|day of)\b/, "cal"],
  [/\b(meetings?|recaps?|transcri\w*|recording|captions?|overheard)\b/, "wave"],
  [/\b(calls?|phone|voicemail|coaching|filler)\b/, "phone"],
  [/\b(podcast|audio|voice|music|sound|song|speech)\b/, "mic"],
  [
    /\b(videos?|clips?|film|footage|reels?|animat\w*|motion|hyperframes|images?|photos?|pictures?|thumbnails?|screenshots?|gif|still|selfie|pfp|sprite\w*|media)\b/,
    "camera",
  ],
  [/\b(slides?|decks?|pptx|presentations?|pitch)\b/, "frame"],
  [/\b(sheets?|spreadsheets?|excel|xlsx|csv|tables?|matrix|tracker|ledger)\b/, "sheet"],
  [/\b(competitors?|competitive|battlecard|rival)\b/, "swords"],
  [
    /\b(charts?|dashboards?|metrics?|analytics|kpis?|report\w*|digest|scorecard|score)\b/,
    "dashboard",
  ],
  [/\b(ads?|campaigns?|bids|launch|marketing|marketer|comms|gtm)\b/, "marketing"],
  [/\b(forecast|trend\w*|growth|health|performance|pulse|what moved)\b/, "trend"],
  [/\b(seo|keywords?|search\w*|visibility|citation|answer engine)\b/, "research"],
  [/\b(legal|contracts?|compliance|nda|privacy|policy)\b/, "legal"],
  [/\b(invoic\w*|billing|receipts?|refunds?)\b/, "invoice"],
  [/\b(expens\w*|payments?|spend|spending|budgets?|budget pace|credits?|savings)\b/, "wallet"],
  [/\b(pricing|price|packaging|quote)\b/, "tag"],
  [/\b(financ\w*|cash|tax|revenue|arr|valuation|accounting)\b/, "finance"],
  [/\b(support|tickets?|churn|success)\b/, "headset"],
  [
    /\b(hiring|recruit\w*|candidates?|interview\w*|resume|shortlist|role|team|experts?|people)\b/,
    "people",
  ],
  [/\b(leads?|prospect\w*|target list|qualification|icp)\b/, "target"],
  [/\b(accounts?|crm|customers?|contacts?)\b/, "crm"],
  [/\b(deals?|pipeline|sales|sell\w*|proposal|objection)\b/, "deals"],
  [/\b(venue|local|places?|map|street|travel)\b/, "place"],
  [/\b(trip|flights?|airports?)\b/, "flight"],
  [/\b(events?|guests?)\b/, "ticket"],
  [
    /\b(social|posts?|tweets?|thread|quotes?|testimonials?|humanizer|slop|copy|messaging|positioning)\b/,
    "quote",
  ],
  [/\b(routines?|recurring|weekly|monthly|nightly|daily|loop|resync)\b/, "repeat"],
  [/\b(watch\w*|monitor\w*|signals?|track\w*|diff)\b/, "watch"],
  [/\b(drive|files?|folders?|storage|workspace)\b/, "folder"],
  [/\b(web|website|browser|site|landing|pages?|html|frontend|screen)\b/, "browser"],
  [/\b(design|figma|ui|ux|style|art|logo|brand|palette|critique|icon|make)\b/, "pen"],
  [/\b(bugs?|qa|triage|reproduce|broke|fix\w*)\b/, "bug"],
  [/\b(pr|git|github|pull request|branch)\b/, "branch"],
  [
    /\b(code|coding|api|sdk|deploy|engineering|software|shell|terminal|cli|scripts?|test\w*|proto)\b/,
    "term",
  ],
  [/\b(data|database|schema|warehouse|etl)\b/, "server"],
  [
    /\b(research|market|discovery|insights?|scan|investigator|findings?|evidence|proof)\b/,
    "research",
  ],
  [
    /\b(memory|knowledge|notes?|learn\w*|book|guide|handbook|course|journal|principles|standards|frameworks?)\b/,
    "book",
  ],
  [/\b(goals?|okrs?|strategy|roadmap|priorit\w*|plan\w*|playbook)\b/, "plan"],
  [
    /\b(tasks?|to ?dos?|checklist|follow ups?|follow through|next steps?|open|outstanding|queue|promise)\b/,
    "tasks",
  ],
  [
    /\b(docs?|docx|pdf|briefs?|prep|writ\w*|draft\w*|content|blog|article|memo|case study|prd)\b/,
    "doc",
  ],
  [/\b(automat\w*|workflow|trigger|agent|bot|orchestration)\b/, "act"],
];

/** The engine's own lines of work and the catalog's, by their first word. */
const BY_WORK: Readonly<Record<string, IconName>> = {
  sales: "sales",
  marketing: "marketing",
  business: "work",
  finance: "finance",
  legal: "legal",
  design: "pen",
  engineering: "term",
  development: "term",
  product: "layers",
  operations: "ops",
  recruiting: "people",
  personal: "person",
  everyday: "sun",
  documents: "doc",
  playbooks: "plan",
  data: "server",
};

export function skillIcon(skill: Pick<SkillView, "name"> & Partial<SkillView>): IconName {
  // Two of one name in the catalog are told apart by who brought them:
  // "account-research--humanizer".
  const own = skill.name.toLowerCase();
  const chosen = CHOSEN.get(own) ?? BY_START.get(own);
  if (chosen) return chosen;
  const words = own.replace(/^.*--/, "").replaceAll(/[-_]+/g, " ");
  const named = BY_WORD.find(([word]) => word.test(words));
  if (named) return named[1];
  const work = (skill.category ?? "").toLowerCase().split(/\W+/)[0] ?? "";
  return BY_WORK[work] ?? "bolt";
}

/** The skills Atlas brings that work in one app, by the first word of their name; "using-apollo"
 * says its own. */
const APPS: Readonly<Record<string, string>> = {
  apollo: "apollo",
  atlassian: "jira",
  canva: "canva",
  clickup: "clickup",
  glean: "glean",
  mercury: "mercury",
  notion: "notion",
  ramp: "ramp",
};

/** The app a skill works in, by the id its logo is filed under; null when it is no one app's. */
export function skillApp(skill: Pick<SkillView, "name"> & Partial<SkillView>): string | null {
  if (skill.connector) return skill.connector;
  if (skill.origin === "personal" || skill.kind === "template") return null;
  const [first = "", ...rest] = skill.name.toLowerCase().split("-");
  return first === "using" ? rest.join("_") : (APPS[first] ?? null);
}
