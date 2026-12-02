// What Atlas did in the preview's world, as the engine's `trail.list` serves it, agreeing with the
// month's tally (world.ts): the drafts that went out in Dana's name this month with their worth
// and receipt (the Acme pilot twice, counted once; two not yet seen, so raised), the 14 answers, a
// routine's run and its card, the Rolodex's inbox reads as runs, what Atlas learned, and the
// briefs and the file it made (the samples' own, so they open).
import type { TrailRecord as WireRecord, Worth } from "../src/contract/generated";
import type { FakeEngine } from "../tests/renderer/fake-engine";
import { wireRecord } from "../tests/renderer/fake-trail-engine";

const ago = (hours: number) => Date.now() / 1000 - hours * 3600;

const worth = (
  amount: number,
  book: Worth["book"],
  basis: string,
  how: string,
  source: string,
  currency = "USD",
): Worth => ({
  deal_id: basis,
  amount_cents: amount * 100,
  currency,
  book,
  basis,
  how,
  source,
  by: "atlas",
});

const YES = { kind: "yes", name: null } as const;

const ACME_PILOT = worth(
  12_000,
  "grow",
  "the Acme pilot",
  "Acme's open deal, $12,000 at Proposal, read from HubSpot deal 18273645 on 3 Oct",
  "HubSpot deal 18273645",
);

/** A draft that went out on Dana's yes. */
function went(
  id: string,
  hours: number,
  text: string,
  value: Worth,
  sent: WireRecord["sent"],
  more: Partial<WireRecord> = {},
): WireRecord {
  return wireRecord({
    id: `card:${id}`,
    kind: "did",
    at: ago(hours),
    text,
    origin: "email_draft",
    out: true,
    by: YES,
    value,
    sent,
    ...more,
  });
}

/** The month's 14 answers, as the tally counts them. */
const QUESTIONS = [
  "Who signs off on Acme's renewal?",
  "Which Nordic accounts went quiet?",
  "What changed in Maersk's rate notice?",
  "When does Globex's contract end?",
  "What did Elena ask for on Oct 2?",
  "How many seats does Contoso have?",
  "Who else is on the Litware deal?",
  "What did we agree with Northwind on Tuesday?",
  "Is Fabrikam still on the old price?",
  "What's on my calendar Thursday?",
  "Who introduced me to Nina?",
  "What's the Acme pilot's next step?",
  "Which deals have no next step?",
  "What did Priya say about the board?",
];

function answers(): WireRecord[] {
  return QUESTIONS.map((question, n) =>
    wireRecord({
      id: `answer:${n}`,
      kind: "did",
      at: ago(0.5 + n * 0.75),
      text: `Answered “${question}”`,
      // The last was asked in the ask box on Priya's page: it says so and opens her page.
      ...(question.startsWith("What did Priya")
        ? {
            detail: "On Priya Shah's page",
            link: { to: "person" as const, id: "p_priya", tab: null },
          }
        : { detail: "In chat" }),
      origin: "chat",
      by: { kind: "asked", name: null },
      answer: true,
      sent: { to: [], subject: null, body: "Here's what I found in your mail and the Rolodex." },
    }),
  );
}

function records(): WireRecord[] {
  return [
    wireRecord({
      id: "inbox:today:ok",
      kind: "did",
      at: ago(1),
      text: "Read 14 emails and 2 meetings",
      detail: "Checked 3 times",
      origin: "inbox-sweep",
      by: { kind: "own", name: null },
      run: { status: "success", count: 3 },
    }),
    went(
      "acme-pilot-terms",
      2,
      "Emailed Priya Shah: Pilot terms",
      ACME_PILOT,
      {
        to: ["Priya Shah"],
        subject: "Pilot terms",
        body: "Hi Priya,\n\nThe pilot terms are attached: 30 seats for 90 days, then the annual price.\n\nBest, Dana",
      },
      { link: { to: "person", id: "p_priya", tab: null }, seen: false },
    ),
    went(
      "contoso-q1",
      3,
      "Emailed Elena Novak: Q1 seats",
      worth(
        14_000,
        "save",
        "Contoso's Q1 expansion",
        "Contoso's expansion, $14,000 at Proposal, read from HubSpot deal 4471 on 2 Oct",
        "HubSpot deal 4471",
      ),
      {
        to: ["Elena Novak"],
        subject: "Q1 seats",
        body: "Hi Elena,\n\nFor Q1 we'd add 40 seats on your current terms. Happy to walk your team through it Thursday.\n\nBest, Dana",
      },
      { link: { to: "person", id: "p_elena", tab: null }, seen: false },
    ),
    wireRecord({
      id: "brief-today",
      kind: "made",
      at: ago(3.5),
      text: "Two renewals need you before noon",
      detail: "Morning brief · Acme's board meets at 2 pm.",
      origin: "document:morning",
      link: { to: "document", id: "brief-today", tab: null },
    }),
    wireRecord({
      id: "file:file-check",
      kind: "made",
      at: ago(4),
      text: "pipeline-check.pdf",
      detail: "PDF · from “Pipeline check”",
      origin: "file",
      link: { to: "file", id: "file-check", tab: null },
    }),
    went(
      "globex-renewal",
      12,
      "Emailed Leo Park: Renewal terms",
      worth(
        8_500,
        "save",
        "the Globex renewal",
        "Globex's renewal, $8,500 at Negotiation, read from HubSpot deal 3920 on 8 Oct",
        "HubSpot deal 3920",
      ),
      {
        to: ["Leo Park"],
        subject: "Renewal terms",
        body: "Hi Leo,\n\nTerms v3 attached: the same price for two years, with the support upgrade included.\n\nBest, Dana",
      },
    ),
    wireRecord({
      id: "memory:nordics",
      kind: "learned",
      at: ago(13),
      text: "Dana covers the Nordics.",
      detail: "From your chat “Territory”",
      link: { to: "memory", id: null, tab: "learned" },
    }),
    wireRecord({
      id: "rolodex:today:p_priya",
      kind: "learned",
      at: ago(14),
      text: "Learned Priya Shah's title and phone number",
      detail: "In your Rolodex",
      link: { to: "person", id: "p_priya", tab: null },
    }),
    wireRecord({
      id: "run:pipeline",
      kind: "did",
      at: ago(15),
      text: "Pipeline check",
      detail: "Four deals have no next step: Contoso, Litware, Wingtip and Fabrikam.",
      origin: "cron:own-pipeline",
      by: { kind: "routine", name: "Pipeline check" },
      link: { to: "routines", id: null, tab: null },
    }),
    went(
      "litware-booked",
      16,
      "Booked “Litware rollout plan”",
      worth(
        19_200,
        "grow",
        "the Litware rollout",
        "Litware's open deal, $19,200 at Demo, read from HubSpot deal 4480 on 6 Oct",
        "HubSpot deal 4480",
      ),
      {
        to: ["Rosa Lima", "dan@litware.com"],
        subject: "Litware rollout plan",
        body: "Thursday 10:00 to 10:45\n\nA 45-minute walk-through for the ops team. Zoom link inside.",
      },
      { origin: "calendar" },
    ),
    went(
      "fabrikam-nudge",
      17,
      "Emailed Jonas Weber: Berlin pricing",
      worth(
        8_000,
        "grow",
        "Fabrikam Berlin",
        "Fabrikam's open deal, €8,000 at Proposal, read from HubSpot deal 5102 on 7 Oct",
        "HubSpot deal 5102",
        "EUR",
      ),
      {
        to: ["Jonas Weber"],
        subject: "Berlin pricing",
        body: "Hi Jonas,\n\nThe Berlin office's price, as promised: €8,000 a year for 20 seats.\n\nBest, Dana",
      },
      {
        by: { kind: "routine", name: "Pipeline check" },
        link: { to: "routines", id: null, tab: null },
      },
    ),
    went("acme-pilot-intro", 18, "Emailed Priya Shah: The Acme pilot", ACME_PILOT, {
      to: ["Priya Shah"],
      subject: "The Acme pilot",
      body: "Hi Priya,\n\nFollowing Tuesday's call, here's what a 90-day pilot would look like.\n\nBest, Dana",
    }),
    wireRecord({
      id: "brief-yesterday",
      kind: "made",
      at: ago(27),
      text: "Globex wants new terms",
      detail: "Morning brief",
      origin: "document:morning",
      link: { to: "document", id: "brief-yesterday", tab: null },
    }),
    ...answers(),
  ];
}

/** Seeds What Atlas did. */
export function seedTrail(engine: FakeEngine): void {
  engine.trail.records = records();
}
