// Say phrases said over Atlas's window (docs/adr/2026-10-14-inside-atlas-compose-works-the-page.md):
// the words of a phrase showing on the page, said with the Compose key and handed over by main as a
// press over the window does, do what clicking the phrase does. One that changes something waits
// out a 5-second Undo where it shows; one that opens, drafts or asks happens at once; a phrase on
// screen comes before any stand-in word the engine would read. A person's page and the Rolodex.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import type { Meeting } from "../../src/renderer/api/meetings";
import { hidePhrases, phraseOf, showPhrases } from "../../src/renderer/store/say";
import { FakeEngine } from "./fake-engine";
import { FakeMeetings } from "./fake-meetings";
import { FakeTrail, unfoldTrail } from "./fake-trail";
import { openMainWindow, railTo, searchTo, statuses } from "./open-main-window";
import { NOW } from "./people-fixtures";
import { ELENA, row, seconds, WEEK } from "./rolodex-week";

const MARTA = row("Marta Ruiz", "marta@castell.com", {
  company: "Castell Freight",
  relationship: "client",
  tab: "clients",
  last_touch_at: seconds(8, 20),
});
const DANA = row("Dana Kim", "dana@keelmarine.com", {
  company: "Keel Marine",
  relationship: "client",
  tab: "clients",
  last_touch_at: seconds(9, 8),
  next_step: { who: "user", what: "Send the renewal terms", due: "2026-10-09", lapsed: false },
});

/** A draft waiting for the rep's yes, to someone else. */
const DRAFT: ApprovalCard = {
  id: "card-sam",
  session_id: "session-7",
  kind: "email.send",
  account: "rowan@example.com",
  summary: "Email to sam@globex.com: Pricing for Q4",
  status: "pending",
  edited: false,
  problem: null,
  link: null,
  email: {
    to: ["sam@globex.com"],
    cc: [],
    bcc: [],
    subject: "Re: Pricing for Q4",
    body: "Hi Sam,\n\nThursday at 2 works.\n\nRowan",
    thread_id: "t-pricing",
  },
  calendar: null,
  request: null,
  slack: null,
  note: null,
  text_message: null,
  crm: null,
  spend: null,
  app_action: null,
  app_launch: null,
  campaign: null,
  browser: null,
  finance: null,
  purchase: null,
  proposed_at: NOW.getTime() / 1000,
  click_only: false,
  yes_word: "Send",
  place: "approvals",
  category: "answer",
};

/** A call with Marta later today. */
const CASTELL_CALL: Meeting = {
  id: "castell",
  title: "Castell pricing call",
  start: new Date(2026, 9, 9, 14, 30).toISOString(),
  end: new Date(2026, 9, 9, 15).toISOString(),
  attendees: ["Marta Ruiz"],
  brief: { state: "absent" },
};

/** Opens the Rolodex and presses someone's face, as the rep would. */
async function openPerson(engine: FakeEngine, name: string, sources = {}) {
  const page = await openMainWindow({ engine, sources });
  await railTo(page.user, "Rolodex");
  await page.user.click(await screen.findByRole("tab", { name: /^Everyone/ }));
  await page.user.click(
    within(screen.getByRole("tabpanel")).getByRole("button", { name: new RegExp(name) }),
  );
  await screen.findByRole("heading", { level: 1, name });
  return page;
}

/** Five seconds and a little: a spoken change's Undo running out. */
const undoRunsOut = () => act(() => vi.advanceTimersByTimeAsync(5_100));

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

describe("a phrase said on a person's page", () => {
  it("“Do it” hands what the rep owes to Atlas after its Undo, never read as a stand-in yes", async () => {
    const engine = new FakeEngine();
    engine.rolodexPages.fromRows([DANA]);
    engine.cards.set(DRAFT.id, structuredClone(DRAFT));
    // Alone, "do it" is the engine's plain word for approve.
    engine.reader.reads("Do it", { verb: "approve" });
    const { say } = await openPerson(engine, "Dana Kim");
    await screen.findByText(/Send the renewal terms, due today\./);

    expect(await say("Do it")).toMatchObject({
      kind: "acted",
      notice: "Handing it to Atlas in 5 seconds. Undo is on the page.",
    });
    expect(statuses()).toContain("Heard “Do it”. Handing it to Atlas in 5 sUndo");

    await undoRunsOut();
    expect((await engine.nextRun()).prompt).toBe(
      "Send the renewal terms (Dana Kim, Rolodex page people/dana-kim.md)",
    );
    expect(engine.reader.asked).toEqual([]);
    expect(engine.decisions).toMatchObject([]);
  });

  it("Undo takes a spoken “Do it” back: nothing is handed over, and the line offers it again", async () => {
    const engine = new FakeEngine();
    engine.rolodexPages.fromRows([DANA]);
    const { user, say } = await openPerson(engine, "Dana Kim");
    await screen.findByText(/Send the renewal terms, due today\./);

    await say("Do it, please.");
    // The words as said, without their closing full stop doubled.
    expect(statuses()).toContain("Heard “Do it, please”. Handing it to Atlas in 5 sUndo");
    await user.click(screen.getByRole("button", { name: "Undo" }));
    await undoRunsOut();

    expect(engine.requests.some((request) => request.method === "prompt.submit")).toBe(false);
    expect(screen.getByRole("button", { name: "Do it" })).toBeInTheDocument();
  });

  it("“Draft a check-in” asks Atlas at once, and the rep stays on the page", async () => {
    const engine = new FakeEngine();
    engine.rolodexPages.fromRows([ELENA]);
    const { say } = await openPerson(engine, "Elena Novak");
    await screen.findByText(/^Elena has been quiet since/);

    expect(await say("draft a check in")).toMatchObject({
      kind: "acted",
      notice: "Drafting a check-in.",
    });
    expect((await engine.nextRun()).prompt).toBe(
      "Draft a check-in (Elena Novak, Rolodex page people/elena-novak.md)",
    );
    expect(screen.getByRole("heading", { level: 1, name: "Elena Novak" })).toBeInTheDocument();
    expect(statuses()).toContain(
      "Atlas is on it. A message it drafts waits in Needs you unless one of your rules lets it go.",
    );
  });

  it("“Open the meeting” opens today's meeting with them at once", async () => {
    const engine = new FakeEngine();
    engine.rolodexPages.fromRows([MARTA]);
    const meetings = new FakeMeetings([CASTELL_CALL]);
    meetings.pages.set(CASTELL_CALL.id, { record: null });
    const { say } = await openPerson(engine, "Marta Ruiz", meetings.sources);
    await screen.findByText(/Castell pricing call\.$/);

    expect(await say("Open the meeting.")).toMatchObject({
      kind: "acted",
      notice: "Opening the meeting.",
    });
    expect(
      await screen.findByRole("heading", { level: 1, name: "Castell pricing call" }),
    ).toBeInTheDocument();
  });

  it("“Back to Rolodex” leaves a record no longer there at once", async () => {
    const trail = new FakeTrail(
      [
        {
          id: "l:gone",
          kind: "learned",
          text: "Sam Lee moved to Harbor Co",
          link: { to: "person", id: "p_samlee" },
          hoursAgo: 2,
        },
      ],
      NOW,
    );
    const engine = new FakeEngine();
    engine.rolodexPages.fromRows([MARTA]);
    const { user, say } = await openMainWindow({ engine, sources: trail.sources });
    await searchTo(user, "What Atlas did");
    await unfoldTrail(user);
    await user.click(await screen.findByRole("button", { name: /Sam Lee moved to Harbor Co/ }));
    await screen.findByRole("heading", { level: 1, name: "Not in your Rolodex" });

    expect(await say("back to rolodex")).toMatchObject({
      kind: "acted",
      notice: "Going back to your Rolodex.",
      short: "Going back.",
    });
    expect(await screen.findByRole("heading", { level: 1, name: "Rolodex" })).toBeInTheDocument();
  });

  it("“Try again” reads a record that didn't load, at once", async () => {
    const engine = new FakeEngine();
    engine.rolodexPages.fromRows([DANA]);
    const { user, say } = await openMainWindow({ engine });
    await railTo(user, "Rolodex");
    await screen.findByRole("tab", { name: /^Everyone/ });
    engine.rolodexPages.failing = true;
    await user.click(
      within(screen.getByRole("tabpanel")).getByRole("button", { name: /Dana Kim/ }),
    );
    await screen.findByText(/^Atlas can't reach this page right now/);

    engine.rolodexPages.failing = false;
    expect(await say("Try again!")).toMatchObject({ kind: "acted", notice: "Trying again." });
    expect(await screen.findByText(/Send the renewal terms, due today\./)).toHaveTextContent(
      "Next: Send the renewal terms, due today.",
    );
  });
});

/** Opens the Rolodex on what the engine's own record holds, as the rep would. */
async function openRolodexOn(engine: FakeEngine) {
  const page = await openMainWindow({ engine });
  await railTo(page.user, "Rolodex");
  await screen.findByRole("heading", { level: 1, name: "Rolodex" });
  return page;
}

describe("a phrase said on the Rolodex", () => {
  it("“Try again” reads a Rolodex that didn't load, at once", async () => {
    const engine = new FakeEngine();
    engine.rolodexPages.fromRows(WEEK);
    engine.rolodexPages.failing = true;
    const { say } = await openRolodexOn(engine);
    await screen.findByText("Atlas couldn't read your people. Nothing was changed.");

    engine.rolodexPages.failing = false;
    expect(await say("try again")).toMatchObject({ kind: "acted", notice: "Trying again." });
    expect(await screen.findByRole("button", { name: /^Elena Novak/ })).toBeInTheDocument();
  });
});

describe("two things showing the same words", () => {
  const PINS = ["test-pin-deal", "test-pin-note"];
  afterEach(() => PINS.forEach((owner) => void hidePhrases(owner)));

  /** Two things on the Rolodex both offer “Pin it”, each counting its own runs. */
  async function twoPins() {
    const page = await openRolodexOn(new FakeEngine());
    const ran = { "test-pin-deal": 0, "test-pin-note": 0 };
    act(() => {
      for (const owner of PINS) {
        showPhrases(owner, [
          phraseOf(owner, { words: "Pin it", run: () => void ran[owner as keyof typeof ran]++ }),
        ]);
      }
    });
    return { ...page, ran };
  }

  it("said exactly, are refused: Atlas never guesses which, and neither runs", async () => {
    const { say, ran } = await twoPins();

    expect(await say("pin it")).toMatchObject({
      kind: "refused",
      notice: "Two things share that name. Click one.",
    });

    await undoRunsOut();
    expect(ran).toEqual({ "test-pin-deal": 0, "test-pin-note": 0 });
    expect(statuses().some((status) => status?.startsWith("Heard"))).toBe(false);
  });

  it("chosen from loose words, are refused the same way", async () => {
    const { say, ran, engine } = await twoPins();
    engine.reader.fits("pin that one", "Pin it");

    expect(await say("pin that one")).toMatchObject({
      kind: "refused",
      notice: "Two things share that name. Click one.",
    });

    await undoRunsOut();
    expect(ran).toEqual({ "test-pin-deal": 0, "test-pin-note": 0 });
  });

  it("one card shown twice is one card: its words act on it", async () => {
    const engine = new FakeEngine();
    const part = { kind: "approval" as const, card: DRAFT };
    engine.seed(
      "pricing-chat",
      [
        ["rep", "Answer Sam"],
        ["atlas", "Drafted.", [part, { kind: "text", text: "Drafted." }]],
        ["rep", "Show it again"],
        ["atlas", "Here it is.", [part, { kind: "text", text: "Here it is." }]],
      ],
      "Pricing",
    );
    engine.cards.set(DRAFT.id, structuredClone(DRAFT));
    const { user, say } = await openMainWindow({ engine });
    await user.click(await screen.findByRole("button", { name: "Pricing" }));
    await waitFor(() =>
      expect(screen.getAllByRole("region", { name: DRAFT.summary })).toHaveLength(2),
    );

    expect(await say("Approve")).toMatchObject({ kind: "acted", notice: "Sending." });
  });
});
