// The preview's chats: the ones behind the waiting cards, a territory research run as a durable task
// (its steps, subagents, to-dos and the files it made, one on the rep's Mac), a renewal draft where
// Atlas asks the rep a question, a portal reached on the cloud computer, a chat whose cards were
// decided (sent, opening in Slack and Gmail; failed with why; set aside until the morning), one
// where Atlas asks to connect Salesforce (its Connect card), and one that handed the site's login
// bug to coding jobs (a coding job card of every state, and the group card of several jobs).
import type {
  ArtifactView,
  HistoryPart,
  HistoryToolStep,
  MessageRole,
  TaskView,
} from "../src/contract/generated";
import type { FakeComputer } from "../tests/renderer/fake-grants";
import type { FakeEngine } from "../tests/renderer/fake-engine";
import { nextMorning } from "../tests/renderer/fake-card-attention";
import { card, WAITING } from "./world-cards";

const now = () => Date.now() / 1000;

export function task(id: string, session: string, fields: Partial<TaskView>): TaskView {
  return {
    steps: [],
    id,
    session_id: session,
    instruction: "",
    parent_id: null,
    status: "completed",
    wait_reason: null,
    result: "",
    stop_requested: false,
    iterations: 1,
    spent_usd: 0.12,
    created_at: now() - 3600,
    updated_at: now() - 600,
    ...fields,
  };
}

/** A finished step with the engine's words for it (`did`) and how it went. */
const step = (
  id: string,
  name: string,
  did: string,
  summary: string,
  ok = true,
): HistoryToolStep => ({
  kind: "tool",
  tool_call_id: id,
  name,
  arguments: {},
  doing: did,
  did,
  ok,
  summary,
});

/** Atlas's reply: its steps and cards, then its words. */
const replied = (text: string, ...before: HistoryPart[]): [MessageRole, string, HistoryPart[]] => [
  "atlas",
  text,
  [...before, { kind: "text", text }],
];

/** The files the territory research made, as the engine keeps them. */
function publishFiles(engine: FakeEngine): void {
  const file = (fields: Partial<ArtifactView> & Pick<ArtifactView, "id" | "name">) => ({
    task_id: "research",
    session_id: "s-research",
    reply_id: null,
    kind: "markdown" as const,
    media_type: "text/markdown",
    size: 0,
    digest: `d-${fields.id}`,
    created_at: now() - 900,
    source_path: `work/${fields.name}`,
    ...fields,
  });
  const notes =
    "# Q4 territory\n\n## Where to start\n\n- **Litware**: renewal in 60 days, no champion since " +
    "Tom left.\n- **Wingtip**: rebuilding reporting; Rosa asked for numbers.\n- **Acme**: pilot " +
    "in Contract Sent, security review Thursday.\n";
  const table = [
    ["Account", "Owner", "Open deal", "Stage", "Next step"],
    ["Acme", "Priya Shah", "$12,000", "Contract sent", "Security review Thu"],
    ["Contoso", "Elena Novak", "$14,000", "Proposal", "Q1 numbers"],
    ["Litware", "Tom Berg", "$31,000", "Renewal", "Find a champion"],
    ["Wingtip", "Rosa Lima", "", "Discovery", "Intro call"],
  ];
  const published: [ArtifactView, Uint8Array][] = [
    [
      file({ id: "f-notes", name: "Q4 territory notes.md", size: notes.length }),
      new TextEncoder().encode(notes),
    ],
    [
      file({
        id: "f-table",
        name: "Q4 territory.xlsx",
        kind: "office",
        media_type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        size: 18_400,
      }),
      new Uint8Array(18_400),
    ],
  ];
  for (const [view, bytes] of published) {
    engine.publishedFiles.set(view.id, view);
    engine.publishedBytes.set(view.id, bytes);
  }
  engine.publishedSheets.set("f-table", [{ name: "Accounts", rows: table, truncated: false }]);
}

/** The territory research: a durable task with steps and to-dos, two subagents (one asking the
 * rep), and the files it made, one of them on the rep's Mac. */
function research(engine: FakeEngine, computer: FakeComputer): void {
  const deck = "~/Work/Clients/Acme deck.pptx";
  computer.macFiles.set(deck, {
    path: deck,
    name: "Acme deck.pptx",
    folder: "~/Work/Clients",
    kind: "presentation",
    size: 4_200_000,
  });
  publishFiles(engine);
  engine.seed(
    "s-research",
    [
      ["rep", "Research my Q4 territory and tell me where to start. Use the Acme deck on my Mac."],
      replied(
        "Here's where I'd start: Litware's renewal is closest and has no champion since Tom " +
          "left. I'm still sizing Wingtip.\n\nMEDIA:work/Q4 territory.xlsx\n" +
          "MEDIA:work/Q4 territory notes.md\nMEDIA:~/Work/Clients/Acme deck.pptx",
        step(
          "r1",
          "rolodex_find",
          "Looked them up in your Rolodex",
          "Read 4 accounts in your Rolodex",
        ),
        step("r2", "web_search", "Searched the web", "Searched the web for Litware's news"),
        step(
          "r3",
          "Task",
          "Handed part of this to another Atlas",
          "Asked two subagents to dig into Litware and Wingtip",
        ),
      ),
    ],
    "Q4 territory research",
  );
  engine.tasks.set(
    "research",
    task("research", "s-research", {
      instruction: "Research my Q4 territory and tell me where to start",
      status: "waiting",
      wait_reason: "children",
      iterations: 6,
      steps: [
        {
          call_id: "r1",
          name: "rolodex_find",
          doing: "Looking them up in your Rolodex",
          did: "Looked them up in your Rolodex",
          status: "completed",
          summary: "Read 4 accounts",
        },
        {
          call_id: "r2",
          name: "web_search",
          doing: "Searching the web for “Litware”",
          did: "Searched the web for “Litware”",
          status: "completed",
          summary: "Litware's news",
        },
        {
          call_id: "r3",
          name: "Task",
          doing: "Handing part of this to another Atlas",
          did: "Handed part of this to another Atlas",
          status: "started",
          summary: "",
        },
      ],
      todos: {
        offset: 0,
        revision: 3,
        total: 4,
        counts: { completed: 2, in_progress: 1, pending: 1 },
        next_offset: null,
        items: [
          { id: "t1", text: "Read every account in the territory", status: "completed" },
          { id: "t2", text: "Find what changed at each this quarter", status: "completed" },
          { id: "t3", text: "Size Wingtip's reporting team", status: "in_progress" },
          { id: "t4", text: "Rank where to start, with why", status: "pending" },
        ],
      },
    }),
  );
  researchHelpers(engine);
}

/** The research's two subagents: one done, one asking the rep. */
function researchHelpers(engine: FakeEngine): void {
  engine.tasks.set(
    "research-litware",
    task("research-litware", "s-research-litware", {
      instruction: "Read Litware's filings and news",
      parent_id: "research",
      result: "Litware's CFO left in August; the renewal is in 60 days.",
    }),
  );
  engine.tasks.set(
    "research-wingtip",
    task("research-wingtip", "s-research-wingtip", {
      instruction: "Size Wingtip's reporting team",
      parent_id: "research",
      status: "waiting",
      wait_reason: "answer",
    }),
  );
}

/** A renewal draft that waits on the rep's answer to Atlas's own question. */
function renewal(engine: FakeEngine): void {
  engine.seed(
    "s-renewal",
    [
      ["rep", "Draft the Litware renewal"],
      ["atlas", "Before I draft it: which contract should it follow?"],
    ],
    "Litware renewal draft",
  );
  engine.tasks.set(
    "renewal",
    task("renewal", "s-renewal", {
      instruction: "Draft the Litware renewal",
      status: "waiting",
      wait_reason: "answer",
    }),
  );
}

/** A portal Atlas used the cloud computer for, and the chat whose cards were decided. */
function portalAndDecided(engine: FakeEngine): void {
  engine.seed(
    "s-portal",
    [
      ["rep", "Download Acme's signed order form from their partner portal"],
      replied(
        "I signed in to the portal with your saved account and downloaded the order form.",
        step("p1", "browser_navigate", "Opened a web page", "Opened portal.acme-example.com"),
        step("p2", "browser_click", "Clicked on the page", "Pressed Order forms"),
        step("p3", "browser_click", "Clicked on the page", "Downloaded Acme order form.pdf"),
      ),
    ],
    "Acme partner portal",
  );
  engine.seed(
    "s-wins",
    [
      ["rep", "Tell #wins about Globex, and ask Tom about Litware's renewal timing"],
      replied(
        "Posted to #wins and thanked Marcus. The email to Tom didn't go: his address bounced.",
        ...sentAndFailed(),
        ...thankedAndAside(),
      ),
    ],
    "Globex win and Litware",
  );
}

/** The decided chat's first two cards: a Slack message that went and an email that bounced. */
function sentAndFailed(): HistoryPart[] {
  return [
    step(
      "d1",
      "DraftExternalMessage",
      "Drafted a Slack message to #wins",
      "Proposed a message to #wins",
    ),
    {
      kind: "approval",
      card: card("c-sent", "s-wins", 26 * 60, {
        kind: "slack.send",
        summary: "Slack to #wins: Globex renewed",
        status: "sent",
        lifecycle: {
          status: "sent",
          link: "https://northwind.slack.com/archives/C0WINS/p1791558000",
          link_app: "Slack",
        },
        body: {
          kind: "slack.send",
          slack: {
            workspace: "Northwind",
            workspace_address: "northwind.slack.com",
            destination: {
              channel_id: "C0WINS",
              label: "#wins",
              kind: "channel",
              shared: false,
              members: 31,
            },
            thread: null,
            text: "Globex renewed for 120 seats. Thanks @Sam Okafor for the pricing help.",
            markup: "Globex renewed for 120 seats. Thanks <@U0SAM> for the pricing help.",
            warnings: [],
          },
        },
      }),
    },
    step(
      "d2",
      "DraftExternalMessage",
      "Drafted an email to tom@litware.com",
      "Proposed an email to tom@litware.com",
    ),
    {
      kind: "approval",
      card: card("c-failed", "s-wins", 25 * 60, {
        kind: "email.send",
        summary: "Email to tom@litware.com: Renewal timing",
        status: "failed",
        lifecycle: {
          status: "failed",
          problem: "Gmail said the address doesn't exist any more.",
        },
        body: {
          kind: "email.send",
          email: {
            to: ["tom@litware.com"],
            cc: [],
            bcc: [],
            subject: "Renewal timing",
            body: "Hi Tom,\n\nCould we find 20 minutes before the renewal?\n\nDana",
            thread_id: null,
          },
        },
      }),
    },
  ];
}

/** The decided chat's last two cards: a thank-you that went and a recap set aside. */
function thankedAndAside(): HistoryPart[] {
  return [
    step(
      "d3",
      "DraftExternalMessage",
      "Drafted an email to marcus@globex.com",
      "Proposed a thank-you",
    ),
    {
      kind: "approval",
      card: card("c-thanks", "s-wins", 24 * 60, {
        kind: "email.send",
        summary: "Email to marcus@globex.com: Thank you",
        heading: "Thank Marcus for the renewal",
        status: "sent",
        lifecycle: {
          status: "sent",
          link: "https://mail.google.com/mail/u/0/#all/t-globex-thanks",
          link_app: "Gmail",
        },
        body: {
          kind: "email.send",
          email: {
            to: ["marcus@globex.com"],
            cc: [],
            bcc: [],
            subject: "Thank you",
            body: "Hi Marcus,\n\nThank you for renewing; here's to the next 120 seats.\n\nDana",
            thread_id: null,
          },
        },
      }),
    },
    step(
      "d4",
      "DraftExternalMessage",
      "Drafted an email to raj@acme.com",
      "Proposed a pilot recap",
    ),
    {
      kind: "approval",
      card: card("c-aside", "s-wins", 23 * 60, {
        kind: "email.send",
        summary: "Email to raj@acme.com: Pilot recap",
        heading: "Send Raj the pilot recap",
        lifecycle: { status: "pending", set_aside_until: nextMorning() },
        body: {
          kind: "email.send",
          email: {
            to: ["raj@acme.com"],
            cc: [],
            bcc: [],
            subject: "Pilot recap",
            body: "Hi Raj,\n\nHere's where the pilot stands after week two.\n\nDana",
            thread_id: null,
          },
        },
      }),
    },
  ];
}

/** The chats behind the waiting cards. */
function behindTheCards(engine: FakeEngine): void {
  const chats: [string, string, string, string][] = [
    [
      "s-expenses",
      "Expenses and the SaaStr ticket",
      "Memo the Nobu dinner, and get me a SaaStr ticket",
      "Both are ready for your yes.",
    ],
    [
      "s-prospects",
      "Sustainability heads list",
      "Find sustainability heads and start a sequence",
      "The list is ready; getting emails costs credits, so it waits for you.",
    ],
    [
      "s-wingtip",
      "Reach Rosa at Wingtip",
      "Send Rosa an InMail",
      "Drafted the InMail on LinkedIn; it waits for your yes.",
    ],
    [
      "s-acme",
      "Acme pilot next steps",
      "Update the Acme pilot after today's call",
      "Drafted the HubSpot change, a note and a text to the deal group.",
    ],
    [
      "s-pipeline",
      "Acme update for #deals",
      "Post an Acme update in #deals and file the SSO ask",
      "Drafted for #deals and a Linear issue; both wait for your yes.",
    ],
    [
      "s-fabrikam",
      "Fabrikam pilot nudge",
      "Nudge Fabrikam before the pilot ends",
      "Drafted a note to Nina offering the order form. It waits for your yes.",
    ],
    [
      "s-contoso",
      "Contoso Q1 call",
      "Set up a call with Elena about Contoso's Q1 expansion",
      "I found a free half hour and drafted the invite, and the numbers to share.",
    ],
    [
      "s-globex",
      "Globex renewal terms",
      "Marcus wants better terms on the Globex renewal. Draft a reply.",
      "Drafted the revised terms: 120 seats at $187.50 after 10% off. It waits for your yes.",
    ],
  ];
  for (const [id, title, asked, said] of chats)
    engine.seed(
      id,
      [
        ["rep", asked],
        replied(
          said,
          ...WAITING.filter((each) => each.session_id === id).map((each): HistoryPart => ({
            kind: "approval",
            card: structuredClone(each),
          })),
        ),
      ],
      title,
    );
}

/** A chat where Atlas can't go on without Salesforce: its Connect card waits under the step. */
function askedToConnect(engine: FakeEngine): void {
  const why = "I need Salesforce to read Contoso's open opportunities and their stages.";
  engine.seed(
    "s-contoso-opps",
    [
      ["rep", "Where do Contoso's opportunities stand?"],
      replied(
        "I need Salesforce for that: Contoso's opportunities live there.",
        step(
          "k1",
          "AskToConnect",
          "Asking you to connect Salesforce",
          "Asked to connect Salesforce",
        ),
      ),
    ],
    "Contoso opportunities",
  );
  engine.fixes.connectCards.push({
    id: "connect-salesforce",
    session_id: "s-contoso-opps",
    tool_call_id: "k1",
    connector: "salesforce",
    name: "Salesforce",
    why,
    state: "waiting",
    asked_at: now() - 600,
    category: "answer",
    category_reason: "",
  });
}

/** A message of Atlas's that lists coding jobs, whose cards show under its words. */
const showsJobs = (
  callId: string,
  content: string,
  jobs: string[],
): [MessageRole, string, HistoryPart[]] => [
  "atlas",
  content,
  [
    {
      kind: "message",
      tool_call_id: callId,
      type: "text",
      content,
      images: [],
      attachment: null,
      voice_memo: false,
      coding_jobs: jobs,
    },
  ],
];

/** The picture the cookie-test job saved: one of D's plain demo screens (preview/demo-sites/), read
 * when the preview loads, in place of the bar chart that read as our cobalt on something that is
 * not money (Fable's look at the Coding build). */
const JOB_PICTURE = "/preview/demo-sites/status-page.png";

/** A chat that handed the site's login bug to coding jobs, a card of every state: one working, one
 * done with its pull request open, its change counts, a chart tile and a file chip, and three
 * approaches started at once as one card of rows (starting, working, failed), then where earlier
 * jobs ended (stopped, outcome unknown, done with its pull request merged). */
function handedToCodingJobs(engine: FakeEngine): void {
  engine.seed(
    "s-login-loop",
    [
      ["rep", "Our site's login loops back to itself. Can you get it fixed?"],
      showsJobs("c1", "I've handed the login loop to Atlas's coding agent.", ["job-login-loop"]),
      ["rep", "Add a test for the session cookie too, and chart how long logins take."],
      showsJobs("c2", "The cookie test is in, with a chart of login times.", ["job-cookie-test"]),
      ["rep", "Try the three fixes we talked about, side by side."],
      showsJobs("c3", "I started one job for each fix.", [
        "job-fix-redirect",
        "job-fix-cookie",
        "job-fix-cache",
      ]),
      ["rep", "What happened to last week's jobs?"],
      showsJobs("c4", "Here's how last week's three ended.", [
        "job-old-stopped",
        "job-old-unknown",
        "job-old-merged",
      ]),
    ],
    "Login redirect loop",
  );
  const chart = {
    id: "f-login-chart",
    name: "login-times.png",
    task_id: "login",
    session_id: "s-login-loop",
    reply_id: null,
    kind: "image",
    media_type: "image/png",
    size: 70_660,
    digest: "d-login-chart",
    created_at: now() - 300,
    source_path: "~/coding-jobs/job-cookie-test/atlas-artifacts/login-times.png",
  } as const;
  engine.publishedFiles.set(chart.id, chart);
  void fetch(JOB_PICTURE)
    .then((answer) => answer.arrayBuffer())
    .then((bytes) => engine.publishedBytes.set(chart.id, new Uint8Array(bytes)))
    // Outside a page (the tests seed this world in Node) there is nowhere to read it from; the file
    // keeps no bytes and its tile gives way to its cover, as any unread picture does.
    .catch(() => undefined);
  const job = {
    session_id: "s-login-loop",
    agent: "Atlas's coding agent",
    where: "cloud_computer",
    project: "northwind/site",
    started_at: now() - 900,
  } as const;
  const pr = (number: number, state: "open" | "merged") => ({
    url: `https://github.com/northwind/site/pull/${number}`,
    state,
  });
  engine.codingJobs.cards.push(
    {
      ...job,
      id: "job-login-loop",
      title: "Fix the login redirect loop",
      state: "working",
      changes: { added: 18, removed: 4, files: 3 },
    },
    {
      ...job,
      id: "job-cookie-test",
      title: "Add a test for the session cookie",
      state: "done",
      changes: { added: 64, removed: 2, files: 4 },
      pull_request: pr(42, "open"),
      artifacts: [
        {
          name: "login-times.png",
          kind: "image",
          bytes: 192,
          path: chart.source_path,
          file_id: chart.id,
        },
        {
          name: "login-times.csv",
          kind: "file",
          bytes: 2_310,
          path: "~/coding-jobs/job-cookie-test/atlas-artifacts/login-times.csv",
          file_id: null,
        },
      ],
    },
    { ...job, id: "job-fix-redirect", title: "Fix: redirect after login", state: "starting" },
    {
      ...job,
      id: "job-fix-cookie",
      title: "Fix: cookie domain",
      state: "working",
      branch: "fix/cookie-domain",
    },
    { ...job, id: "job-fix-cache", title: "Fix: cached login page", state: "failed" },
    { ...job, id: "job-old-stopped", title: "Upgrade the auth library", state: "stopped" },
    { ...job, id: "job-old-unknown", title: "Profile the login page", state: "unknown" },
    {
      ...job,
      id: "job-old-merged",
      title: "Rate-limit failed logins",
      state: "done",
      pull_request: pr(37, "merged"),
    },
  );
  engine.codingJobs.said("job-login-loop", {
    role: "user",
    text: "The login page loops back to itself after a correct password. Find the cause and fix it.",
  });
  engine.codingJobs.said("job-login-loop", {
    role: "assistant",
    text: "The redirect after sign-in points back at /login when the session cookie is missing.",
    steps: [
      { tool: "read", status: "completed", title: "src/auth/redirect.ts" },
      { tool: "bash", status: "completed", title: "npm test -- auth" },
      { tool: "edit", status: "running", title: "src/auth/redirect.ts" },
    ],
  });
}

export function seedChats(engine: FakeEngine, computer: FakeComputer): void {
  askedToConnect(engine);
  handedToCodingJobs(engine);
  portalAndDecided(engine);
  renewal(engine);
  behindTheCards(engine);
  // Seeded last, so it is the most recent chat in the rail.
  research(engine, computer);
}
