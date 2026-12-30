// What Work's four areas hold in the preview: Sales' open deals at every stage with a campaign and
// a list Atlas is filling, a marketing job under way, Finance's app to connect, Operations' open
// items and vendors, and which of the waiting cards and files belong to which. Every name is made
// up.
import type {
  CampaignView,
  OpenItemView,
  ProspectColumnView,
  ProspectListView,
} from "../src/contract/generated";
import type { AreaId } from "../src/renderer/app/work/areas";
import { INSTANTLY, STRIPE } from "../tests/renderer/fake-catalogue";
import type { FakeEngine } from "../tests/renderer/fake-engine";
import { entryOf, pageOf } from "../tests/renderer/fake-rolodex-pages";
import { task } from "./world-chats";

const DAY = 86_400;
const now = () => Date.now() / 1000;
const dayAt = (days: number) => new Date((now() + days * DAY) * 1000).toISOString().slice(0, 10);

/** The waiting cards and files of each area, by id and by name. */
const CARDS: readonly (readonly [AreaId, readonly string[]])[] = [
  ["sales", ["c-crm", "c-slack", "c-nudge"]],
  ["marketing", ["c-campaign"]],
  ["finance", ["c-finance", "c-buy-ramp"]],
  ["operations", ["c-booking"]],
];
const FILES: readonly (readonly [AreaId, RegExp])[] = [
  ["sales", /territory|step/i],
  ["marketing", /chart/i],
];

interface Deal {
  person: string;
  title: string;
  company: string;
  name: string;
  amount: number;
  stage: string;
  /** Days from today: when it closes, and when they last spoke. */
  closes: number | null;
  spoke: number;
  waiting?: boolean;
}

const DEALS: readonly Deal[] = [
  {
    person: "Cara Lindqvist",
    title: "Head of Operations",
    company: "Tidewell",
    name: "Renewal",
    amount: 30_000,
    stage: "contacted",
    closes: 30,
    spoke: -5,
  },
  {
    person: "Ines Moreau",
    title: "COO",
    company: "Marlowe Foods",
    name: "Pilot",
    amount: 21_000,
    stage: "contacted",
    closes: null,
    spoke: -3,
  },
  {
    person: "Dan Keel",
    title: "Finance Director",
    company: "Keel Shipyards",
    name: "Trial",
    amount: 8_000,
    stage: "replied",
    closes: null,
    spoke: -1,
    waiting: true,
  },
  {
    person: "Elena Marsh",
    title: "VP Sales",
    company: "Brightwater",
    name: "Expansion",
    amount: 74_000,
    stage: "meeting",
    closes: 18,
    spoke: -30,
  },
  {
    person: "Sam Osei",
    title: "CTO",
    company: "Harrow & Finch",
    name: "Seats",
    amount: 12_500,
    stage: "meeting",
    closes: 3,
    spoke: -1,
  },
  {
    person: "Ana Ruiz",
    title: "VP Sales",
    company: "Fieldline",
    name: "Rollout",
    amount: 52_000,
    stage: "negotiating",
    closes: 12,
    spoke: -2,
  },
];

const slug = (words: string) => words.toLowerCase().replace(/[^a-z]+/g, "-");

/** Each deal on its person's page and on a page of its own, so People counts and says the same. */
function people(engine: FakeEngine): void {
  for (const deal of DEALS) {
    const person = { path: `people/${slug(deal.person)}.md`, name: deal.person };
    const open_deal = {
      name: deal.name,
      amount: deal.amount,
      currency: "USD",
      stage: deal.stage,
      close: deal.closes === null ? null : dayAt(deal.closes),
      last_touch: dayAt(deal.spoke),
    };
    const path = `deals/${slug(`${deal.company} ${deal.name}`)}.md`;
    engine.rolodexPages.add(
      pageOf(
        entryOf({
          path,
          name: `${deal.company} ${deal.name.toLowerCase()}`,
          company: `companies/${slug(deal.company)}.md`,
          company_name: deal.company,
          deal: { ...open_deal, crm_stage: null, people: [person], page: path },
          open_deal,
          people: [person],
        }),
        { people: [{ ...person, title: deal.title, handle: null }], body: "" },
      ),
    );
    engine.rolodexPages.add(
      pageOf(
        entryOf({
          path: `people/${slug(deal.person)}.md`,
          name: deal.person,
          title: deal.title,
          company: `companies/${slug(deal.company)}.md`,
          company_name: deal.company,
          relationship: "prospect",
          tab: "prospects",
          waiting_on_user: deal.waiting ?? false,
          last_touch: dayAt(deal.spoke),
          updated: dayAt(deal.spoke),
          open_deal,
        }),
        { body: `${deal.title} at ${deal.company}. Asked about the ${deal.name.toLowerCase()}.` },
      ),
    );
  }
  for (const [person, title, company] of [
    ["Mira Holt", "Account manager", "Northgate Print"],
    ["Owen Tran", "Owner", "Tran Catering"],
  ] as const)
    engine.rolodexPages.add(
      pageOf(
        entryOf({
          path: `people/${slug(person)}.md`,
          name: person,
          title,
          company_name: company,
          relationship: "vendor",
          tab: "vendors",
          last_touch: dayAt(-6),
          updated: dayAt(-6),
        }),
        { body: `${title} at ${company}.` },
      ),
    );
}

const campaign = (): CampaignView => ({
  id: "campaign-logistics",
  revision: 1,
  status: "running",
  origin_task_id: "campaign-logistics-task",
  session_id: "s-prospects",
  area: "sales",
  plan: {
    name: "Logistics heads, East",
    mode: "send",
    audience: "Heads of logistics on the East Coast",
    desired_count: 120,
    exclusions: [],
    tone: "plain",
    cta: "a short call",
    sequence: [],
    routes: [],
    requirements: [],
    sender_connection_id: "",
    sender_accounts: [],
    schedule: "",
    timezone: "America/New_York",
    prospect_list_id: "list-cfos",
  },
  skill_versions: {},
  progress: { people: 120, sent: 80, replied: 9 },
  blockers: [],
  created_at: now() - 4 * DAY,
  updated_at: now() - 2 * 3600,
});

const ROWS = [
  ["Noor Haddad", "CFO", "Pell Instruments"],
  ["Greta Lund", "CFO", "Ostrava Tooling"],
  ["Theo Banks", "Finance Director", "Calder Mills"],
  ["Yuki Mori", "CFO", "Ashgrove Paper"],
  ["Lena Fox", "VP Finance", "Redfern Pumps"],
  ["Omar Said", "CFO", "Vale Ceramics"],
  ["Ruth Kline", "Controller", "Birch & Sons"],
  ["Ivo Petrov", "CFO", "Marston Glass"],
] as const;
const FILLED = 5;

function list(engine: FakeEngine): void {
  const total = ROWS.length;
  const given = (id: ProspectColumnView["id"]): ProspectColumnView => ({
    id,
    kind: "given",
    filled: total,
    total,
    filling: false,
  });
  const made: ProspectListView = {
    id: "list-cfos",
    name: "CFOs at mid-size makers",
    created_at: now() - DAY,
    rows: total,
    columns: [
      given("name"),
      given("title"),
      given("company"),
      { id: "email", kind: "filled", filled: FILLED, total, filling: true },
    ],
    waiting_card_ids: [],
  };
  engine.handlers["prospect_list.list"] = (_params, { answer }) => answer({ lists: [made] });
  engine.handlers["prospect_list.rows"] = (_params, { answer }) =>
    answer({
      rows: ROWS.map(([name, title, company], i) => ({
        row: i + 1,
        name,
        title,
        company,
        place: "",
        email: i < FILLED ? `${slug(name.split(" ")[0] ?? "")}@${slug(company)}.example` : "",
        phone: "",
        signal: null,
      })),
      total,
    });
}

const item = (
  id: string,
  heading: string,
  whose_move: OpenItemView["whose_move"],
  days: number,
  due: number | null,
  people: string[] = [],
): OpenItemView => ({
  id,
  heading,
  whose_move,
  people,
  since: now() - days * DAY,
  deadline: due === null ? null : now() + due * DAY,
  next_check: now() + DAY,
  area: "operations",
  session_id: null,
});

/** Seeds what the four areas hold over the sample world. */
export function seedAreas(engine: FakeEngine): void {
  for (const [area, ids] of CARDS)
    for (const id of ids) {
      const card = engine.cards.get(id);
      if (card) card.area = area;
    }
  for (const file of engine.publishedFiles.values())
    for (const [area, named] of FILES) if (named.test(file.name)) file.area = area;
  people(engine);
  list(engine);
  engine.handlers["campaign.list"] = (_params, { answer }) => answer({ campaigns: [campaign()] });
  engine.openItems.items = [
    item("nda", "Northgate owes the signed NDA", "them", 4, 2, ["Mira Holt"]),
    item("lease", "Office lease renewal terms", "user", 6, -1),
    item("laptop", "Laptop order for the new hire", "atlas", 1, 5),
    item("insurance", "Insurance quotes compared", "atlas", 3, null),
    item("offsite", "Menu for the January offsite", "them", 2, 9, ["Owen Tran"]),
  ];
  engine.connectorEntries = [
    ...engine.connectorEntries,
    ...[INSTANTLY, STRIPE].filter(
      (entry) => !engine.connectorEntries.some((had) => had.id === entry.id),
    ),
  ];
  const post = "launch-post";
  engine.publishedFiles.set(post, {
    id: post,
    task_id: post,
    session_id: "s-competitors",
    reply_id: null,
    name: "January launch post.md",
    kind: "markdown",
    media_type: "text/markdown",
    size: 220,
    digest: post,
    created_at: now() - 5 * 3600,
    area: "marketing",
  });
  engine.publishedBytes.set(
    post,
    new TextEncoder().encode(
      "# Plan your quarter in an hour\n\nMost teams spend a week on it. Here is how three of ours did it before lunch.\n\n- One page, not a deck\n- Numbers first\n- Owners by name\n",
    ),
  );
  // A job Atlas is on now, in a chat of Marketing's.
  engine.stored.startedFrom("s-competitors", "marketing");
  engine.seed(
    "s-competitors",
    [["rep", "What did our three closest competitors change on their pricing pages?"]],
    "Competitor pricing read",
  );
  engine.tasks.set(
    "competitors-run",
    task("competitors-run", "s-competitors", {
      instruction: "Read three competitors' pricing pages",
      status: "running",
      status_line: "is reading Fabrikam's pricing page",
    }),
  );
  engine.money.byArea = { sales: engine.money.financial };
}
