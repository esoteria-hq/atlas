// The preview's Rolodex pages (rolodex.pages, rolodex.page, rolodex.source, rolodex.history): Priya
// at Acme with the pilot open and a source note her page cites, Rosa and Leo, a page for each open
// deal and for each company anyone works at (`seedDealsAndCompanies`), a hiring round Priya and
// Nina share, Nina within reach through Priya, and a little of History.
import type { PageDeal } from "../src/contract/generated";
import type { FakeEngine } from "../tests/renderer/fake-engine";
import { entryOf, pageOf } from "../tests/renderer/fake-rolodex-pages";

/** The open deals, once: Sales reads them from the people on them, People from their own pages and
 * their companies', and what cards and Activity say they are worth is the same (world-cards.ts,
 * world-trail.ts). */
interface Deal {
  slug: string;
  name: string;
  company: string;
  person: string;
  stage: string;
  crm_stage: string;
  amount: number;
  currency: string;
  /** Days from today. */
  closes: number;
  touched: number;
  about: string;
}
const DEALS: readonly Deal[] = [
  {
    slug: "acme-pilot",
    name: "Acme pilot",
    company: "Acme",
    person: "Priya Shah",
    stage: "negotiating",
    crm_stage: "Contract sent",
    amount: 12_000,
    currency: "USD",
    closes: 20,
    touched: 2,
    about: "[[people/priya-shah]] asked for 24 seats; their legal team signs off.",
  },
  {
    slug: "contoso-expansion",
    name: "Contoso expansion",
    company: "Contoso",
    person: "Elena Novak",
    stage: "negotiating",
    crm_stage: "Negotiation",
    amount: 14_000,
    currency: "USD",
    closes: 41,
    touched: 24,
    about: "Seats for the Oslo office. [[people/elena-novak]] wants last quarter's numbers first.",
  },
  {
    slug: "litware-rollout",
    name: "Litware rollout",
    company: "Litware",
    person: "Tom Berg",
    stage: "meeting",
    crm_stage: "Demo",
    amount: 19_200,
    currency: "USD",
    closes: 62,
    touched: 40,
    about:
      "The whole support team, after a demo. [[people/tom-berg]] needs someone senior behind it.",
  },
  {
    slug: "globex-renewal",
    name: "Globex renewal",
    company: "Globex",
    person: "Lucy Chen",
    stage: "negotiating",
    crm_stage: "Negotiation",
    amount: 8_500,
    currency: "USD",
    closes: 33,
    touched: 0,
    about: "A second year on the same terms. [[people/lucy-chen]] decides.",
  },
];
/** The companies the people on this page work at, each with a page of its own. */
const COMPANIES: readonly { name: string; about: string; relationship?: "client" }[] = [
  {
    name: "Acme",
    relationship: "client",
    about: "A logistics company in Austin. [[people/priya-shah]] leads the [[deals/acme-pilot]].",
  },
  { name: "Contoso", relationship: "client", about: "Industrial parts, from Oslo." },
  { name: "Litware", relationship: "client", about: "Support software for clinics." },
  { name: "Globex", about: "Energy, in Rotterdam. Up for renewal." },
  { name: "Wingtip", about: "Toys, in Copenhagen." },
];
const slugOf = (name: string) => name.toLowerCase().replace(/[^a-z0-9]+/g, "-");
const companyLink = (name: string) => ({ path: `companies/${slugOf(name)}.md`, name });
const personLink = (name: string) => ({ path: `people/${slugOf(name)}.md`, name });
const openDealOf = (deal: Deal) => ({
  name: deal.name,
  amount: deal.amount,
  currency: deal.currency,
  stage: deal.stage,
  close: daysAgo(-deal.closes),
  last_touch: daysAgo(deal.touched),
});

const DAY = 86_400_000;
function openDealFor(person: string) {
  const deal = DEALS.find((one) => one.person === person);
  return deal ? openDealOf(deal) : null;
}
const daysAgo = (days: number) => new Date(Date.now() - days * DAY).toISOString().slice(0, 10);

export function seedRolodexPages(engine: FakeEngine): void {
  const pages = engine.rolodexPages;
  pages.add(
    pageOf(
      entryOf({
        path: "people/priya-shah.md",
        name: "Priya Shah",
        title: "VP Sales",
        company: "companies/acme.md",
        company_name: "Acme",
        relationship: "client",
        tab: "clients",
        last_touch: daysAgo(2),
        user_owes: 1,
        labels: ["VIP"],
        open_deal: openDealFor("Priya Shah"),
        emails: ["priya@acme.com"],
      }),
      {
        handles: ["priya@acme.com"],
        owes: [{ who: "user", what: "Send the pilot pricing", due: daysAgo(-2), lapsed: false }],
        body: [
          "## Who she is",
          "",
          "VP Sales at [[companies/acme]], running the pilot on their side.",
          "",
          "## Where things stand",
          "",
          "She asked for pricing for 24 seats ([email](../raw/2026/10/gm-18c2.md)).",
          "",
          "## Touches",
          "",
          "- Kickoff call with [[people/rosa-lima|Rosa]] and the Acme team.",
        ].join("\n"),
        links_to: [
          { path: "companies/acme.md", name: "Acme" },
          { path: "people/rosa-lima.md", name: "Rosa Lima" },
        ],
        linked_from: [{ path: "people/nina-ross.md", name: "Nina Ross" }],
        connections: [
          {
            kind: "mutual",
            via: [{ path: "people/nina-ross.md", name: "Nina Ross" }],
            reason: "Nina introduced Priya during the Q3 pilot kickoff.",
          },
        ],
      },
    ),
  );
  pages.add(
    pageOf(
      entryOf({
        path: "people/rosa-lima.md",
        name: "Rosa Lima",
        tab: "not_sure_yet",
        company_name: "Wingtip",
        last_touch: daysAgo(20),
        emails: ["rosa@wingtip.com"],
      }),
      { handles: ["rosa@wingtip.com"], body: "On the Acme kickoff with [[people/priya-shah]]." },
    ),
  );
  pages.add(
    pageOf(
      entryOf({
        path: "people/leo-park.md",
        name: "Leo Park",
        tab: "no_reply_yet",
        waiting_on_user: true,
        company_name: "Globex",
        last_touch: daysAgo(1),
        emails: ["leo@globex.com"],
      }),
      { handles: ["leo@globex.com"], body: "Wrote in about a demo; waiting on your reply." },
    ),
  );
  // The two buyers the preview's noticed finding names as waiting on a reply (world.ts), so a start
  // that shows who waits shows the same two people.
  for (const [slug, name, email, company] of [
    ["ken-ito", "Ken Ito", "ken@contoso.com", "Contoso"],
    ["lucy-chen", "Lucy Chen", "lucy@globex.com", "Globex"],
  ] as const)
    pages.add(
      pageOf(
        entryOf({
          path: `people/${slug}.md`,
          name,
          tab: "no_reply_yet",
          waiting_on_user: true,
          company: companyLink(company).path,
          company_name: company,
          open_deal: openDealFor(name),
          last_touch: daysAgo(0),
          updated: daysAgo(0),
          emails: [email],
        }),
        { handles: [email], body: "Wrote in this week; waiting on your reply." },
      ),
    );
  pages.add(
    pageOf(entryOf({ path: "people/nina-ross.md", name: "Nina Ross", title: "CFO" }), {
      body: "Named with [[people/priya-shah]] on Acme's org chart.",
    }),
  );
  const priya = { path: "people/priya-shah.md", name: "Priya Shah" };
  const acme = companyLink("Acme");
  // The week's people named on a deal carry it, as the engine sends each their own largest one.
  for (const deal of DEALS) {
    const page = pages.pages.get(personLink(deal.person).path);
    if (page) page.entry.open_deal = openDealOf(deal);
  }
  const nina = { path: "people/nina-ross.md", name: "Nina Ross" };
  pages.add(
    pageOf(
      entryOf({ path: "topics/q1-hiring.md", name: "Q1 hiring round", people: [priya, nina] }),
      {
        people: [
          { ...priya, title: "VP Sales", handle: "priya@acme.com" },
          { ...nina, title: "CFO", handle: null },
        ],
        companies: [acme],
        body: "[[people/priya-shah]] and [[people/nina-ross]] each sent a candidate.",
        links_to: [priya, nina],
      },
    ),
  );
  pages.sources.set(
    "raw/2026/10/gm-18c2.md",
    "Email from Priya Shah: **Could you send pricing for 24 seats?**",
  );
  pages.withinReach = [
    {
      page: { path: "people/nina-ross.md", name: "Nina Ross" },
      via: [{ path: "people/priya-shah.md", name: "Priya Shah" }],
    },
  ];
  pages.changes = [
    {
      id: "c2",
      at: new Date(Date.now() - DAY).toISOString(),
      by: "atlas",
      why: "Read Priya's pricing email",
      paths: ["people/priya-shah.md"],
    },
    {
      id: "c1",
      at: new Date(Date.now() - 3 * DAY).toISOString(),
      by: "user",
      why: "Priya leads the pilot, not Rosa",
      paths: ["people/priya-shah.md", "people/rosa-lima.md"],
    },
  ];
}

/** A page for every company someone in People works at and every open deal someone there carries,
 * so People counts the deals Sales shows, each at the same amount. Run once everyone is in. */
export function seedDealsAndCompanies(engine: FakeEngine): void {
  const pages = engine.rolodexPages;
  const people = [...pages.pages.values()].filter(
    // The user's own company is no page of theirs.
    ({ entry }) => entry.kind === "person" && !entry.colleague && entry.tab !== "colleagues",
  );
  const dealsAt = new Map<string, PageDeal[]>();
  const listed = new Set<string>();
  for (const { entry } of people) {
    const { open_deal: open, company_name: company } = entry;
    if (!open || !company) continue;
    const written = DEALS.find((deal) => deal.name === open.name);
    const path = `deals/${written?.slug ?? slugOf(`${company} ${open.name}`)}.md`;
    if (listed.has(path)) continue;
    listed.add(path);
    const who = { path: entry.path, name: entry.name };
    const at = companyLink(company);
    const deal: PageDeal = {
      name: open.name,
      stage: open.stage,
      crm_stage: written?.crm_stage ?? null,
      amount: open.amount,
      currency: open.currency,
      close: open.close,
      people: [who],
      page: path,
    };
    dealsAt.set(company, [...(dealsAt.get(company) ?? []), deal]);
    pages.add(
      pageOf(
        entryOf({
          path,
          name: open.name,
          company: at.path,
          company_name: company,
          deal,
          open_deal: open,
          people: [who],
        }),
        {
          people: [{ ...who, title: entry.title, handle: entry.emails[0] ?? null }],
          companies: [at],
          body: written?.about ?? `[[${entry.path.replace(/\.md$/, "")}]] is the one deciding.`,
          links_to: [who, at],
        },
      ),
    );
  }
  for (const name of new Set(people.flatMap(({ entry }) => entry.company_name ?? []))) {
    const known = COMPANIES.find((company) => company.name === name);
    const here = people.filter(({ entry }) => entry.company_name === name);
    for (const { entry } of here) entry.company = companyLink(name).path;
    pages.add(
      pageOf(entryOf({ ...companyLink(name), relationship: known?.relationship ?? null }), {
        deals: dealsAt.get(name) ?? [],
        people: here.map(({ entry }) => ({
          path: entry.path,
          name: entry.name,
          title: entry.title,
          handle: entry.emails[0] ?? null,
        })),
        body: known?.about ?? "",
      }),
    );
  }
}
