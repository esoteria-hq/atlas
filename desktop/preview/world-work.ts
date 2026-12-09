// The work behind the preview's Atlas cards, from Dana's routines and from Atlas's own work: each
// kind of card from each (a result, a question, a stuck card with each fix, an approval card a
// routine or Atlas prepared), a saved routine update in its chat, with its about line, its Grow/Save/Answer, an
// estimate, an app item and a file, as the engine lists them (`execution.list`); and the cards
// Dana dismissed, which What Atlas did lists with Bring back.
import type {
  ArtifactView,
  AskedQuestion,
  ExecutionCard,
  TaskView,
} from "../src/contract/generated";
import type { FakeEngine } from "../tests/renderer/fake-engine";
import { card } from "./world-cards";
import { task } from "./world-chats";

const hoursAgo = (hours: number) => Date.now() / 1000 - hours * 3600;

/** Atlas's questions on its own work and Dana's routines, by the task asking. */
export const WORK_QUESTIONS: Record<string, AskedQuestion[]> = {
  "prospect-run": [
    {
      question: "Which region?",
      options: ["North America", "Europe"],
      answer_kind: "choice",
      presentation: "question",
    },
    {
      question: "Which segment?",
      options: ["Enterprise", "Mid-market"],
      answer_kind: "choice",
      presentation: "question",
    },
  ],
  "globex-terms": [
    {
      question: "Marcus asked for the revised terms. Which contract should the reply follow?",
      options: ["2025 MSA", "2023 order form"],
      answer_kind: "choice",
      presentation: "question",
    },
  ],
};

function work(
  engine: FakeEngine,
  id: string,
  card: Partial<ExecutionCard> & Pick<ExecutionCard, "title" | "origin">,
  run: Partial<TaskView> = {},
): ExecutionCard {
  const ran = task(id, `job-${id}`, { instruction: card.title, ...run });
  engine.tasks.set(ran.id, ran);
  const made: ExecutionCard = {
    id,
    routine_id: card.origin.kind === "routine" ? card.origin.id : null,
    scheduled_at: hoursAgo(1),
    task: ran,
    files: [],
    followups: [],
    discussion: [],
    category: "answer",
    disposition: { kind: "active" },
    ...card,
  };
  engine.executions.set(id, made);
  return made;
}

const routine = (id: string, name: string) => ({
  origin: { kind: "routine" as const, id },
  about: { routine: name, item: null },
});

function file(engine: FakeEngine, taskId: string, name: string, text: string): ArtifactView {
  const bytes = new TextEncoder().encode(text);
  const made: ArtifactView = {
    id: `file-${taskId}`,
    task_id: taskId,
    session_id: `job-${taskId}`,
    reply_id: null,
    name,
    kind: "markdown",
    media_type: "text/markdown",
    size: bytes.length,
    digest: `d-${taskId}`,
    created_at: hoursAgo(1),
  };
  engine.publishedFiles.set(made.id, made);
  engine.publishedBytes.set(made.id, bytes);
  return made;
}

/** Dana's routines: a result with its file and the nudge it drafted, a question, a stuck read
 * and an update saved in its chat. */
function fromRoutines(engine: FakeEngine): void {
  pipelineCheck(engine);
  routineAsks(engine);
  savedRoutineUpdate(engine);
}

/** An update the user asked for saves immediately and shows its current Routine card. */
function savedRoutineUpdate(engine: FakeEngine): void {
  engine.seed(
    "s-cold-setup",
    [
      ["rep", "Read Salesforce instead of HubSpot for my Deals gone cold routine."],
      ["atlas", "Saved. Deals gone cold now reads Salesforce each Monday at 9 am."],
    ],
    "Deals gone cold setup",
  );
  engine.routineSavedIn("s-cold-setup", {
    id: "own-gone-cold",
    name: "Deals gone cold",
    instruction:
      "Find the open deals whose people went quiet, from Salesforce instead of HubSpot. " +
      "Bring me the list as this routine's result; finish quietly when none have gone quiet.",
    description:
      "Finds the open deals in Salesforce whose people went quiet. Stays quiet when none have.",
    trigger: { kind: "schedule", cron: "0 9 * * 1" },
    timezone: "Asia/Kolkata",
    enabled: true,
    next_at: Date.now() / 1000 + 4 * 86400,
    runs: [],
    skipped: [],
  });
}

/** The pipeline check's result, with its file and the nudge to Litware it drafted. */
function pipelineCheck(engine: FakeEngine): void {
  const deals = file(
    engine,
    "monday-run",
    "No next step.md",
    "# Deals with no next step\n\n- Contoso\n- Litware\n- Wingtip\n- Fabrikam\n",
  );
  work(engine, "monday-run", {
    ...routine("own-pipeline", "Pipeline check"),
    title: "Four deals have no next step",
    communication:
      "Contoso, Litware, Wingtip and Fabrikam have no next step booked. I drafted a nudge for " +
      "Litware; it waits for your yes.",
    category: "grow",
    category_reason: "Each deal without a next step is pipeline at risk.",
    evidence: [
      "Contoso's last meeting was 19 days ago, with nothing booked since.",
      "Fabrikam's pilot ends Friday.",
    ],
    files: [deals],
    prepared_files: [deals.id],
    scheduled_at: hoursAgo(2),
  });
  prepared(
    engine,
    card("c-litware-nudge", "job-monday-run", 100, {
      kind: "email.send",
      execution_id: "monday-run",
      summary: "Email to dan@litware.com: Litware rollout: a next step",
      heading: "Ask Dan for a date to plan Litware's rollout",
      category: "grow",
      category_reason: "Litware's rollout is $19,200 in Grow.",
      body: {
        kind: "email.send",
        email: {
          to: ["dan@litware.com"],
          cc: [],
          bcc: [],
          subject: "Litware rollout: a next step",
          body:
            "Hi Dan,\n\nNow that the pilot has wrapped, could we find 30 minutes next week to plan " +
            "the rollout?\n\nBest,\nDana",
          thread_id: null,
        },
      },
    }),
  );
}

/** What Dana's routines need of her: a question, a stuck read and a one-time code. */
function routineAsks(engine: FakeEngine): void {
  work(
    engine,
    "prospect-run",
    { ...routine("own-cold", "Weekly prospects"), title: "Weekly prospects", needs_you: true },
    { status: "waiting", wait_reason: "answer", result: "Choose where to look." },
  );
  work(
    engine,
    "pipeline-read",
    {
      ...routine("own-read", "Weekly pipeline read"),
      title: "The pipeline read is stuck",
      needs_you: true,
      stuck: {
        fix: "try_again",
        reason:
          "HubSpot timed out three times reading this week's deals, so the read stopped halfway. " +
          "Try again reads them now.",
      },
      category: "grow",
      category_reason: "The read finds the deals that need a push this week.",
    },
    { status: "waiting", wait_reason: "try-again" },
  );
  work(
    engine,
    "litware-portal",
    {
      ...routine("own-portal", "Litware order forms"),
      title: "Litware's portal wants a one-time code",
      needs_you: true,
      stuck: {
        fix: "take_over",
        reason:
          "Litware's supplier portal sent a one-time code to your phone, which Atlas can't read. " +
          "Take over, enter it, then hand the computer back and Atlas downloads the order forms.",
      },
      category: "grow",
      category_reason: "The order forms start Litware's rollout.",
    },
    { status: "waiting", wait_reason: "blocked" },
  );
}

/** Atlas's own work: a Linear blocker, a hiring signal it put a figure on, a reply it drafted,
 * a question on a thread, a connection that stopped and a sign-in. */
function fromAtlas(engine: FakeEngine): void {
  atlasResults(engine);
  atlasAsks(engine);
}

/** What Atlas's own work found: a Linear blocker, a hiring signal with its estimate, and a reply
 * to Priya it drafted. */
function atlasResults(engine: FakeEngine): void {
  work(engine, "eng-412", {
    origin: { kind: "event", id: "linear-eng-412" },
    about: {
      routine: null,
      item: {
        app: "Linear",
        title: "ENG-412 · API key for staging",
        state: "Blocked",
        people: ["Sam Lee"],
        link: "https://linear.app/northwind/issue/ENG-412",
        ref: "ENG-412",
      },
    },
    title: "Acme's staging is blocked on an API key from you",
    communication:
      "Sam marked ENG-412 blocked: the Acme staging setup waits on a staging API key, and the " +
      "pilot can't start without it.",
    category: "save",
    category_reason: "The Acme pilot starts when staging works.",
    evidence: ["Sam Lee moved ENG-412 to Blocked at 9:14 am."],
    scheduled_at: hoursAgo(0.5),
  });
  work(engine, "wingtip-hiring", {
    origin: { kind: "check", id: "wingtip" },
    title: "Wingtip is hiring 40 sales reps",
    communication:
      "Wingtip posted 40 sales roles this week. Rosa Lima leads the team that would use Northwind.",
    category: "grow",
    category_reason: "A team that size buys seats.",
    estimate: {
      amount_cents: 4_000_000,
      currency: "USD",
      basis: "Wingtip's 40-seat plan",
      how: "40 seats × $1,000 a seat a year",
      source: "Wingtip's careers page, 40 sales roles posted this week",
    },
    scheduled_at: hoursAgo(3),
  });
  work(engine, "priya-staging", {
    origin: { kind: "event", id: "gmail-priya" },
    about: {
      routine: null,
      item: {
        app: "Gmail",
        title: "Acme staging: when can we start?",
        state: null,
        people: ["Priya Shah"],
        link: "https://mail.google.com/mail/u/0/#inbox/t-acme-staging",
      },
    },
    title: "Priya asked when the Acme pilot can start",
    communication: "Priya asked when staging is ready; a reply saying Thursday waits for your yes.",
    category: "grow",
    category_reason: "The Acme pilot is $12,000 in Grow.",
    scheduled_at: hoursAgo(4),
  });
  prepared(
    engine,
    card("c-priya-staging", "job-priya-staging", 240, {
      kind: "email.send",
      execution_id: "priya-staging",
      summary: "Email to priya@acme.com: Re: Acme staging: when can we start?",
      heading: "Tell Priya staging is ready Thursday",
      category: "grow",
      category_reason: "The Acme pilot is $12,000 in Grow.",
      body: {
        kind: "email.send",
        email: {
          to: ["priya@acme.com"],
          cc: [],
          bcc: [],
          subject: "Re: Acme staging: when can we start?",
          body: "Hi Priya,\n\nStaging will be ready Thursday; the pilot can start then.\n\nBest,\nDana",
          thread_id: "t-acme-staging",
        },
      },
    }),
  );
}

/** What Atlas's own work needs of Dana: a question on a thread, a connection that stopped and a
 * sign-in. */
function atlasAsks(engine: FakeEngine): void {
  work(
    engine,
    "globex-terms",
    {
      origin: { kind: "event", id: "gmail-globex-2" },
      about: {
        routine: null,
        item: {
          app: "Gmail",
          title: "Re: Globex renewal",
          state: null,
          people: ["Marcus Chen"],
          link: "https://mail.google.com/mail/u/0/#inbox/t-globex-2",
        },
      },
      title: "Which contract for Globex",
      needs_you: true,
    },
    { status: "waiting", wait_reason: "answer" },
  );
  work(
    engine,
    "lost-hubspot",
    {
      origin: { kind: "connection", id: "hubspot-1" },
      // The engine names a connection's app on its card (card_about.py).
      about: {
        routine: null,
        item: { app: "HubSpot", title: "HubSpot", state: null, people: [], link: null },
      },
      title: "HubSpot stopped letting Atlas in",
      needs_you: true,
      stuck: {
        fix: "connect",
        reason:
          "HubSpot no longer accepts Atlas's sign-in, so Atlas can't read deals or log activity " +
          "there. Connect it again and Atlas carries on with what it held.",
        connector: "hubspot",
      },
    },
    { status: "waiting", wait_reason: "connect" },
  );
  work(
    engine,
    "portal-sign-in",
    {
      origin: { kind: "event", id: "acme-portal" },
      title: "Acme's partner portal wants you to sign in",
      needs_you: true,
      category: "grow",
      category_reason: "The portal holds Acme's pilot order form.",
    },
    { status: "waiting", wait_reason: "sign-in" },
  );
}

/** An approval card Atlas's own work or a routine prepared, waiting with the rest. */
function prepared(engine: FakeEngine, made: ReturnType<typeof card>): void {
  engine.cards.set(made.id, made);
}

/** This morning's brief: a result card carrying the brief (the sample "brief-today"). */
function morningBrief(engine: FakeEngine): void {
  work(
    engine,
    "brief-morning",
    {
      origin: { kind: "routine", id: "brief:morning" },
      routine_id: "brief:morning",
      title: "Morning brief",
      scheduled_at: hoursAgo(2),
    },
    { result: "# Two renewals need you before noon\n\n**Call Priya** before 2 pm." },
  );
}

/** What Dana dismissed: a result (gone with the reply its work drafted) and an approval card of
 * its own, each with Bring back on What Atlas did. */
function dismissed(engine: FakeEngine): void {
  work(engine, "fabrikam-early", {
    origin: { kind: "check", id: "fabrikam" },
    title: "Fabrikam might renew early",
    communication: "Fabrikam's usage doubled this quarter; Nina may want to renew before May.",
    category: "save",
    category_reason: "An early renewal locks in this year's price.",
    disposition: { kind: "dismissed" },
    scheduled_at: hoursAgo(26),
  });
  const own = card("c-dismissed", "s-wins", 30 * 60, {
    kind: "email.send",
    summary: "Email to sam@globex.com: Pricing sheet",
    heading: "Send Sam the pricing sheet",
    status: "dismissed",
    body: {
      kind: "email.send",
      email: {
        to: ["sam@globex.com"],
        cc: [],
        bcc: [],
        subject: "Pricing sheet",
        body: "Hi Sam,\n\nHere is the pricing sheet we discussed.\n\nDana",
        thread_id: null,
      },
    },
  });
  engine.cards.set(own.id, own);
  engine.attention.dismissed = [
    {
      card: "atlas",
      id: "fabrikam-early",
      heading: "Fabrikam might renew early",
      dismissed_at: hoursAgo(20),
    },
    {
      card: "approval",
      id: own.id,
      heading: "Send Sam the pricing sheet",
      dismissed_at: hoursAgo(22),
    },
  ];
}

/** Seeds the work behind every Atlas card the preview shows. */
export function seedWork(engine: FakeEngine): void {
  morningBrief(engine);
  fromRoutines(engine);
  fromAtlas(engine);
  dismissed(engine);
}
