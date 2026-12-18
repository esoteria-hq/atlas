// The preview's Rolodex pages (rolodex.pages, rolodex.page, rolodex.source, rolodex.history): Priya
// at Acme with the pilot open and a source note her page cites, Rosa and Leo, Acme's page with its
// deal (the open deals' total) and the pilot's own page, a hiring round Priya and Nina share, Nina
// within reach through Priya, and a little of History.
import type { FakeEngine } from "../tests/renderer/fake-engine";
import { entryOf, pageOf } from "../tests/renderer/fake-rolodex-pages";

const DAY = 86_400_000;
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
          "She asked for pricing for 40 seats ([email](../raw/2026/10/gm-18c2.md)). You owe it Friday.",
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
        last_touch: daysAgo(20),
        emails: ["rosa@acme.com"],
      }),
      { handles: ["rosa@acme.com"], body: "On the Acme kickoff with [[people/priya-shah]]." },
    ),
  );
  pages.add(
    pageOf(
      entryOf({
        path: "people/leo-park.md",
        name: "Leo Park",
        tab: "no_reply_yet",
        waiting_on_user: true,
        last_touch: daysAgo(1),
        emails: ["leo@globex.com"],
      }),
      { handles: ["leo@globex.com"], body: "Wrote in about a demo; waiting on your reply." },
    ),
  );
  // The two buyers the preview's noticed finding names as waiting on a reply (world.ts), so a start
  // that shows who waits shows the same two people.
  for (const [slug, name, email] of [
    ["ken-ito", "Ken Ito", "ken@contoso.com"],
    ["lucy-chen", "Lucy Chen", "lucy@globex.com"],
  ] as const)
    pages.add(
      pageOf(
        entryOf({
          path: `people/${slug}.md`,
          name,
          tab: "no_reply_yet",
          waiting_on_user: true,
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
  const acme = { path: "companies/acme.md", name: "Acme" };
  const pilot = {
    name: "Acme pilot",
    stage: "negotiating",
    crm_stage: "Proposal sent",
    amount: 48000,
    currency: "USD",
    close: daysAgo(-20),
    people: [priya],
    page: "deals/acme-pilot.md",
  };
  pages.add(
    pageOf(entryOf({ ...acme, relationship: "client" }), {
      deals: [pilot],
      body: "A logistics company in Austin. [[people/priya-shah]] leads the [[deals/acme-pilot]].",
    }),
  );
  pages.add(
    pageOf(
      entryOf({
        path: "deals/acme-pilot.md",
        name: "Acme pilot",
        company: acme.path,
        company_name: acme.name,
        deal: pilot,
        open_deal: {
          name: pilot.name,
          amount: 48000,
          currency: "USD",
          stage: pilot.stage,
          close: pilot.close,
          last_touch: daysAgo(2),
        },
        people: [priya],
      }),
      {
        people: [{ ...priya, title: "VP Sales", handle: "priya@acme.com" }],
        companies: [acme],
        body: "[[people/priya-shah]] asked for 40 seats; their legal team signs off.",
        links_to: [priya, acme],
      },
    ),
  );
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
    "Email from Priya Shah: **Could you send pricing for 40 seats by Friday?**",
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
