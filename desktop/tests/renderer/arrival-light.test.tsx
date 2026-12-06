// N6 (FIX-SPEC-R5 R6): the card open as Needs you first shows is lit, though the user has not
// picked it. Until the engine's spoken confirm exists only safe words act on it: "not now" that
// sets it aside, a change, a figure, "next". A yes, a no or "try again" needs a click, and nothing
// is heard or decided. A card the user picks (a row, a notice, "next") keeps today's rules.
import { act, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { $arrived, $heard, $inView, show } from "../../src/renderer/store/voice";
import { teachKeyOnce } from "../../src/renderer/store/taught";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";
import { engineDoes, messageBox } from "./open-session";

const NOW = Date.UTC(2026, 9, 9, 15, 0) / 1000;
const NEEDS_A_CLICK = { kind: "refused", notice: "This one needs a click." };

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

async function arriveWith(cards: ApprovalCard[]) {
  const engine = new FakeEngine();
  for (const card of cards) engine.cards.set(card.id, structuredClone(card));
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  await screen.findByRole("heading", { level: 1, name: "Needs you" });
  await screen.findByRole("region", { name: cards[0]?.summary ?? "" });
  await waitFor(() => expect($arrived.get()).not.toBeNull());
  return { ...page, engine };
}

describe("a draft lit by arrival", () => {
  it("wears the light and prints no yes word", async () => {
    await arriveWith([EMAIL, OLDER]);
    const card = screen.getByRole("region", { name: EMAIL.summary });
    expect(card.closest(".dotlight")).not.toBeNull();
    expect(document.querySelectorAll(".dotlight")).toHaveLength(1);
    const printed = document.querySelector("[data-card-say]")?.textContent ?? "";
    expect(printed).not.toMatch(/Send/);
    expect(printed).toMatch(/Not now/);
  });

  it.each(["send it", "dismiss it"])(
    "refuses “%s”: nothing heard, nothing decided",
    async (words) => {
      const { engine, say } = await arriveWith([EMAIL, OLDER]);
      expect(await say(words)).toMatchObject(NEEDS_A_CLICK);
      expect($heard.get()).toEqual({});
      expect(engine.decisions).toEqual([]);
    },
  );

  it("takes “not now”, which sets it aside", async () => {
    const { engine, say } = await arriveWith([EMAIL, OLDER]);
    expect((await say("not now")).kind).toBe("acted");
    await waitFor(() =>
      expect(engine.decisions).toMatchObject([{ approval_id: EMAIL.id, decision: "not_now" }]),
    );
  });

  it("takes a change in the user's words", async () => {
    const { engine, say } = await arriveWith([EMAIL, OLDER]);
    engine.reader.reads("make it shorter", { verb: "revise", words: "make it shorter" });
    expect((await say("make it shorter")).kind).toBe("acted");
  });

  it("takes “next”, which picks the next card: the arrival's rule ends", async () => {
    const { say } = await arriveWith([EMAIL, OLDER]);
    expect((await say("next")).kind).toBe("acted");
    expect($arrived.get()).toBeNull();
  });

  it("keeps today's rule once the user picks it: a spoken yes acts", async () => {
    const { engine, say } = await arriveWith([EMAIL, OLDER]);
    act(() => show(EMAIL.id));
    expect(await say("send it")).toMatchObject({ kind: "acted", notice: "Sending." });
    await waitFor(() =>
      expect(engine.decisions).toMatchObject([{ approval_id: EMAIL.id, decision: "approve" }]),
    );
  });
});

describe("a failed card lit by arrival, a draft below it as a row", () => {
  const FAILED: ApprovalCard = {
    ...OLDER,
    id: "card-failed",
    summary: "Email to dana@acme.com: Thursday agenda",
    status: "failed",
    stuck: true,
    problem: "Gmail refused it.",
    place: "approvals",
  };

  it("refuses a yes for the row's card, runs its own Not now once, and refuses “try again”", async () => {
    const { engine, say } = await arriveWith([FAILED, EMAIL]);
    expect($arrived.get()).toBe(FAILED.id);
    expect(
      screen.getByRole("region", { name: FAILED.summary }).closest(".dotlight"),
    ).not.toBeNull();

    expect(await say("send it")).toMatchObject(NEEDS_A_CLICK);
    expect($heard.get()).toEqual({});
    expect(engine.decisions).toEqual([]);

    expect(await say("try again")).toMatchObject(NEEDS_A_CLICK);
    expect(engine.decisions).toEqual([]);

    expect((await say("Not now")).kind).toBe("acted");
    await waitFor(() =>
      expect(engine.decisions).toMatchObject([{ approval_id: FAILED.id, decision: "not_now" }]),
    );
    expect(engine.decisions).toHaveLength(1);
  });
});

// R28: the lit card says it is the current one and what to say; the capsule's outcome for words
// said over the window is written to the window's one status region too.
describe("the lit card, for a screen reader", () => {
  it("is aria-current, and its description says its words", async () => {
    await arriveWith([EMAIL, OLDER]);
    const card = screen.getByRole("region", { name: EMAIL.summary });
    expect(card).toHaveAttribute("aria-current", "true");
    expect(card).toHaveAccessibleDescription(/^Say .*Not now/);
  });

  it("writes a refused spoken word's notice to the status region", async () => {
    const { say } = await arriveWith([EMAIL, OLDER]);
    expect(await say("send it")).toMatchObject(NEEDS_A_CLICK);
    await waitFor(() =>
      expect(document.querySelector('[data-heard-status][role="status"]')).toHaveTextContent(
        "This one needs a click.",
      ),
    );
  });
});

// R30: the Compose key is taught once: the first lit card's keycaps pulse, never again.
describe("the key, taught once", () => {
  it("pulses the first lit card's keycaps, and marks it taught", async () => {
    await arriveWith([EMAIL, OLDER]);
    const caps = document.querySelectorAll("[data-card-say] .kc");
    expect(caps.length).toBeGreaterThan(0);
    for (const cap of caps) expect(cap).toHaveClass("animate-key-taught");
    expect(teachKeyOnce()).toBe(false);
  });

  it("never pulses once taught", async () => {
    teachKeyOnce();
    await arriveWith([EMAIL, OLDER]);
    expect(document.querySelectorAll("[data-card-say] .kc").length).toBeGreaterThan(0);
    expect(document.querySelector(".animate-key-taught")).toBeNull();
  });
});

// R41: Home lights the stopping card it draws open, by the same rule as Needs you.
describe("Home's stopping card, lit by arrival", () => {
  const FAILED: ApprovalCard = {
    ...OLDER,
    id: "card-failed",
    summary: "Email to dana@acme.com: Thursday agenda",
    status: "failed",
    stuck: true,
    problem: "Gmail refused it.",
    place: "approvals",
  };

  async function home() {
    const engine = new FakeEngine();
    for (const card of [FAILED, EMAIL]) engine.cards.set(card.id, structuredClone(card));
    const page = await openMainWindow({ engine });
    await screen.findByRole("region", { name: FAILED.summary });
    await waitFor(() => expect($arrived.get()).toBe(FAILED.id));
    return { ...page, engine };
  }

  it("wears the one light, prints safe words only, refuses a yes, and Not now acts", async () => {
    const { engine, say } = await home();
    expect(document.querySelectorAll(".dotlight")).toHaveLength(1);
    expect(
      screen.getByRole("region", { name: FAILED.summary }).closest(".dotlight"),
    ).not.toBeNull();
    const printed = document.querySelectorAll("[data-card-say]");
    expect(printed).toHaveLength(1);
    expect(printed[0]?.textContent).not.toMatch(/Send|Try again/);
    expect(screen.getByText("Atlas is stopped on 1 thing.")).toBeInTheDocument();

    expect(await say("send it")).toMatchObject(NEEDS_A_CLICK);
    expect(await say("try again")).toMatchObject(NEEDS_A_CLICK);
    expect(engine.decisions).toEqual([]);
    expect((await say("Not now")).kind).toBe("acted");
    await waitFor(() =>
      expect(engine.decisions).toMatchObject([{ approval_id: FAILED.id, decision: "not_now" }]),
    );
  });

  it("leaving Home lets the arrival go", async () => {
    const { user } = await home();
    await railTo(user, "Calendar");
    await waitFor(() => expect($arrived.get()).toBeNull());
  });
});

// R40 (blocking): arrival lights the Now card from every page. From a chat whose waiting drafts are
// also a group on Needs you, a rail click to Needs you once opened the group and lit nothing, and
// a card the window opened so was not `$arrived`, so a spoken yes could land on a card the user
// never picked.
describe("arriving on Needs you from a chat", () => {
  const STUCK: ApprovalCard = {
    ...OLDER,
    id: "card-stuck",
    session_id: "hidden-1",
    summary: "Email to dana@acme.com: Thursday agenda",
    status: "failed",
    stuck: true,
    problem: "Gmail refused it.",
    place: "approvals",
    proposed_at: NOW - 3600,
  };

  async function fromChat(count = 2, grouped = count > 1) {
    const engine = new FakeEngine();
    engine.cards.set(STUCK.id, structuredClone(STUCK));
    const page = await openMainWindow({ engine });
    await page.user.type(messageBox(), "Follow up with Priya and Sam{Enter}");
    const run = await engine.nextRun();
    const drafts = Array.from({ length: count }, (_, n) => ({
      ...structuredClone(EMAIL),
      id: `card-draft-${n}`,
      summary: `Email to person${n}@acme.com: Following up`,
      session_id: run.sessionId,
      proposed_at: NOW - n * 60,
      group: grouped ? `${run.sessionId}|email.send|google-1` : null,
    }));
    await engineDoes(() => {
      drafts.forEach((card, n) => run.proposeCard(`call-${n}`, card));
      run.complete("They wait for your Send.");
    });
    // The chat shows its cards (a lone draft lit there).
    await screen.findByRole("region", {
      name: grouped ? `${count} emails to send` : (drafts[0]?.summary ?? ""),
    });
    await railTo(page.user, /^Needs you/);
    await screen.findByRole("heading", { level: 1, name: "Needs you" });
    return { ...page, engine, drafts };
  }

  it("opens the first Now item lit by arrival, and the group is a row", async () => {
    const { drafts } = await fromChat();
    const stuck = await screen.findByRole("region", { name: STUCK.summary });
    await waitFor(() => expect($arrived.get()).toBe(STUCK.id));
    expect(stuck.closest(".dotlight")).not.toBeNull();
    expect(document.querySelectorAll(".dotlight")).toHaveLength(1);
    expect(screen.queryByRole("region", { name: "2 emails to send" })).toBeNull();
    expect(screen.getByRole("button", { name: /2 emails to send/ })).toBeInTheDocument();
    expect(document.querySelectorAll("[data-card-say]")).toHaveLength(1);
    expect(drafts).toHaveLength(2);
  });

  it("a single draft from the chat never takes a spoken yes it was not picked for", async () => {
    const { engine, say } = await fromChat(1);
    await waitFor(() => expect($arrived.get()).toBe(STUCK.id));
    expect(await say("send it")).toMatchObject(NEEDS_A_CLICK);
    expect($heard.get()).toEqual({});
    expect(engine.decisions).toEqual([]);
  });

  it("a notice's card and “Show me the next one” still open what they name", async () => {
    const { say } = await fromChat(2, false);
    await waitFor(() => expect($arrived.get()).toBe(STUCK.id));
    expect((await say("Show me the next one")).kind).toBe("acted");
    await screen.findByRole("region", { name: "Email to person0@acme.com: Following up" });
    expect($arrived.get()).toBeNull();
    // A notice names a card: it opens, lit, and is no arrival.
    act(() => show("card-draft-1"));
    await screen.findByRole("region", { name: "Email to person1@acme.com: Following up" });
    expect($arrived.get()).toBeNull();
  });

  // The cause: the light falling by itself (lit-in-view.ts's `fell`) wrote a move the list read as
  // the user's, after the list had taken its first move, so the group a lone chat card belonged to
  // opened and the arrival's light went out. A move the window makes chooses nothing.
  it("a move the window makes by itself after arrival opens nothing and keeps the arrival", async () => {
    await fromChat();
    await waitFor(() => expect($arrived.get()).toBe(STUCK.id));
    act(() => $inView.set({ card: "card-draft-0", by: "window" }));
    await act(async () => undefined);
    expect(screen.getByRole("region", { name: STUCK.summary })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "2 emails to send" })).toBeNull();
    expect($arrived.get()).toBe(STUCK.id);
    expect(document.querySelectorAll(".dotlight")).toHaveLength(1);
  });

  it("the light falling from a decided card is the window's move: the Now card stays open", async () => {
    const { engine } = await fromChat(2, false);
    await waitFor(() => expect($arrived.get()).toBe(STUCK.id));
    // The user lights a draft row's card, then it is sent elsewhere: the light falls by itself.
    act(() => show("card-draft-0"));
    await screen.findByRole("region", { name: "Email to person0@acme.com: Following up" });
    await engineDoes(() => engine.settleCard("card-draft-0", "sent"));
    await waitFor(() => expect($inView.get()?.by).toBe("window"));
    expect(
      screen.queryByRole("region", { name: "Email to person1@acme.com: Following up" }),
    ).toBeNull();
  });
});
