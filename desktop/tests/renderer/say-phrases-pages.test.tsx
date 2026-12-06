// Say phrases said over Atlas's window on the pages past the Rolodex and a person's
// (docs/adr/2026-10-14-inside-atlas-compose-works-the-page.md): a company, Routines, Connectors,
// a page's ask and a meeting's transcript. Each phrase said does what clicking it
// does: a Routines switch after a 5-second Undo where it shows, everything else at once. A quoted
// phrase with no click of its own is not a phrase: said, it is left to what comes after.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { WriteUpParts } from "../../src/contract/generated";
import type { AskChip, PageAnswer, PageRef } from "../../src/renderer/api/page-ask";
import type { Routine } from "../../src/renderer/api/routines";
import { atlasWork } from "./fake-atlas-work";
import { PRICING_DRAFT } from "./fake-execution-reviews";
import { connector, FakeConnectors, SHELVES } from "./fake-connectors";
import { type FakeDocument, FakeDocuments } from "./fake-documents";
import { FakeEngine } from "./fake-engine";
import { FakeRoutines } from "./fake-routines";
import { openMainWindow, railTo, searchTo, statuses } from "./open-main-window";
import { NOW } from "./people-fixtures";
import { entryOf, pageOf } from "./fake-rolodex-pages";
import { WEEK } from "./rolodex-week";

/** Five seconds and a little: a spoken change's Undo running out. */
const undoRunsOut = () => act(() => vi.advanceTimersByTimeAsync(5_100));

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

/** Priya's page, from the Rolodex, as the rep opens it. */
async function openPriya(engine: FakeEngine) {
  const page = await openMainWindow({ engine });
  await railTo(page.user, "Rolodex");
  await page.user.click(
    within(await screen.findByRole("tabpanel")).getByRole("button", { name: /^Priya Shah/ }),
  );
  await screen.findByRole("heading", { level: 1, name: "Priya Shah" });
  return page;
}

/** Acme's page, opened from the company under Priya's name. */
async function openAcme(engine: FakeEngine) {
  const page = await openPriya(engine);
  await page.user.click(screen.getByRole("button", { name: "Acme" }));
  return page;
}

/** The week's people as their pages, Priya's naming Acme's page as her company. */
function weekEngine() {
  const engine = new FakeEngine();
  engine.rolodexPages.fromRows(WEEK);
  const priya = engine.rolodexPages.pages.get("people/priya-shah.md");
  if (priya) priya.entry.company = ACME_PAGE;
  return engine;
}

const ACME_PAGE = "companies/acme.md";

describe("the doors Home prints under its ask box", () => {
  /** Home's say line under the ask box: the key, then the doors, each a click; none when absent. */
  const box = () =>
    screen.getByRole("textbox", { name: "Ask Atlas" }).closest("form") as HTMLElement;
  const doors = () => {
    const line = box().nextElementSibling;
    return line?.tagName === "P" && /and say/.test(line.textContent ?? "")
      ? within(line as HTMLElement)
          .getAllByRole("button")
          .map((door) => door.textContent)
      : [];
  };
  /** The ask box's own Compose key at rest ("Hold ⌥ Space" inside the box). */
  const restHint = () => box().querySelector("[title$='and say it']");

  // R41, bar 3.1: one invitation. While something stops Atlas the lit card's words or "Show me"
  // are it, so no door line is drawn; a question said is still asked (ESO-159).
  it("with something stopping Atlas: no door line, no keycaps in the box, and a question still asked", async () => {
    const engine = new FakeEngine();
    atlasWork(
      engine,
      "paused-work",
      {
        title: "Main still red",
        needs_you: true,
        stuck_reason: "Atlas couldn't read why main is failing.",
        stuck_fix: "try_again",
      },
      { status: "waiting", wait_reason: "try-again" },
    );
    const { say } = await openMainWindow({ engine });
    await screen.findByText("Atlas is stopped on 1 thing.");
    expect(doors()).toEqual([]);
    // The lit card's words print the keycaps; the box prints none of its own.
    expect(restHint()).toBeNull();

    expect(await say("What needs me?")).toEqual({ kind: "sent", to: "new-chat" });
    expect((await engine.nextRun()).prompt).toBe("What needs me?");
  });

  it("with only yeses waiting: one door, the box's keycaps not printed twice", async () => {
    const engine = new FakeEngine();
    engine.cards.set(PRICING_DRAFT.id, structuredClone(PRICING_DRAFT));
    await openMainWindow({ engine });
    await waitFor(() => expect(doors()).toEqual(["“What did you do today?”"]));
    expect(restHint()).toBeNull();
  });

  it("“What did you do today?” clicked asks Atlas in a new chat, never opening What Atlas did", async () => {
    const engine = new FakeEngine();
    const { user } = await openMainWindow({ engine });
    await waitFor(() => expect(doors()).toEqual(["“What did you do today?”"]));
    await user.click(screen.getByRole("button", { name: "“What did you do today?”" }));

    expect((await engine.nextRun()).prompt).toBe("What did you do today?");
    expect(screen.queryByRole("heading", { level: 1, name: "What Atlas did" })).toBeNull();
  });

  it("“What did you do today?” said asks Atlas once, in a new chat", async () => {
    const engine = new FakeEngine();
    const { say } = await openMainWindow({ engine });
    await waitFor(() => expect(doors()).toEqual(["“What did you do today?”"]));

    expect((await say("What did you do today?")).kind).toBe("acted");
    expect((await engine.nextRun()).prompt).toBe("What did you do today?");
    expect(engine.calls.filter((method) => method === "prompt.submit")).toHaveLength(1);
    expect(screen.queryByRole("heading", { level: 1, name: "What Atlas did" })).toBeNull();
  });
});

describe("a phrase said on a company's page", () => {
  it("“Back to Rolodex” leaves a company Atlas has no page for at once", async () => {
    const { say } = await openAcme(weekEngine());
    await screen.findByRole("heading", { level: 1, name: "Not in your Rolodex" });

    expect(await say("back to Rolodex")).toMatchObject({
      kind: "acted",
      notice: "Going back to your Rolodex.",
      short: "Going back.",
    });
    expect(await screen.findByRole("heading", { level: 1, name: "Rolodex" })).toBeInTheDocument();
  });

  it("“Try again” reads a company that didn't load, at once", async () => {
    const engine = weekEngine();
    engine.rolodexPages.add(pageOf(entryOf({ path: ACME_PAGE, name: "Acme" })));
    const page = await openPriya(engine);
    engine.rolodexPages.failing = true;
    await page.user.click(screen.getByRole("button", { name: "Acme" }));
    await screen.findByText(/^Atlas can't reach this page right now/);

    engine.rolodexPages.failing = false;
    expect(await page.say("Try again.")).toMatchObject({ kind: "acted", notice: "Trying again." });
    expect(await screen.findByRole("heading", { level: 1, name: "Acme" })).toBeInTheDocument();
  });
});

const routine = (over: Partial<Routine> & Pick<Routine, "id" | "name">): Routine => ({
  does: `${over.name}.`,
  cadence: "every morning",
  builtIn: false,
  on: true,
  next: null,
  running: false,
  hasRuns: true,
  runs: [],
  ...over,
});
const MARKET = routine({ id: "own-market", name: "Monday market read" });
const COLD = routine({ id: "own-cold", name: "Deals gone cold", on: false });
const BRIEF = routine({ id: "brief", name: "Morning brief", builtIn: true });
const REPLIES = routine({ id: "replies", name: "Inbox replies", builtIn: true });

async function openRoutines(routines: FakeRoutines) {
  const engine = new FakeEngine();
  const page = await openMainWindow({ engine, sources: routines.sources });
  await railTo(page.user, "Routines");
  await screen.findByRole("heading", { level: 1, name: "Routines" });
  return { ...page, engine };
}

describe("a phrase said on Routines", () => {
  it("“Turn on Deals gone cold” waits out its Undo where the phrase shows, then switches it", async () => {
    const routines = new FakeRoutines([MARKET, COLD, BRIEF]);
    const { say } = await openRoutines(routines);
    // R49: said, never printed; the row is there to be switched.
    await screen.findByRole("button", { name: "Deals gone cold" });
    expect(screen.queryByRole("button", { name: "“Turn on Deals gone cold”" })).toBeNull();

    expect(await say("turn on deals gone cold")).toMatchObject({
      kind: "acted",
      notice: "Turning on Deals gone cold in 5 seconds. Undo is on the page.",
    });
    expect(statuses()).toContain(
      "Heard “turn on deals gone cold”. Turning on Deals gone cold in 5 sUndo",
    );
    expect(routines.calls).toEqual([]);

    await undoRunsOut();
    await waitFor(() => expect(routines.calls).toEqual(["draft own-cold"]));
  });

  it("“Run Monday market read now” runs it at once", async () => {
    const routines = new FakeRoutines([MARKET, COLD, BRIEF]);
    const { say } = await openRoutines(routines);
    await screen.findByRole("button", { name: "Monday market read" });

    expect(await say("Run Monday market read now.")).toMatchObject({
      kind: "acted",
      notice: "Running Monday market read.",
    });
    await waitFor(() => expect(routines.calls).toEqual(["run own-market"]));
  });

  it("“turn off the morning brief”, as the built-ins' line says, waits out its Undo there; Undo keeps it on", async () => {
    const routines = new FakeRoutines([MARKET, BRIEF, REPLIES]);
    const { user, say } = await openRoutines(routines);
    await screen.findByRole("region", { name: "Atlas's own" });

    expect(await say("Turn off the morning brief")).toMatchObject({
      kind: "acted",
      notice: "Turning off the morning brief in 5 seconds. Undo is on the page.",
    });
    expect(statuses()).toContain(
      "Heard “Turn off the morning brief”. Turning off the morning brief in 5 sUndo",
    );
    await user.click(screen.getByRole("button", { name: "Undo" }));
    await undoRunsOut();
    expect(routines.calls).toEqual([]);

    // Any of Atlas's own that is on stops the same way.
    await say("turn off the inbox replies");
    await undoRunsOut();
    await waitFor(() => expect(routines.calls).toEqual(["off replies"]));
  });

  it("“turn on the morning brief”, one of Atlas's own that is off, waits out its Undo there, then switches it on", async () => {
    const routines = new FakeRoutines([MARKET, { ...BRIEF, on: false }, REPLIES]);
    const { say } = await openRoutines(routines);
    await screen.findByRole("region", { name: "Atlas's own" });

    expect(await say("Turn on the morning brief")).toMatchObject({
      kind: "acted",
      notice: "Turning on the morning brief in 5 seconds. Undo is on the page.",
    });
    expect(statuses()).toContain(
      "Heard “Turn on the morning brief”. Turning on the morning brief in 5 sUndo",
    );
    expect(routines.calls).toEqual([]);

    await undoRunsOut();
    await waitFor(() => expect(routines.calls).toEqual(["draft brief"]));
  });

  it("with all of Atlas's own off, each of its rows says Off, and saying “turn on” still works", async () => {
    const routines = new FakeRoutines([MARKET, { ...BRIEF, on: false }, { ...REPLIES, on: false }]);
    const { say } = await openRoutines(routines);
    const own = await screen.findByRole("region", { name: "Atlas's own" });
    for (const row of within(own).getAllByRole("listitem")) expect(row).toHaveTextContent(/Off/);
    expect((await say("Turn on the inbox replies")).kind).toBe("acted");
  });

  it("a sentence that runs nothing is no phrase: “What did my routines find this week?” goes to a chat", async () => {
    const routines = new FakeRoutines([MARKET, COLD, BRIEF]);
    const { say, engine } = await openRoutines(routines);
    await screen.findByRole("button", { name: "Monday market read" });
    // R49: it is no longer printed or registered.
    expect(screen.queryByText("“What did my routines find this week?”")).toBeNull();

    expect(await say("What did my routines find this week?")).toEqual({
      kind: "sent",
      to: "new-chat",
    });
    expect(engine.reader.asked).toEqual(["What did my routines find this week?"]);
  });

  it("an example routine, whose click only opens New routine, is the rep's own words said", async () => {
    const routines = new FakeRoutines([BRIEF]);
    const { say } = await openRoutines(routines);
    await screen.findByRole("region", { name: "Atlas's own" });

    expect(await say("Every Friday at 4, list the deals that went quiet")).toEqual({
      kind: "sent",
      to: "new-chat",
    });
    expect(screen.queryByRole("dialog", { name: "New routine" })).toBeNull();
  });
});

const GOOGLE = connector({
  id: "google",
  name: "Google",
  shelf: "mail_and_calendar",
  reads: "Gmail, Calendar, Drive, Docs, Sheets, Contacts",
});
const GONG = connector({ id: "gong", name: "Gong", shelf: "meetings", status: "on" });

async function openConnectors(fake: FakeConnectors) {
  const page = await openMainWindow({ sources: fake.sources });
  await railTo(page.user, /^Connectors/);
  await screen.findByRole("heading", { level: 1, name: "Connectors" });
  return page;
}

describe("a phrase said on Connectors", () => {
  it("“Connect” opens the email sign-in's drawer at once", async () => {
    const { say } = await openConnectors(new FakeConnectors([GOOGLE], SHELVES));
    await screen.findByRole("button", { name: "Connect" });

    expect(await say("connect")).toMatchObject({ kind: "acted", notice: "Opening Google." });
    expect(screen.getByRole("dialog", { name: "Connect Google" })).toBeInTheDocument();
  });

  it("“Reconnect” opens the drawer of the one that stopped, at once, its sign-in still the rep's", async () => {
    const stopped = {
      ...GOOGLE,
      status: "need" as const,
      note: "stopped accepting Atlas's sign-in",
    };
    const { say } = await openConnectors(new FakeConnectors([stopped, GONG], SHELVES));
    // Its word is the lost app's banner's key now, no longer the line's.
    await screen.findByRole("button", { name: "Reconnect Google" });

    expect(await say("Reconnect")).toMatchObject({ kind: "acted", notice: "Opening Google." });
    const drawer = screen.getByRole("dialog", { name: "Reconnect Google" });
    expect(within(drawer).getByRole("button", { name: "Connect Google" })).toBeEnabled();
  });
});

const BRIEF_DOC: FakeDocument = {
  id: "brief-fri",
  kind: "morning",
  title: "Your Friday brief",
  hoursAgo: 3,
  sections: [{ key: "lead", label: "Top priority", lines: ["Call Acme before noon."] }],
};

/** A page's ask, answered: each question kept, answered "Call Priya at Acme first.". */
/** Pages that answer, and Atlas's suggestions for them: what is due on a brief, what is new on the
 * Documents list (a short label for a longer question). */
function answering() {
  const asked: { page: PageRef; question: string }[] = [];
  const askAboutPage = async (page: PageRef, question: string) => {
    asked.push({ page, question });
    return { text: "Call Priya at Acme first.", looked: [] } satisfies PageAnswer;
  };
  const suggestAsks = async (page: PageRef): Promise<readonly AskChip[]> =>
    page.kind === "document"
      ? [{ icon: "clock", label: "What is due today?", ask: "What is due today?" }]
      : page.kind === "documents list"
        ? [{ icon: "doc", label: "What is new?", ask: "What is new in my unread documents?" }]
        : [];
  return {
    asked,
    sources: { ...new FakeDocuments([BRIEF_DOC], NOW).sources, askAboutPage, suggestAsks },
  };
}

describe("a page ask's suggestion, said", () => {
  it("asks it on the page at once, as its click does: a document's foot box", async () => {
    const atlas = answering();
    const { user, say } = await openMainWindow({ sources: atlas.sources });
    const written = await screen.findByRole("region", { name: "Today" });
    await user.click(within(written).getByRole("button", { name: /^Your Friday brief, / }));
    await screen.findByRole("button", { name: "“What is due today?”" });

    expect(await say("What is due today?")).toMatchObject({
      kind: "acted",
      notice: "Asking “What is due today?”.",
    });
    const answers = await screen.findByRole("region", { name: "Answers on this page" });
    expect(await within(answers).findByText("Call Priya at Acme first.")).toBeInTheDocument();
    expect(atlas.asked.map((one) => [one.page.kind, one.question])).toEqual([
      ["document", "What is due today?"],
    ]);
  });

  it("asks the question behind a short suggestion in a list's line: “What is new?”", async () => {
    const atlas = answering();
    const { user, say } = await openMainWindow({ sources: atlas.sources });
    await searchTo(user, "Documents");
    await user.click(await screen.findByRole("button", { name: /^Atlas wrote 1 document/ }));
    await screen.findByRole("button", { name: "“What is new?”" });

    expect(await say("what is new")).toMatchObject({
      kind: "acted",
      notice: "Asking “What is new?”.",
    });
    await waitFor(() =>
      expect(atlas.asked.map((one) => one.question)).toEqual([
        "What is new in my unread documents?",
      ]),
    );
  });
});

it("a meeting's transcript hint, a moment Atlas found in the call, said, asks it about the meeting at once, as its click does", async () => {
  vi.setSystemTime(new Date(2026, 9, 10, 11));
  const engine = new FakeEngine();
  engine.calendar.accounts = [{ id: "rep", address: "rep@example.com", provider: "google" }];
  engine.calendar.meetings = [
    {
      id: "buyer",
      title: "Buyer call",
      start: new Date(2026, 9, 10, 9).toISOString(),
      end: new Date(2026, 9, 10, 10).toISOString(),
      attendees: ["buyer@example.com"],
      transcript_state: "ready",
      brief_state: "absent",
      write_up_state: "absent",
    },
  ];
  engine.calendar.records.set("buyer", {
    id: "take",
    meeting_id: "buyer",
    title: "Buyer call",
    state: "ready",
    started_at: new Date(2026, 9, 10, 9).toISOString(),
    ended_at: new Date(2026, 9, 10, 10).toISOString(),
    turns: [{ at_sec: 12, speaker: "Speaker 1", text: "Fifteen percent works for us." }],
    write_up: {
      write_up_id: "w1",
      summary: "The buyer takes fifteen percent.",
      decisions: [],
      risks: [],
      promises: [],
      unbacked: [],
      moments: ["Where did they agree to fifteen percent?"],
    },
  });
  const { user, say } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: /Open the meeting/ }));
  await screen.findByRole("button", { name: "“Where did they agree to fifteen percent?”" });

  expect(await say("where did they agree to fifteen percent")).toMatchObject({
    kind: "acted",
    notice: "Asking “Where did they agree to fifteen percent?”.",
  });
  await waitFor(() =>
    expect(engine.requests.find((r) => r.method === "meeting.ask")?.params).toMatchObject({
      meeting_id: "buyer",
      text: "Where did they agree to fifteen percent?",
    }),
  );
});

const NOTHING_SAID: WriteUpParts = {
  write_up_id: "w1",
  summary: "Only a brief remark; no business was discussed.",
  decisions: [],
  risks: [],
  promises: [],
  unbacked: [],
  moments: [],
};

/** A held call with the buyer, recorded, its write-up read as `writeUp` (null: not read yet). */
function buyerCall(writeUp: WriteUpParts | null): FakeEngine {
  vi.setSystemTime(new Date(2026, 9, 10, 11));
  const engine = new FakeEngine();
  engine.calendar.accounts = [{ id: "rep", address: "rep@example.com", provider: "google" }];
  engine.calendar.meetings = [
    {
      id: "buyer",
      title: "Buyer call",
      start: new Date(2026, 9, 10, 9).toISOString(),
      end: new Date(2026, 9, 10, 10).toISOString(),
      attendees: ["buyer@example.com"],
      transcript_state: "ready",
      brief_state: "absent",
      write_up_state: "absent",
    },
  ];
  engine.calendar.records.set("buyer", {
    id: "take",
    meeting_id: "buyer",
    title: "Buyer call",
    state: "ready",
    started_at: new Date(2026, 9, 10, 9).toISOString(),
    ended_at: new Date(2026, 9, 10, 10).toISOString(),
    turns: [{ at_sec: 12, speaker: "Speaker 1", text: "Testing, one two." }],
    write_up: writeUp,
  });
  return engine;
}

async function openBuyerCall(engine: FakeEngine) {
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: /Open the meeting/ }));
  await screen.findByRole("heading", { name: "Transcript" });
  return user;
}

it("a meeting whose write-up holds no moment worth finding has no transcript hint", async () => {
  const engine = buyerCall(NOTHING_SAID);
  await openBuyerCall(engine);

  expect(screen.queryByText(/Ask for a moment instead of scrolling/)).toBeNull();
  // Nor does the call's ask offer anything when Atlas finds nothing worth asking there.
  expect(screen.queryByRole("group", { name: "Things to say" })).toBeNull();
});

it("a recorded call asks Atlas by its id when viewed, once its write-up is read", async () => {
  const engine = buyerCall(NOTHING_SAID);
  engine.pageAsks.suggest = (page) =>
    page.subject?.kind === "meeting"
      ? [{ icon: "mail", label: "Draft a thank-you to the buyer", ask: "Draft a thank-you." }]
      : [];
  await openBuyerCall(engine);

  const say = await screen.findByRole("group", { name: "Things to say" });
  expect(
    within(say).getByRole("button", { name: "“Draft a thank-you to the buyer”" }),
  ).toBeVisible();
  // The Calendar passed through on the way asks for its line's example, with no subject.
  expect(meetingsAsked(engine).map((page) => page.subject)).toEqual([
    { kind: "meeting", id: "buyer" },
  ]);
});

it("a recorded call asks nothing until its write-up is read", async () => {
  const engine = buyerCall(null);
  engine.pageAsks.suggest = () => [{ icon: "mail", label: "Draft a note", ask: "Draft a note." }];
  await openBuyerCall(engine);

  expect(screen.queryByRole("group", { name: "Things to say" })).toBeNull();
  expect(meetingsAsked(engine)).toEqual([]);
});

/** The meetings Atlas was asked to suggest for, the Calendar's own asks left out. */
const meetingsAsked = (engine: FakeEngine) =>
  engine.pageAsks.suggested.filter((page) => page.kind === "meeting");
