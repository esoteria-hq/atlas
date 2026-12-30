// The sample world the preview's fake engine serves (the renderer tests' FakeEngine): the tests'
// Rolodex week as pages (Priya at Acme, Rosa, Dan, Leo, Elena...) and her last LinkedIn
// connections file, the Rolodex's fuller pages over them (world-rolodex.ts), the
// rep's connections, a card of every kind
// waiting for her yes (world-cards.ts), the Atlas cards from her routines and Atlas's own work
// (world-work.ts), the month's tally (what went out this month and the answers), a call the engine
// wrote up (world-meetings.ts), the chats (world-chats.ts) and What Atlas did (world-trail.ts).
// Pages the engine doesn't serve yet read the sample sources (sources.ts).
import type { AskedQuestion, FinancialEntry } from "../src/contract/generated";
import type { FakeComputer } from "../tests/renderer/fake-grants";
import type { FakeEngine } from "../tests/renderer/fake-engine";
import { WEEK } from "../tests/renderer/rolodex-week";
import { WAITING } from "./world-cards";
import { seedChats } from "./world-chats";
import { seedRecordedCall } from "./world-meetings";
import { seedRolodexPages } from "./world-rolodex";
import { seedTrail } from "./world-trail";
import { previewSuggestions } from "./world-suggestions";
import { seedWork, WORK_QUESTIONS } from "./world-work";

/** Atlas's questions, by the task asking. */
const QUESTIONS: Record<string, AskedQuestion[]> = {
  ...WORK_QUESTIONS,
  "research-wingtip": [
    {
      question: "Count Wingtip's contractors too?",
      options: ["Yes", "Employees only"],
      answer_kind: "choice",
      presentation: "question",
    },
  ],
  renewal: [
    {
      question: "Which contract should it follow?",
      options: ["2025 MSA", "2023 order form"],
      answer_kind: "choice",
      presentation: "question",
    },
  ],
};

function rolodex(engine: FakeEngine): void {
  // The week's people as their pages; world-rolodex.ts writes fuller pages over some of them.
  engine.rolodexPages.fromRows(WEEK);
  // Her LinkedIn connections file, handed in seven weeks ago; one dropped now lands as the engine
  // counts it (fake-linkedin.ts).
  engine.linkedIn.file = {
    read_at: Date.now() / 1000 - 49 * 86400,
    connections: 1240,
    stale: false,
  };
}

function connections(engine: FakeEngine): void {
  engine.rep.name = "Dana Whitfield"; // allow-word: rep
  engine.connect("dana@northwind.io");
  engine.connectMicrosoft("dana@northwind.onmicrosoft.com");
  engine.connectSlack("dana@northwind.io", "Dana", {
    name: "Northwind",
    address: "northwind.slack.com",
  });
  engine.connectCrm("hubspot", "dana@northwind.io", "Dana Whitfield", { name: "Northwind" });
  engine.connectApp("apollo", "dana@northwind.io", "Dana Whitfield");
  engine.connectInstantly("Northwind Outbound");
  engine.calendar.accounts = [
    { id: "connection-1", address: "dana@northwind.io", provider: "google" },
    { id: "connection-2", address: "dana@northwind.onmicrosoft.com", provider: "microsoft" },
  ];
}

/** What went out this month, as worth.tally counts it: Grow and Save in dollars, a deal in euros
 * on its own, and the answers. */
/** One benefit behind the month's money: what is still in play and what was realized. */
function benefit(
  id: string,
  book: "grow" | "save",
  currency: string,
  inPlay: number,
  realized: number,
  goal: string,
  calculation: string,
  source: string,
): FinancialEntry {
  return {
    id,
    category: book,
    currency,
    amount_cents: inPlay + realized,
    aggregate_cents: inPlay + realized,
    remaining_cents: inPlay,
    realized_cents: realized,
    card_keys: [`card-${id}`],
    explanation: {
      reason: `${goal} is real money the work supports.`,
      goal,
      success_condition: "The order is signed and paid.",
      sources: [source],
      assumptions: [],
      uncertainty: "",
      calculation,
      relevance: "",
    },
  };
}

function month(engine: FakeEngine): void {
  const counted = "each deal counted once, at its latest amount";
  engine.money.financial = {
    month: new Date().toISOString().slice(0, 7),
    in_play: [
      { book: "grow", amount_cents: 3_120_000, currency: "USD" },
      { book: "grow", amount_cents: 800_000, currency: "EUR" },
      { book: "save", amount_cents: 2_250_000, currency: "USD" },
    ],
    realized: [{ book: "grow", amount_cents: 500_000, currency: "USD" }],
    // The benefits behind those totals, adding up to them.
    outcomes: [
      benefit(
        "acme",
        "grow",
        "USD",
        1_200_000,
        500_000,
        "the Acme pilot",
        "24 seats × $500 a year, $5,000 paid on signing",
        "the Acme order form in Drive",
      ),
      benefit(
        "contoso",
        "grow",
        "USD",
        1_920_000,
        0,
        "Contoso's Q1 expansion",
        "40 more seats × $480 for the year",
        "Elena's email of Oct 2",
      ),
      benefit(
        "berlin",
        "grow",
        "EUR",
        800_000,
        0,
        "Berlin office pricing",
        "20 seats × €400 a year",
        "Jonas Weber's reply",
      ),
      benefit(
        "globex",
        "save",
        "USD",
        2_250_000,
        0,
        "keeping the Globex renewal",
        "120 seats × $187.50 a year, after the 10% off",
        "the Globex contract in Drive",
      ),
    ],
  };
  engine.money.tally = {
    month: new Date().toISOString().slice(0, 7),
    figures: [
      {
        book: "grow",
        amount_cents: 3_120_000,
        currency: "USD",
        basis: "Litware rollout and the Acme pilot",
        how: `Litware rollout $19,200 and the Acme pilot $12,000, from 3 drafts that went out; ${counted}`,
      },
      {
        book: "save",
        amount_cents: 2_250_000,
        currency: "USD",
        basis: "Contoso's Q1 expansion and the Globex renewal",
        how: `Contoso's Q1 expansion $14,000 and the Globex renewal $8,500, from 2 drafts that went out; ${counted}`,
      },
      {
        book: "grow",
        amount_cents: 800_000,
        currency: "EUR",
        basis: "Fabrikam Berlin",
        how: `Fabrikam Berlin €8,000, from 1 draft that went out; ${counted}`,
      },
    ],
    answers: 14,
  };
}

/** Seeds `engine` (and the rep's Mac, `computer`) with the whole sample world. */
export function seedWorld(engine: FakeEngine, computer: FakeComputer): void {
  rolodex(engine);
  seedRolodexPages(engine);
  connections(engine);
  for (const each of WAITING) engine.cards.set(each.id, structuredClone(each));
  seedWork(engine);
  month(engine);
  seedRecordedCall(engine);
  seedChats(engine, computer);
  seedTrail(engine);
  engine.pageAsks.suggest = previewSuggestions;
  // One finding Atlas noticed on Sales that names two people, so the noticed tile's leading faces
  // are seen.
  engine.work.suggestions = [
    {
      id: "replies-i-owe",
      area: "sales",
      name: "Replies I owe",
      what: "lists the buyers waiting on a reply from you",
      cadence: "every weekday at 8 am",
      evidence: "Ken Ito and Lucy Chen are waiting on your reply.",
      subjects: [
        { name: "Ken Ito", page: "people/ken-ito.md" },
        { name: "Lucy Chen", page: "people/lucy-chen.md" },
      ],
    },
  ];
  engine.handlers["task.questions"] = ({ task_id }, { answer }) =>
    answer(
      QUESTIONS[task_id]
        ? { question_id: `${task_id}:question-1`, questions: QUESTIONS[task_id] }
        : { questions: [] },
    );
}
