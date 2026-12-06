// Seen: Needs you and Home tell the engine which cards were on screen, a row or an open
// card at least half in view for a second while the window has focus, each card once, gathered
// into one `card.seen` (.scratch/proactivity-lessons/spec.md, The Cards log).
import { act, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { SEEN_AFTER_MS, SENT_AFTER_MS } from "../../src/renderer/api/card-seen";
import { atlasWork } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";
import { engineDoes, messageBox } from "./open-session";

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
const RENEWAL: ApprovalCard = {
  ...EMAIL,
  id: "card-renewal",
  summary: "Email to dana@initech.com: Renewal",
  email: {
    to: ["dana@initech.com"],
    cc: [],
    bcc: [],
    subject: "Renewal",
    body: "Hi Dana,\n\nThe renewal is attached.\n\nRowan",
    thread_id: "t-renewal",
  },
  proposed_at: NOW - 600,
};

/** Each element the window watches, with the callback that tells it what is in view. */
const watched = new Map<Element, IntersectionObserverCallback>();
let focused = true;

beforeEach(() => {
  watched.clear();
  focused = true;
  vi.spyOn(document, "hasFocus").mockImplementation(() => focused);
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      constructor(private readonly callback: IntersectionObserverCallback) {}
      observe(element: Element) {
        watched.set(element, this.callback);
      }
      disconnect() {}
    },
  );
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

/** `share` of the element shows in an 800 px page; 0 takes it out of view. */
async function inView(element: Element, share: number) {
  const callback = watched.get(element);
  expect(callback, "the element is watched").toBeDefined();
  const entry = {
    target: element,
    isIntersecting: share > 0,
    intersectionRatio: share,
    boundingClientRect: { height: 100 },
    intersectionRect: { height: 100 * share },
    rootBounds: { height: 800 },
  } as unknown as IntersectionObserverEntry;
  await act(async () => callback?.([entry], {} as IntersectionObserver));
}

async function wait(ms: number) {
  await act(async () => {
    vi.advanceTimersByTime(ms);
  });
}

async function needsYou(engine: FakeEngine) {
  for (const card of [EMAIL, RENEWAL]) engine.cards.set(card.id, structuredClone(card));
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  await screen.findByRole("region", { name: EMAIL.summary });
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  return {
    open: found(`[data-need="card:${EMAIL.id}"]`),
    row: found(`[data-need-row="card:${RENEWAL.id}"]`),
  };
}

function found(selector: string): Element {
  const element = document.querySelector(selector);
  if (!element) throw new Error(`nothing matches ${selector}`);
  return element;
}

it("a card half in view for a second in the focused window is told once, gathered with the rest", async () => {
  const engine = new FakeEngine();
  const { open, row } = await needsYou(engine);

  await inView(open, 1);
  await inView(row, 0.6);
  await wait(SEEN_AFTER_MS);
  expect(engine.trail.seenReports, "gathered, not yet sent").toEqual([]);
  await wait(SENT_AFTER_MS);
  expect(engine.trail.seenReports).toEqual([
    [
      { card_id: EMAIL.id, card: "approval" },
      { card_id: RENEWAL.id, card: "approval" },
    ],
  ]);

  await inView(row, 0);
  await inView(row, 1);
  await wait(SEEN_AFTER_MS + SENT_AFTER_MS);
  expect(engine.trail.seenReports, "each card once").toHaveLength(1);
});

it("a card under half in view, or in view for less than a second, is not seen", async () => {
  const engine = new FakeEngine();
  const { open, row } = await needsYou(engine);

  await inView(row, 0.4);
  await inView(open, 1);
  await wait(SEEN_AFTER_MS - 100);
  await inView(open, 0);
  await wait(SEEN_AFTER_MS + SENT_AFTER_MS);

  expect(engine.trail.seenReports).toEqual([]);
});

it("a card in view while the window has no focus counts only once the window has it", async () => {
  const engine = new FakeEngine();
  const { open } = await needsYou(engine);

  focused = false;
  await act(async () => window.dispatchEvent(new Event("blur")));
  await inView(open, 1);
  await wait(SEEN_AFTER_MS + SENT_AFTER_MS);
  expect(engine.trail.seenReports).toEqual([]);

  focused = true;
  await act(async () => window.dispatchEvent(new Event("focus")));
  await wait(SEEN_AFTER_MS + SENT_AFTER_MS);
  expect(engine.trail.seenReports).toEqual([[{ card_id: EMAIL.id, card: "approval" }]]);
});

it("Home's Findings are told as Atlas cards by their work", async () => {
  const engine = new FakeEngine();
  atlasWork(engine, "pilot", {
    title: "Your buyer is waiting for pricing",
    communication: "Sarah asked for pilot pricing.",
    category: "grow",
  });
  await openMainWindow({ engine });
  const finding = await screen.findByRole("button", { name: /Your buyer is waiting for pricing/ });
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });

  await inView(finding, 1);
  await wait(SEEN_AFTER_MS + SENT_AFTER_MS);

  expect(engine.trail.seenReports).toEqual([[{ card_id: "pilot", card: "atlas" }]]);
});

it("a card in a chat, a Comeback's among them, is told as Needs you's are", async () => {
  const engine = new FakeEngine();
  const page = await openMainWindow({ engine });
  await page.user.type(messageBox(), "Check back on Sam's pricing in an hour{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.proposeCard("call-1", {
      ...structuredClone(EMAIL),
      place: "chat",
      session_id: run.sessionId,
    });
    run.complete("The pricing reply waits for your Send.");
  });
  const card = await screen.findByRole("region", { name: EMAIL.summary });
  const at = [...watched.keys()].find((element) => element.contains(card));
  expect(at, "the chat's card is watched").toBeDefined();
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });

  if (at) await inView(at, 1);
  await wait(SEEN_AFTER_MS + SENT_AFTER_MS);

  expect(engine.trail.seenReports).toEqual([[{ card_id: EMAIL.id, card: "approval" }]]);
});
