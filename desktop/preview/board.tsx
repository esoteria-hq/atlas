// The area board's tile sheet (FIX-SPEC-AREAS 10, Builder B): each area's board drawn by the real
// components over demo reads (the board tests' own fixtures), at the page's own wide column, for
// Fable's early look and the verifier's "lights up later" captures (RULINGS-AREAS S-5). Not the app:
// no engine, no page around it. `bun run preview`, then /preview/board.html; `?area=sales` (or
// marketing, finance, operations, later, start) shows one part alone. The clock is the fixtures'
// own (2026-11-13, 3 pm UTC). Demo data only (Jordan Avery's world). FIX-SPEC-VISUAL M-20's four
// fixtures: a meeting whose three guests have Rolodex pages and a routine (Operations), a picture
// whose bytes fail (Marketing; no fixture picture has bytes) and a made start that needs an app
// (`start`). FIX-SPEC-VISUAL M-27: `Weekly ops sync` has its brief ready. M-22d: `?hold` keeps
// every file read unanswered.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { SourcesContext } from "../src/renderer/api/sources";
import "../src/renderer/app/main-window.css";
import type { AreaId } from "../src/renderer/app/work/areas";
import { type BoardReads, boardShelves, BoardView } from "../src/renderer/app/work/board";
import { ListSheet } from "../src/renderer/app/work/board/ListView";
import { createNavigator, NavigatorContext } from "../src/renderer/store/nav";
import type { Person } from "../src/renderer/api/people";
import type { Routine } from "../src/renderer/api/routines";
import type { ListedStarter } from "../src/renderer/app/work/areas";
import { GRID } from "../src/renderer/app/work/StartGallery";
import { StarterTile } from "../src/renderer/app/work/StarterTile";
import {
  campaign,
  chat,
  doc,
  emptyReads,
  fakeSources,
  file,
  meeting,
  NOW,
  openDeal,
  openItem,
  page,
  REVOPS,
  REVOPS_ROWS,
} from "../tests/renderer/board-fixtures";
import { TuneCard } from "../src/renderer/app/work/Noticed";
import { createJoined, JoinedContext } from "../src/renderer/store/joined";
import { card, cardNeed, connector } from "../tests/renderer/work-fixtures";

const hoursAgo = (n: number) => NOW / 1000 - n * 3600;
const read = new Date(NOW).toISOString();
const usd = (amount: number, extra: Parameters<typeof openDeal>[1] = {}) =>
  openDeal(amount, { last_touch: "2026-11-10", ...extra });

const SHEETS: Record<string, string[][]> = {
  "sheet-ny": [
    ["Company", "Head of sales", "Hiring"],
    ["Contoso", "D. Ortiz", "6 SDRs"],
    ["Fabrikam", "P. Shah", "3 SDRs"],
    ["Globex", "T. Okafor", "2 SDRs"],
  ],
  "sheet-revops": [
    ["Name", "Company", "Work email"],
    ["S. Chen", "Wingtip", "s.chen@wingtip.example"],
    ["T. Okafor", "Globex", "tom@globex.example"],
  ],
};

/** The words `artifact.text` returns for the decks and documents the covers read (V-R7). */
const TEXTS: Record<string, string> = {
  "deck-contoso":
    "<!-- Slide number: 1 -->\n# Contoso pilot proposal\nForty seats for ninety days, then the full team\nOnboarding in week one, a review in week six\nOne owner on each side",
  "deck-launch":
    "<!-- Slide number: 1 -->\n# Q1 launch plan\nThree launches, one budget\nWebinar in January, the new tier in February\nPaid social only behind the webinar",
  "doc-landing":
    "# Webinar landing page copy\nForecasts you can trust, every Monday\nJoin us on January 22 to see how revenue teams plan with Atlas.\n- Who it is for: revenue leaders\n- What you get: the playbook",
  "deck-cash":
    "<!-- Slide number: 1 -->\n# 13-week cash view\nLowest week: week 7, $182,000\nInvoices due from Contoso and Globex land in week 5",
};

const plan = (name: string) => ({ ...campaign("x").plan, name });

const SALES = emptyReads("sales", {
  prospectLists: [REVOPS],
  campaigns: [
    campaign("c1", {
      plan: plan("Series B RevOps heads"),
      progress: { people: 200, sent: 120, replied: 14 },
    }),
    campaign("c2", {
      plan: plan("NY fintech hiring SDRs"),
      progress: { people: 30, sent: 30, replied: 4 },
      status: "paused",
    }),
    campaign("c3", {
      plan: plan("Nordic renewals"),
      progress: { people: 48, sent: 12, replied: 1 },
      blockers: ["A yes on 12 emails"],
    }),
  ],
  files: [
    file("sheet-ny", "NY fintech, 50 to 200 people.xlsx", "chat-c2", { created_at: hoursAgo(40) }),
    file("sheet-revops", "RevOps heads, Series B.xlsx", "chat-c1", { created_at: hoursAgo(110) }),
    file("deck-contoso", "Contoso pilot proposal.pptx", "chat-c1", { created_at: hoursAgo(20) }),
    file("doc-fabrikam", "Fabrikam renewal plan.doc.md", "chat-c3", { created_at: hoursAgo(70) }),
  ],
  pages: [
    page("people/dana-ortiz.md", {
      company_name: "Contoso",
      waiting_on_user: true,
      open_deal: usd(18_000),
    }),
    page("people/priya-shah.md", {
      title: "CRO",
      company_name: "Fabrikam",
      user_owes: 1,
      open_deal: usd(42_000),
    }),
    page("people/tom-okafor.md", {
      title: "RevOps",
      company_name: "Globex",
      waiting_on_user: true,
    }),
    page("people/sarah-chen.md", {
      title: "VP Eng",
      company_name: "Wingtip",
      tab: "clients",
      open_deal: usd(9_500),
    }),
    page("people/sam-lee.md", { title: "Head of Ops", tab: "clients", open_deal: usd(6_000) }),
  ],
});

const MARKETING = emptyReads("marketing", {
  chats: [
    chat("chat-m1", { preview: "Put together a marketing plan for the Q1 launch" }),
    chat("chat-m2", { preview: "Write me a LinkedIn ad for the Q1 webinar" }),
  ],
  working: new Set(["chat-m2"]),
  files: [
    file("deck-launch", "Q1 launch plan.pptx", "chat-m1", {
      area: "marketing",
      created_at: hoursAgo(6),
    }),
    file("doc-landing", "Webinar landing page copy.doc.md", "chat-m1", {
      area: "marketing",
      created_at: hoursAgo(30),
    }),
    // M-20: a picture whose bytes fail wears its kind's 28 px glyph.
    file("pic-webinar", "Q1 webinar ad.png", "chat-m2", {
      area: "marketing",
      created_at: hoursAgo(8),
      media_type: "image/png",
    }),
  ],
  documents: [
    doc("r1", {
      title: "What competitors changed this month",
      line: "Globex cut its entry price by 20% and added a free tier for teams under ten.",
      session: "chat-m1",
      area: "marketing",
    }),
    doc("r2", {
      title: "Which posts worked",
      line: "Your two posts on pipeline hygiene drew three times the comments of the rest.",
      session: "chat-m1",
      area: "marketing",
      readAt: read,
    }),
    doc("r3", {
      title: "The words buyers use",
      line: "Buyers say a forecast they can trust far more than visibility.",
      session: "chat-m1",
      area: "marketing",
      readAt: read,
    }),
  ],
  connected: [
    {
      ...connector("instantly", "Instantly", "outreach"),
      found: "3 campaigns, 412 sends this week",
    },
    { ...connector("hubspot-mk", "HubSpot Marketing", "outreach"), reads: "your lists and emails" },
  ],
});

const FINANCE = emptyReads("finance", {
  chats: [chat("chat-f1", { preview: "Project our cash for the next 13 weeks." })],
  files: [
    file("deck-cash", "13-week cash view.pptx", "chat-f1", {
      area: "finance",
      created_at: hoursAgo(26),
    }),
  ],
  documents: [
    doc("fr1", {
      title: "Cash for the next 13 weeks",
      line: "You stay above $180,000 through February; the low point is week 7.",
      session: "chat-f1",
      area: "finance",
    }),
    doc("fr2", {
      title: "Where the money went",
      line: "Software spend rose 14% this quarter; Ramp shows three tools nobody opened.",
      session: "chat-f1",
      area: "finance",
      readAt: read,
    }),
  ],
  money: {
    realized: false,
    figures: [
      { book: "grow", currency: "USD", amount_cents: 8_850_000 },
      { book: "save", currency: "USD", amount_cents: 2_250_000 },
    ],
  },
  connected: [
    { ...connector("stripe", "Stripe", "finance"), found: "38 subscriptions, 2 failed this month" },
  ],
});

/** M-20: the three guests of `Weekly ops sync`, with Rolodex pages, so the tile draws their faces. */
const GUESTS: Person[] = ["Sam Lee", "Priya Shah", "Tom Okafor"].map((name) => ({
  id: name.toLowerCase().replace(" ", "-"),
  email: `${name.split(" ")[0]?.toLowerCase()}@fabrikam.example`,
  name,
  relationship: "client",
}));

/** The first Monday at 9 am, local, after `from`: when the routine's cadence next runs it. */
function mondayNineAfter(from: number): Date {
  const next = new Date(from);
  next.setHours(9, 0, 0, 0);
  next.setDate(next.getDate() + ((8 - next.getDay()) % 7));
  if (next.getTime() <= from) next.setDate(next.getDate() + 7);
  return next;
}
const NEXT_RUN = mondayNineAfter(NOW);

/** M-20: a routine added from Operations' `Atlas noticed`, so its tile is placed. Its next run and
 * its one run this week fall on its cadence, Mondays at 9 am (9.3 H11). */
const ROUTINE: Routine = {
  id: "r-vendor-renewals",
  name: "Vendor renewals coming up",
  does: "",
  cadence: "Every Monday at 9 am",
  builtIn: false,
  on: true,
  next: NEXT_RUN.toISOString(),
  running: false,
  hasRuns: true,
  runs: [
    { at: new Date(NEXT_RUN.getTime() - 7 * 86_400_000).toISOString(), status: "ran" },
  ] as Routine["runs"],
};

const OPERATIONS = emptyReads("operations", {
  routines: [ROUTINE],
  added: [
    {
      id: "a-vendor-renewals",
      area: "operations",
      suggestionId: "s-vendor-renewals",
      name: ROUTINE.name,
      turnsOn: null,
      at: NOW - 86_400_000,
    },
  ],
  chats: [chat("chat-o1", { preview: "We're choosing between Wingtip and Globex" })],
  meetings: [
    meeting("mt1", 16, {
      title: "Contoso onboarding",
      brief: { state: "ready", documentId: "brief-1" },
    }),
    meeting("mt2", 17, { title: "Wingtip renewal", attendees: ["Sarah Chen"] }),
    // M-27: its brief is ready, so `Brief ready` is seen beside its three faces.
    meeting("mt3", 18, {
      title: "Weekly ops sync",
      attendees: ["Sam Lee", "Priya Shah", "Tom Okafor"],
      brief: { state: "ready", documentId: "brief-3" },
    }),
  ],
  pages: [
    page("companies/wingtip.md", { tab: "vendors", user_owes: 1, title: null, company_name: null }),
    page("companies/globex.md", { tab: "vendors", title: null, company_name: null }),
    page("people/ana-ruiz.md", {
      tab: "vendors",
      title: "Account manager",
      company_name: "Fabrikam",
    }),
    page("companies/acme-logistics.md", { tab: "vendors", title: null, company_name: null }),
  ],
  documents: [
    doc("brief-1", {
      kind: "pre",
      title: "Contoso onboarding",
      line: "Dana wants the data import done before the kickoff; two seats are still unassigned.",
    }),
    doc("brief-3", {
      kind: "pre",
      title: "Weekly ops sync",
      line: "Sam wants the vendor renewals settled before Friday; Tom has the Wingtip numbers.",
    }),
    doc("or1", {
      title: "Two vendors compared",
      line: "Wingtip is cheaper by $4,200 a year; Globex answers support in half the time.",
      session: "chat-o1",
      area: "operations",
      readAt: read,
    }),
    doc("or2", {
      title: "What still needs your answer",
      line: "Four emails this week still wait on you; the Globex contract is the oldest.",
      session: "chat-o1",
      area: "operations",
      readAt: read,
    }),
  ],
});

const negotiating = usd(42_000, { name: "Renewal", stage: "negotiating", close: "2026-12-15" });
const proposal = usd(18_000, { stage: "replied", close: "2026-12-30", last_touch: "2026-10-20" });

/** What only a coming read feeds (S-5), from typed fixtures: shown here, never in the product. */
/** A card the engine files under marketing, once areas ask 1 (V29) sends `area` on cards. */
const GOING = cardNeed(
  Object.assign(card("going-1", { summary: "LinkedIn post: the Q1 webinar, Thursday 9 am" }), {
    area: "marketing",
  }),
);

const LATER = {
  going: emptyReads("marketing", { going: [GOING] }),
  picture: emptyReads("finance", {
    picture: {
      state: "read",
      again: false,
      picture: {
        cash: {
          amounts: [{ currency: "USD", amount_minor: 41_230_000, apps: ["Stripe"] }],
          apps: ["Stripe"],
        },
        owed_to_you: {
          amounts: [
            { currency: "USD", amount_minor: 3_650_000, apps: ["Stripe"] },
            { currency: "EUR", amount_minor: 420_000, apps: ["Stripe"] },
          ],
          apps: ["Stripe"],
        },
        overdue: { amounts: [], apps: ["Stripe"] },
        spent_this_month: { amounts: [], apps: [] },
        read_at: hoursAgo(0.2),
        failed: ["QuickBooks"],
        cut: [],
      },
    },
  }),
  reading: emptyReads("finance", { picture: { state: "reading" } }),
  open: emptyReads("operations", {
    open: {
      items: [
        openItem("o1", "Send Contoso the signed order form", {
          whose_move: "user",
          deadline: hoursAgo(-30),
        }),
        openItem("o2", "Wingtip's revised quote", { people: ["Ana"] }),
      ],
      total: 2,
    },
  }),
  deals: emptyReads("sales", {
    pages: [
      page("people/priya-shah.md", {
        tab: "clients",
        company_name: "Fabrikam",
        open_deal: negotiating,
      }),
      page("people/dana-ortiz.md", {
        tab: "clients",
        company_name: "Contoso",
        open_deal: proposal,
      }),
    ],
  }),
};

function Board({ title, of }: { title: string; of: BoardReads }) {
  return (
    <section data-preview-area={of.area.id} className="flex flex-col gap-6">
      <h1 className="m-0 text-page font-medium text-ink">{title}</h1>
      <BoardView reads={of} shelves={boardShelves(of)} offline={false} arrived={new Set()} />
    </section>
  );
}

const AREAS: Record<Exclude<AreaId, "make">, BoardReads> = {
  sales: SALES,
  marketing: MARKETING,
  finance: FINANCE,
  operations: OPERATIONS,
};

/** M-20 and M-13: a start that made something but now needs an app it can be given leads with its
 * glyph and that app's 28 px mark, no peek, alone with `?area=start`. */
const MADE_NEEDS_APP: ListedStarter = {
  id: "using-instantly",
  skill: "using-instantly",
  kind: "outreach",
  title: "A campaign to many people",
  say: "Set up a new Instantly campaign for ",
  whole: false,
  acts: false,
  canRun: false,
  needsName: "Instantly",
  app: "instantly",
};

const START_PART = (
  <section data-preview-area="start" className="flex flex-col gap-3">
    <h1 className="m-0 text-page font-medium text-ink">A made start that needs an app (M-13)</h1>
    <ul className={GRID}>
      <StarterTile
        starter={MADE_NEEDS_APP}
        mark="mail"
        pinned={false}
        isNew={false}
        app={{ ...connector("instantly", "Instantly", "outreach", "off"), monogram: "In" }}
        made={{
          kind: "lines",
          lines: ["Series B RevOps heads", "200 people, 120 sent"],
          at: NOW - 2 * 86_400_000,
        }}
        waits={false}
        onStart={() => undefined}
        onConnect={() => undefined}
        onPin={() => undefined}
      />
    </ul>
  </section>
);

/** The list view's sheet, alone with `?area=list` for its capture. */
const LIST_PART = (
  <section className="flex flex-col gap-3">
    <h1 className="m-0 text-page font-medium text-ink">Sales: a list Atlas fills</h1>
    <ListSheet list={REVOPS} rows={REVOPS_ROWS} now={NOW} />
  </section>
);

const PARTS: Record<string, ReactNode> = {
  ...Object.fromEntries(
    Object.entries(AREAS).map(([id, of]) => [id, <Board key={id} title={of.area.label} of={of} />]),
  ),
  list: LIST_PART,
  start: START_PART,
  later: (
    <section data-preview-area="later" className="flex flex-col gap-10">
      <h1 className="m-0 text-page font-medium text-ink">Lights up when the engine sends it</h1>
      <Board title="Marketing: Going out (V29)" of={LATER.going} />
      <section className="flex flex-col gap-3">
        <h1 className="m-0 text-page font-medium text-ink">Every area: Tune (V68)</h1>
        <TuneCard brief={{ text: "", save: () => undefined }} onClose={() => undefined} />
      </section>
      <Board title="Finance: the money picture, read" of={LATER.picture} />
      <Board title="Finance: the money picture, reading" of={LATER.reading} />
      <Board title="Operations: Open (V33)" of={LATER.open} />
      <Board title="Sales: Deals (V67)" of={LATER.deals} />
      {LIST_PART}
    </section>
  ),
};

const asked = new URLSearchParams(location.search).get("area") ?? "";
// With no `?area=`, every part once: the list view is already inside `later`.
const shown =
  asked in PARTS
    ? [PARTS[asked]]
    : Object.entries(PARTS).flatMap(([key, part]) => (key === "list" ? [] : [part]));
const root = document.getElementById("root");
if (!root) throw new Error("board.html is missing #root");
// The board tests' sources, with the Rolodex's people the meeting's guests (M-20).
const FIXTURE_SOURCES = fakeSources(SHEETS, false, TEXTS).sources;
/** FIX-SPEC-VISUAL M-22d: `?hold` keeps every file read unanswered, so each waiting room stays in
 * view to be looked at beside its settled frame. */
const HELD: ReadonlySet<PropertyKey> = new Set(["fileText", "fileSheets", "fileBytes"]);
const hold = new URLSearchParams(location.search).has("hold");
const SOURCES = new Proxy(FIXTURE_SOURCES, {
  get: (target, name, receiver): unknown => {
    if (name === "people") return async () => ({ people: GUESTS });
    if (hold && HELD.has(name)) return () => new Promise(() => undefined);
    return Reflect.get(target, name, receiver);
  },
});
const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
createRoot(root).render(
  <StrictMode>
    <QueryClientProvider client={client}>
      <SourcesContext value={SOURCES}>
        <NavigatorContext value={createNavigator()}>
          <JoinedContext value={createJoined()}>
            <main className="h-screen overflow-y-auto bg-paper py-10">
              <div className="mx-auto flex w-full max-w-[1120px] flex-col gap-16 px-12">
                {shown.map((part, i) => (
                  <div key={i}>{part}</div>
                ))}
              </div>
            </main>
          </JoinedContext>
        </NavigatorContext>
      </SourcesContext>
    </QueryClientProvider>
  </StrictMode>,
);
