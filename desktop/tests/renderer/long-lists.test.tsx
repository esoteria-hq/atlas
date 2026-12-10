// Long lists draw only what is in view (`components/long-list.tsx`).
import { act, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { ApprovalCard, NotificationTarget } from "../../src/contract/generated";
import { FakeDocuments } from "./fake-documents";
import { FakeEngine } from "./fake-engine";
import { PRICING_DRAFT } from "./fake-execution-reviews";
import { drawnRows, fakeLayout, scrollPageTo } from "./fake-layout";
import { wireRecord } from "./fake-trail-engine";
import { eventually } from "./eventually";
import { openMainWindow, railTo, searchTo } from "./open-main-window";

const SCREENFUL_AND_SPARE = 40;

const summary = (n: number) => `Email to buyer${n}@acme.com: Follow-up ${n}`;
const lineOf = (n: number) => `${summary(n)}, needs your yes`;

const followUp = (n: number): ApprovalCard => ({
  ...structuredClone(PRICING_DRAFT),
  id: `card-${n}`,
  session_id: `event-${n}`,
  summary: summary(n),
  body: {
    kind: "email.send",
    email: {
      to: [`buyer${n}@acme.com`],
      cc: [],
      bcc: [],
      subject: `Follow-up ${n}`,
      body: "Hi,\n\nFollowing up.",
      thread_id: null,
    },
  },
  proposed_at: PRICING_DRAFT.proposed_at - n * 60,
});

describe("Needs you with 200 cards", () => {
  async function openNeeds(onOpen?: (open: (target: NotificationTarget) => void) => void) {
    fakeLayout();
    const engine = new FakeEngine();
    for (let n = 0; n < 200; n++) engine.cards.set(`card-${n}`, followUp(n));
    const page = await openMainWindow({
      engine,
      bridge: {
        alerts: {
          deviceId: async () => "mac",
          show: async () => true,
          onOpen: (callback) => {
            onOpen?.(callback);
            return () => undefined;
          },
        },
      },
    });
    await railTo(page.user, /^Needs you/);
    await screen.findByRole("heading", { level: 1, name: "Needs you" });
    return page;
  }

  it("draws a screenful and spare, and the rest as the page scrolls to them", async () => {
    await openNeeds();

    expect(await screen.findByRole("region", { name: summary(0) })).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: lineOf(1) })).toBeInTheDocument();
    expect(drawnRows()).toBeGreaterThan(5);
    expect(drawnRows()).toBeLessThan(SCREENFUL_AND_SPARE);
    expect(screen.queryByRole("button", { name: lineOf(150) })).not.toBeInTheDocument();

    await scrollPageTo(151 * 60);

    expect(await screen.findByRole("button", { name: lineOf(150) })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: lineOf(1) })).not.toBeInTheDocument();
    expect(drawnRows()).toBeLessThan(SCREENFUL_AND_SPARE);
  });

  it("keeps the open card as the user left it, however far the list scrolls", async () => {
    const { user } = await openNeeds();
    const card = () => screen.getByRole("region", { name: summary(0) });
    await screen.findByRole("region", { name: summary(0) });
    await user.click(within(card()).getByRole("textbox", { name: "Body" }));
    await user.type(within(card()).getByRole("textbox", { name: "Body" }), " Kept edit.");
    expect(within(card()).getByRole("textbox", { name: "Body" })).toHaveValue(
      "Hi,\n\nFollowing up. Kept edit.",
    );

    await scrollPageTo(151 * 60);
    await screen.findByRole("button", { name: lineOf(150) });
    await scrollPageTo(0);

    expect(within(card()).getByRole("textbox", { name: "Body" })).toHaveTextContent(
      "Following up. Kept edit.",
    );
  });

  it("reads as one list of every card, each saying where it stands in the whole", async () => {
    await openNeeds();
    const itemOf = (element: HTMLElement) => element.closest<HTMLElement>('[role="listitem"]');
    const open = itemOf(await screen.findByRole("region", { name: summary(0) }));
    const second = itemOf(await screen.findByRole("button", { name: lineOf(1) }));
    expect(open).toHaveAttribute("aria-posinset", "1");
    expect(open).toHaveAttribute("aria-setsize", "200");
    expect(second).toHaveAttribute("aria-posinset", "2");
    const list = open?.closest('[role="list"]');
    expect(list).toBeInstanceOf(HTMLElement);
    expect(second?.closest('[role="list"]')).toBe(list);

    await scrollPageTo(151 * 60);

    const deep = itemOf(await screen.findByRole("button", { name: lineOf(150) }));
    expect(deep).toHaveAttribute("aria-posinset", "151");
    expect(deep).toHaveAttribute("aria-setsize", "200");
    expect(deep?.closest('[role="list"]')).toBe(list);
  });

  it("goes to the last and first lines by End and Home, and a focused line stays drawn", async () => {
    const { user } = await openNeeds();
    const line = (n: number) => screen.getByRole("button", { name: lineOf(n) });
    await screen.findByRole("button", { name: lineOf(1) });
    act(() => line(1).focus());

    await user.keyboard("{End}");
    await eventually(() => expect(line(199)).toHaveFocus());

    await scrollPageTo(0);
    expect(line(199)).toHaveFocus();

    await user.keyboard("{Home}");
    await eventually(() => {
      const open = screen.getByRole("region", { name: summary(0) });
      expect(open === document.activeElement || open.contains(document.activeElement)).toBe(true);
    });
  });

  it("opens a card a notice names far down the list, drawn and focused there", async () => {
    let notice: ((target: NotificationTarget) => void) | undefined;
    await openNeeds((open) => (notice = open));
    await screen.findByRole("region", { name: summary(0) });
    expect(screen.queryByRole("button", { name: lineOf(170) })).not.toBeInTheDocument();

    act(() =>
      notice?.({ session_id: "event-170", execution_id: "event-170", card_id: "card-170" }),
    );

    const card = await screen.findByRole("region", { name: summary(170) });
    await eventually(() => expect(card).toContainElement(document.activeElement as HTMLElement));
    expect(screen.queryByRole("region", { name: summary(0) })).not.toBeInTheDocument();
  });
});

describe("Activity with 150 records", () => {
  const sent = (n: number) => new RegExp(`^Sent update ${n}(?!\\d)`);
  const list = () => screen.getByRole("region", { name: /^Activity: / });

  async function openTrail() {
    fakeLayout();
    const engine = new FakeEngine();
    const at = Date.now() / 1000;
    engine.trail.records = Array.from({ length: 150 }, (_, n) =>
      wireRecord({
        id: `sent:${n}`,
        kind: "did",
        at: at - n * 600,
        text: `Sent update ${n}`,
        out: true,
        by: { kind: "yes", name: null },
      }),
    );
    const page = await openMainWindow({ engine });
    await searchTo(page.user, "Activity");
    await screen.findByRole("heading", { level: 1, name: "Activity" });
    await within(list()).findByRole("button", { name: sent(49) });
    await page.user.click(screen.getByRole("button", { name: "Show earlier" }));
    await eventually(() => expect(drawnRows()).toBeGreaterThan(0));
    act(() => list().querySelector<HTMLElement>("[data-roving]")?.focus());
    await page.user.keyboard("{End}");
    await page.user.click(await screen.findByRole("button", { name: "Show earlier" }));
    await eventually(() =>
      expect(screen.queryByRole("button", { name: /^(Show earlier|Reading)/ })).toBeNull(),
    );
    await scrollPageTo(0);
    return page;
  }

  it("draws a screenful and spare, and the rest as the page scrolls to them", async () => {
    await openTrail();

    expect(await within(list()).findByRole("button", { name: sent(0) })).toBeInTheDocument();
    expect(drawnRows()).toBeGreaterThan(5);
    expect(drawnRows()).toBeLessThan(SCREENFUL_AND_SPARE);
    expect(within(list()).queryByRole("button", { name: sent(140) })).not.toBeInTheDocument();

    await scrollPageTo(140 * 60);

    const deep = await within(list()).findByRole("button", { name: sent(140) });
    expect(within(list()).queryByRole("button", { name: sent(0) })).not.toBeInTheDocument();
    expect(drawnRows()).toBeLessThan(SCREENFUL_AND_SPARE);
    const item = deep.closest('[role="listitem"]');
    expect(item).toHaveAttribute("aria-posinset", "141");
    expect(item).toHaveAttribute("aria-setsize", "150");
  });

  it("walks by arrow, and End and Home reach the last and first rows though they weren't drawn", async () => {
    const { user } = await openTrail();
    const first = await within(list()).findByRole("button", { name: sent(0) });
    act(() => first.focus());

    await user.keyboard("{ArrowDown}");
    expect(within(list()).getByRole("button", { name: sent(1) })).toHaveFocus();

    await user.keyboard("{End}");
    await eventually(() =>
      expect(within(list()).getByRole("button", { name: sent(149) })).toHaveFocus(),
    );
    expect(within(list()).queryByRole("button", { name: sent(0) })).not.toBeInTheDocument();

    await user.keyboard("{Home}");
    await eventually(() =>
      expect(within(list()).getByRole("button", { name: sent(0) })).toHaveFocus(),
    );
  });
});

describe("Activity growing long under the reader", () => {
  const sent = (n: number) => new RegExp(`^Sent update ${n}(?!\\d)`);
  const SHEET = '[role="region"][aria-label^="Activity:"] ol > li > div > ul';

  it("keeps the record the user reads in place as Show earlier makes the list long", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 9, 15, 23));
    fakeLayout({ fitted: true, stack: SHEET });
    const engine = new FakeEngine();
    const at = Date.now() / 1000;
    engine.trail.records = Array.from({ length: 100 }, (_, n) =>
      wireRecord({
        id: `sent:${n}`,
        kind: "did",
        at: at - n * 60,
        text: `Sent update ${n}`,
        out: true,
        by: { kind: "yes", name: null },
      }),
    );
    const { user } = await openMainWindow({ engine });
    await searchTo(user, "Activity");
    await screen.findByRole("button", { name: sent(49) });
    await scrollPageTo(30 * 60 + 20);
    expect(screen.getByRole("button", { name: sent(30) }).getBoundingClientRect().top).toBe(-20);

    await user.click(screen.getByRole("button", { name: "Show earlier" }));
    await eventually(() => expect(drawnRows()).toBeGreaterThan(0));

    await eventually(() =>
      expect(screen.getByRole("button", { name: sent(30) }).getBoundingClientRect().top).toBe(-20),
    );
  });

  it("keeps the record the user reads in place as Show earlier slots records in above it", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 9, 15, 23));
    fakeLayout({ fitted: true, screen: 900 });
    const engine = new FakeEngine();
    const at = Date.now() / 1000;
    const kindOf = (n: number) => (n < 10 || (n >= 100 && n < 130) ? "did" : "made");
    engine.trail.records = Array.from({ length: 150 }, (_, n) =>
      wireRecord({
        id: `record:${n}`,
        kind: kindOf(n),
        at: at - n * 60,
        text: kindOf(n) === "made" ? `Account plan ${n}.md` : `Sent update ${n}`,
        out: kindOf(n) === "did",
        by: { kind: "yes", name: null },
      }),
    );
    const { user } = await openMainWindow({ engine });
    await searchTo(user, "Activity");
    await screen.findByRole("button", { name: /^Account plan 49\.md/ });
    await user.click(screen.getByRole("button", { name: "Show earlier" }));
    await eventually(() => expect(drawnRows()).toBeGreaterThan(0));
    await scrollPageTo(86 * 60 + 20);
    const reading = () => screen.getByRole("button", { name: /^Account plan 85\.md/ });
    expect(reading().getBoundingClientRect().top).toBe(-20);

    await user.click(await screen.findByRole("button", { name: "Show earlier" }));
    await eventually(() =>
      expect(screen.queryByRole("button", { name: /^(Show earlier|Reading)/ })).toBeNull(),
    );

    await eventually(() => expect(reading().getBoundingClientRect().top).toBe(-20));
  });
});

describe("Documents with 200 documents", () => {
  const NOW = new Date(2026, 9, 16, 9);
  const title = (n: number) => `Deal desk summary ${n}`;
  const named = (n: number) => new RegExp(`${title(n)}(, unread)?$`);

  async function openDocuments() {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(NOW);
    fakeLayout();
    const fake = new FakeDocuments(
      Array.from({ length: 200 }, (_, n) => ({
        id: `desk-${n}`,
        kind: "routine" as const,
        title: title(n),
        hoursAgo: 30 + n * 5,
      })),
      NOW,
    );
    const page = await openMainWindow({ sources: fake.sources });
    await searchTo(page.user, "Documents");
    await screen.findByRole("tablist", { name: "Kinds of document" });
    return page;
  }

  it("draws a screenful and spare, and the rest as the page scrolls to them", async () => {
    await openDocuments();

    expect(await screen.findByRole("button", { name: named(0) })).toBeInTheDocument();
    expect(drawnRows()).toBeGreaterThan(5);
    expect(drawnRows()).toBeLessThan(SCREENFUL_AND_SPARE);
    expect(screen.queryByRole("button", { name: named(180) })).not.toBeInTheDocument();

    await scrollPageTo(220 * 60);

    const deep = await screen.findByRole("button", { name: named(180) });
    expect(screen.queryByRole("button", { name: named(0) })).not.toBeInTheDocument();
    const item = deep.closest('[role="listitem"]');
    expect(item).toHaveAttribute("aria-posinset", "181");
    expect(item).toHaveAttribute("aria-setsize", "200");
  });

  it("reaches the last document by End and opens it with Return", async () => {
    const { user } = await openDocuments();
    act(() => screen.getByRole("button", { name: named(0) }).focus());

    await user.keyboard("{End}");
    await eventually(() =>
      expect(screen.getByRole("button", { name: "How long documents stay" })).toHaveFocus(),
    );
    await user.keyboard("{ArrowUp}");
    await eventually(() => expect(screen.getByRole("button", { name: named(199) })).toHaveFocus());
    await user.keyboard("{Enter}");

    expect(await screen.findByRole("heading", { name: title(199) })).toBeInTheDocument();
  });
});
