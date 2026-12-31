// Long lists draw only what is in view (`components/long-list.tsx`).
import { act, screen, within } from "@testing-library/react";
import { describe, expect, it, onTestFinished, vi } from "vitest";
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

  it("lists every card, and draws what is slow on one only near where the user looks", async () => {
    const near = new Map<Element, IntersectionObserverCallback>();
    vi.stubGlobal(
      "IntersectionObserver",
      class {
        constructor(
          private readonly callback: IntersectionObserverCallback,
          private readonly options?: IntersectionObserverInit,
        ) {}
        observe(element: Element) {
          if (this.options?.root) near.set(element, this.callback);
        }
        unobserve() {}
        disconnect() {}
      },
    );
    onTestFinished(() => void vi.unstubAllGlobals());
    await openNeeds();
    await screen.findByRole("region", { name: summary(0) });
    const line = await screen.findByRole("button", { name: lineOf(150) });
    const cell = line.closest("li");
    if (!cell) throw new Error("A tile stands in a list item");
    const keys = () => within(cell).queryByRole("button", { name: "Not now", hidden: true });
    expect(keys()).toBeNull();

    act(() => {
      const seen = { target: cell, isIntersecting: true };
      near.get(cell)?.([seen as unknown as IntersectionObserverEntry], {} as IntersectionObserver);
    });
    expect(keys()).toBeInTheDocument();
  });

  it("keeps the open card as the user left it, however far the lane goes", async () => {
    const { user } = await openNeeds();
    const card = () => screen.getByRole("region", { name: summary(0) });
    await screen.findByRole("region", { name: summary(0) });
    await user.click(within(card()).getByRole("textbox", { name: "Body" }));
    await user.type(within(card()).getByRole("textbox", { name: "Body" }), " Kept edit.");
    const lane = document.querySelector("[data-walk-lane]");
    act(() => {
      if (lane) lane.scrollLeft = 20_000;
      lane?.dispatchEvent(new Event("scroll"));
    });
    expect(within(card()).getByRole("textbox", { name: "Body" })).toHaveValue(
      "Hi,\n\nFollowing up. Kept edit.",
    );
  });

  it("reads as one list of every card in its group", async () => {
    await openNeeds();
    const open = (await screen.findByRole("region", { name: summary(0) })).closest("li");
    const deep = (await screen.findByRole("button", { name: lineOf(150) })).closest("li");
    const list = open?.closest("ul");
    expect(deep?.closest("ul")).toBe(list);
    const items = within(list as HTMLElement).getAllByRole("listitem");
    expect(items.filter((item) => item.dataset.needCell)).toHaveLength(200);
  });

  it("goes to the last and first by End and Home", async () => {
    const { user } = await openNeeds();
    const line = (n: number) => screen.getByRole("button", { name: lineOf(n) });
    await screen.findByRole("button", { name: lineOf(1) });
    act(() => line(1).focus());

    await user.keyboard("{End}");
    await eventually(() => expect(line(199)).toHaveFocus());

    await user.keyboard("{Home}");
    await eventually(() => {
      const open = screen.getByRole("region", { name: summary(0) });
      expect(open === document.activeElement || open.contains(document.activeElement)).toBe(true);
    });
  });

  it("opens a card a notice names far down the list, focused there", async () => {
    let notice: ((target: NotificationTarget) => void) | undefined;
    await openNeeds((open) => (notice = open));
    await screen.findByRole("region", { name: summary(0) });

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
  const row = (n: number) => within(list()).getByRole("button", { name: sent(n) });

  async function openTrail() {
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
    return page;
  }

  it("reads further back at the lane's end, with every row before it where it was", async () => {
    const { user } = await openTrail();
    const first = row(0);
    await user.click(screen.getByRole("button", { name: "Show earlier" }));
    await within(list()).findByRole("button", { name: sent(99) });
    await user.click(screen.getByRole("button", { name: "Show earlier" }));
    await within(list()).findByRole("button", { name: sent(149) });
    expect(screen.queryByRole("button", { name: /^(Show earlier|Reading)/ })).toBeNull();
    expect(row(0)).toBe(first);
    const drawn = within(list()).getAllByRole("button", { name: /^Sent update/ });
    expect(drawn.map((one) => one.getAttribute("aria-label"))).toEqual(
      Array.from({ length: 150 }, (_, n) => expect.stringMatching(sent(n))),
    );
  });

  it("walks by arrow, and End and Home reach the last and first rows", async () => {
    const { user } = await openTrail();
    act(() => row(0).focus());
    await user.keyboard("{ArrowDown}");
    expect(row(1)).toHaveFocus();
    await user.keyboard("{End}");
    expect(row(49)).toHaveFocus();
    await user.keyboard("{Home}");
    expect(row(0)).toHaveFocus();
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
