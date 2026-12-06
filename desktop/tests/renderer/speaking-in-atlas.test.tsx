// Speaking to Atlas in its own window: the rep's words, handed over by main as a Compose press
// over the window does (window.atlas.compose.onHeard), are read by the engine (compose.app_act) and
// land on the lit card on screen, which decides at once as spoken, with no Undo; "next" lights the
// next waiting card. The window answers main with what the words did, for the capsule to say.
// Every hint names the user's own Compose key and whether they hold or tap it
// (docs/adr/2026-10-14-inside-atlas-compose-works-the-page.md,
// docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md).
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { $heard, $target, show } from "../../src/renderer/store/voice";
import { atlasWork } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { FakeKeys } from "./fake-keys";
import { FakeComputer } from "./fake-grants";
import { openMainWindow, railTo, signIn, rowOf } from "./open-main-window";
import { engineDoes, openSessionPage } from "./open-session";

const NOW = Date.UTC(2026, 9, 9, 15, 0) / 1000;

const EMAIL: ApprovalCard = {
  id: "card-email",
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
  proposed_at: NOW,
  click_only: false,
  yes_word: "Send",
  place: "approvals",
  category: "answer",
};

const OLDER: ApprovalCard = {
  ...EMAIL,
  id: "card-older",
  summary: "Email to ana@initech.com: Renewal",
  email: {
    ...(EMAIL.email as NonNullable<ApprovalCard["email"]>),
    to: ["ana@initech.com"],
  },
  proposed_at: NOW - 600,
};

const INVITE: ApprovalCard = {
  ...EMAIL,
  id: "card-invite",
  kind: "calendar.change",
  summary: "Invite sam@globex.com: Thursday 2pm",
  yes_word: "Book",
  email: null,
};

const TO_THE_LIST: ApprovalCard = {
  ...EMAIL,
  id: "card-list",
  summary: "Email to 14 people at Acme: Webinar",
  click_only: true,
  proposed_at: NOW - 1200,
};

/** Opens the main window with these cards waiting; `say` is the rep's words over it. */
async function openWith(cards: ApprovalCard[], keys?: FakeKeys) {
  const engine = new FakeEngine();
  for (const card of cards) engine.cards.set(card.id, structuredClone(card));
  return { ...(await openMainWindow({ engine, keys })), engine };
}

async function toApprovals(user: Awaited<ReturnType<typeof openWith>>["user"]) {
  await railTo(user, /^Needs you/);
  await screen.findByRole("heading", { level: 1, name: "Needs you" });
}

/** The user picks the open card, as a notice or a row they opened does: until then a card lit on
 * arrival takes only safe words (N6, FIX-SPEC-R5 R6). */
const pick = (id: string) => act(() => show(id));

const region = (name: string) => screen.getByRole("region", { name });
/** The card wears the dot light: what is said goes to it. */
const lit = (name: string) => region(name).closest(".dotlight") !== null;

afterEach(() => {
  vi.useRealTimers();
  $target.set(null);
  $heard.set({});
});

describe("an email uses the plain Send key", () => {
  it("while the yes word is still what is said to approve it", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { user, engine, say } = await openWith([{ ...EMAIL, yes_key: "Send to Sam" }]);
    await toApprovals(user);
    const shown = await screen.findByRole("region", { name: EMAIL.summary });
    pick(EMAIL.id);
    expect(within(shown).getByRole("button", { name: "Send" })).toBeEnabled();
    expect(within(shown).queryByRole("button", { name: "Send to Sam" })).toBeNull();

    expect(await say("send it")).toMatchObject({ kind: "acted", notice: "Sending." });
    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        { approval_id: EMAIL.id, decision: "approve", by: "spoken" },
      ]),
    );
  });
});

describe("a verb heard over Atlas's window", () => {
  it("lands on the lit card and decides it at once, as spoken", async () => {
    const { user, engine, say } = await openWith([EMAIL, OLDER]);
    await toApprovals(user);
    await screen.findByRole("region", { name: EMAIL.summary });
    pick(EMAIL.id);

    const outcome = await say("send it");

    expect(outcome).toMatchObject({ kind: "acted", notice: "Sending." });
    expect(engine.reader.asked).toEqual(["send it"]);
    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        { approval_id: EMAIL.id, decision: "approve", by: "spoken" },
      ]),
    );
  });

  it("a card says its yes in its own word, which said is its yes as approve is", async () => {
    const { user, say, engine } = await openWith([INVITE]);
    await toApprovals(user);
    await screen.findByRole("region", { name: INVITE.summary });
    pick(INVITE.id);

    expect(await say("book it")).toMatchObject({ kind: "acted", notice: "Booking." });
    expect(engine.reader.sent.at(-1)?.yes_word).toBe("Book");
  });

  it("“not now” sets it aside at once", async () => {
    const { user, engine, say } = await openWith([EMAIL]);
    await toApprovals(user);
    await screen.findByRole("region", { name: EMAIL.summary });

    expect(await say("not now")).toMatchObject({ kind: "acted", notice: "Setting it aside." });

    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        { approval_id: EMAIL.id, decision: "not_now", by: "spoken" },
      ]),
    );
  });

  it("“not now” on a card the user's own rule paused dismisses it, as its Not now key does", async () => {
    const paused = { ...EMAIL, paused_by_rule: "Always ask me before emailing anyone at Globex." };
    const { user, engine, say } = await openWith([paused]);
    await toApprovals(user);
    await screen.findByRole("region", { name: EMAIL.summary });
    pick(EMAIL.id);

    expect(await say("not now")).toMatchObject({ kind: "acted", notice: "Dismissing it." });

    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        { approval_id: EMAIL.id, decision: "dismiss", by: "spoken" },
      ]),
    );
  });

  it("“approve” on a click-only card says it needs a click and decides nothing", async () => {
    const { user, engine, say } = await openWith([TO_THE_LIST]);
    await toApprovals(user);
    const card = await screen.findByRole("region", {
      name: TO_THE_LIST.summary,
    });
    pick(TO_THE_LIST.id);

    expect(await say("approve")).toMatchObject({
      kind: "refused",
      notice: "This one needs a click.",
    });

    expect(within(card).getByText("This one needs a click.")).toBeInTheDocument();
    await act(async () => new Promise((done) => setTimeout(done, 50)));
    expect(engine.decisions).toMatchObject([]);
  });

  it("“next” lights the next waiting card, and the next verb lands there", async () => {
    const { user, engine, say } = await openWith([EMAIL, OLDER]);
    await toApprovals(user);
    // The newest is open and lit; the older waits as a line. No card spells its words out.
    await screen.findByRole("button", { name: rowOf(OLDER.summary) });
    expect(lit(EMAIL.summary)).toBe(true);
    expect(screen.queryByRole("button", { name: "“Not now”" })).toBeNull();

    expect(await say("show me the next one")).toMatchObject({
      kind: "acted",
      notice: "Showing the next one.",
    });

    // "next" opens the next card in the newest's place, lit.
    await screen.findByRole("region", { name: OLDER.summary });
    expect(lit(OLDER.summary)).toBe(true);
    expect(screen.queryByRole("region", { name: EMAIL.summary })).toBeNull();
    await say("not now");
    await waitFor(() =>
      expect(engine.decisions).toMatchObject([{ approval_id: OLDER.id, decision: "not_now" }]),
    );
  });

  it("“next” with only one card waiting says there's no other", async () => {
    const { user, say } = await openWith([EMAIL]);
    await toApprovals(user);
    await screen.findByRole("region", { name: EMAIL.summary });

    expect(await say("next")).toMatchObject({
      kind: "refused",
      notice: "This is the only card here.",
    });
  });

  it("“Show me the next one” is a click too, and “Approve all” is no longer offered", async () => {
    const { user } = await openWith([EMAIL, OLDER]);
    await toApprovals(user);
    await screen.findByRole("button", { name: rowOf(OLDER.summary) });

    expect(screen.queryByText("“Approve all”")).toBeNull();
    await user.click(screen.getByRole("button", { name: "“Show me the next one”" }));

    await screen.findByRole("region", { name: OLDER.summary });
    expect(lit(OLDER.summary)).toBe(true);
  });

  it("a change in words goes to the lit draft as a revision, never a decision", async () => {
    const { user, engine, say } = await openWith([EMAIL]);
    await toApprovals(user);
    const card = await screen.findByRole("region", { name: EMAIL.summary });
    engine.reader.reads("Hmm, make it shorter", {
      verb: "revise",
      words: "make it shorter",
    });
    engine.revisions.holdNext();

    expect(await say("Hmm, make it shorter")).toMatchObject({
      kind: "acted",
      notice: "Changing it.",
    });

    expect(within(card).getByRole("status")).toHaveTextContent(
      "Heard “make it shorter”. Changing it…",
    );
    expect(engine.revisions.asked).toMatchObject([
      { approval_id: EMAIL.id, words: "make it shorter" },
    ]);
    expect(engine.decisions).toMatchObject([]);
  });

  it("on Home, “next” brings the next card holding Atlas's work up in full", async () => {
    // Drafts whose own work is paused on them hold Atlas's work up, so Home shows them.
    const engine = new FakeEngine();
    for (const card of [EMAIL, OLDER]) {
      const parked = { ...structuredClone(card), execution_id: `work-${card.id}` };
      engine.waiting(parked);
      atlasWork(
        engine,
        `work-${card.id}`,
        { title: `Work for ${card.summary}`, needs_you: true, reviews: [parked] },
        { status: "waiting", wait_reason: "approval" },
      );
    }
    const { say } = await openMainWindow({ engine });
    await within(await screen.findByRole("region", { name: "Stopping Atlas" })).findByRole(
      "region",
      { name: EMAIL.summary },
    );

    await say("next");

    expect(await screen.findByRole("region", { name: OLDER.summary })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: EMAIL.summary })).toBeNull();
  });

  it("with no card on screen, nothing is decided and Atlas says so", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { user, engine, say } = await openWith([EMAIL]);
    await railTo(user, "Routines");

    expect(await say("send it")).toMatchObject({
      kind: "refused",
      notice: "No card here for Atlas to act on.",
    });

    await act(async () => {
      await vi.advanceTimersByTimeAsync(5_100);
    });
    expect(engine.decisions).toMatchObject([]);
  });

  it("loose words still reach the lit card: the reader is told it's lit, and its own words are its verbs", async () => {
    const { user, engine, say } = await openWith([EMAIL, OLDER]);
    await toApprovals(user);
    await screen.findByRole("region", { name: EMAIL.summary });
    pick(EMAIL.id);
    engine.reader.reads("yeah ship that one", { verb: "approve" });

    expect(await say("yeah ship that one")).toMatchObject({ kind: "acted", notice: "Sending." });
    await waitFor(() =>
      expect(engine.decisions).toMatchObject([{ approval_id: EMAIL.id, by: "spoken" }]),
    );
    const [sent] = engine.reader.sent;
    expect(sent?.card_lit).toBe(true);
    const words = sent?.phrases?.map((phrase) => phrase.words) ?? [];
    expect(words).toContain("Show me the next one");
    expect(words).not.toContain("Approve");
    expect(words).not.toContain("Not now");
  });

  it("words that aren't for the lit card go into a new chat, and the card is untouched", async () => {
    const { user, engine, say } = await openWith([EMAIL]);
    await toApprovals(user);
    const card = await screen.findByRole("region", { name: EMAIL.summary });

    expect(await say("what does Sam want?")).toEqual({
      kind: "sent",
      to: "new-chat",
    });

    expect(within(card).queryByRole("status")).toBeNull();
    expect(engine.decisions).toMatchObject([]);
  });

  it("words Atlas couldn't read decide nothing: they go into a new chat as said", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { user, engine, say } = await openWith([EMAIL]);
    await toApprovals(user);
    await screen.findByRole("region", { name: EMAIL.summary });
    engine.reader.refusal = "The model didn't answer.";

    expect(await say("send it")).toEqual({ kind: "sent", to: "new-chat" });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5_100);
    });
    expect(screen.queryByText(/Heard/)).toBeNull();
    expect(engine.decisions).toMatchObject([]);
  });

  it("a press the rep stopped before the reading came acts on nothing", async () => {
    const { user, engine, say } = await openWith([EMAIL]);
    await toApprovals(user);
    await screen.findByRole("region", { name: EMAIL.summary });

    expect(await say("send it", () => true)).toEqual({ kind: "unhandled" });
    expect(screen.queryByText(/Heard/)).toBeNull();
    expect(engine.decisions).toMatchObject([]);
  });
});

describe("whether the window takes the Compose key", () => {
  it("its pages do", async () => {
    const { compose } = await openWith([]);

    expect(compose.takesKey).toBe(true);
  });

  it("onboarding doesn't, so a press over it works as over any other app", async () => {
    const { compose } = await openMainWindow({
      computer: new FakeComputer({ onboarded: false }),
    });
    await screen.findByRole("heading", { level: 1 });

    expect(compose.takesKey).toBe(false);
  });

  it("Signed out doesn't", async () => {
    vi.useFakeTimers();
    const engine = new FakeEngine();
    const { compose } = await openMainWindow({ engine });
    signIn.verdict = "signed-out";
    engine.refusing = true;
    try {
      await act(async () => engine.drop());
      await act(async () => vi.advanceTimersByTimeAsync(0));
      expect(screen.getByRole("heading", { name: "This computer is signed out." })).toBeVisible();

      expect(compose.takesKey).toBe(false);
    } finally {
      signIn.verdict = "signed-in";
    }
  });

  it("doesn't while the rep has taken over the cloud computer on the Screen, and does after Hand back", async () => {
    const engine = new FakeEngine();
    const { user, messageBox, compose } = await openSessionPage(engine);
    await user.type(messageBox(), "Open Acme's pricing{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() =>
      engine.publish(run.sessionId, "computer.update", {
        state: "ready",
        text: "Using the cloud computer",
        page_title: "Acme pricing",
        page_url: "https://acme.com/pricing",
        route: "cloud",
        held_by: "atlas",
        lifecycle: "ready",
      }),
    );
    expect(compose.takesKey).toBe(true);

    await user.click(await screen.findByRole("button", { name: "Take over" }));
    await waitFor(() => expect(compose.takesKey).toBe(false));
    await user.click(screen.getByRole("button", { name: "Hand back" }));

    await waitFor(() => expect(compose.takesKey).toBe(true));
  });
});

describe("hints name the rep's own Compose key", () => {
  const TAPPED = (() => {
    const keys = new FakeKeys();
    keys.choices = {
      ...keys.choices,
      compose: { code: "KeyK", keycode: 40, modifiers: ["control", "option"] },
      composeMode: "tap",
    };
    return keys;
  })();

  it("the lit card names the chosen chord on its keys' line; the waiting line says tap and it too", async () => {
    const { user } = await openWith([EMAIL, OLDER], TAPPED);
    await toApprovals(user);
    const card = await screen.findByRole("region", { name: EMAIL.summary });

    const keycaps = (within: HTMLElement) =>
      [...within.querySelectorAll("kbd")].map((each) => each.textContent);
    // Live 2026-10-22 every card's "Hold ⌥ Space and say …" took its room; now only the lit card
    // says it, on its keys' line, where it costs no room (FIX-SPEC F2).
    expect(keycaps(card)).toEqual(["⌃", "⌥", "K"]);
    expect(card.querySelector("[data-card-say]")).toHaveTextContent(/^Tap/);
    // The waiting line over the cards names it (the rail's ⌘K search aside).
    expect(keycaps(document.body).join(" ")).toContain("⌃ ⌥ K");
    expect(screen.getAllByText("Tap").length).toBeGreaterThan(1);
    expect(document.body.textContent).not.toContain("Hold");
  });

  it("Home's ask box and the Routines page name it too", async () => {
    const { user } = await openWith([], TAPPED);
    const caps = () => [...document.querySelectorAll("kbd")].map((each) => each.textContent);
    const neverOption = () => {
      expect(caps()).not.toContain("Space");
      expect(document.body.textContent).not.toMatch(/\bHold\b/);
    };
    await screen.findByRole("heading", { level: 1 });
    expect(caps().join(" ")).toContain("⌃ ⌥ K");
    neverOption();
    await railTo(user, "Routines");
    await screen.findByText("Say a routine and Atlas sets it up");
    expect(caps().join(" ")).toContain("⌃ ⌥ K");
    neverOption();
  });
});
