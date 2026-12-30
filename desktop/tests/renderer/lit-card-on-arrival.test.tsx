// A chat arrives with its lit card in view, and a spoken verb acts only while that card's main key
// shows.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { arrivalTarget } from "../../src/renderer/lib/scroll-into-view";
import { $heard, $inView, $target } from "../../src/renderer/store/voice";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, reachAtlas } from "./open-main-window";
import { engineDoes, messageBox, sessionCalls } from "./open-session";

const NOW = Date.UTC(2026, 10, 12, 15, 0) / 1000;
const NEEDS_A_CLICK = { kind: "refused", notice: "This one needs a click." };

const letter = (id: string, to: string, minutesAgo: number): ApprovalCard => ({
  id,
  session_id: "open-case",
  kind: "email.send",
  account: "rowan@example.com",
  summary: `Email to ${to}: Following up`,
  status: "pending",
  lifecycle: { status: "pending" },
  edited: false,
  body: {
    kind: "email.send",
    email: {
      to: [to],
      cc: [],
      bcc: [],
      subject: "Following up",
      body: "Any thoughts on the proposal?",
      thread_id: null,
    },
  },
  proposed_at: NOW - minutesAgo * 60,
  click_only: false,
  yes_word: "Send",
  group: null,
  place: "approvals",
  category: "answer",
});

const WINDOW = { width: 840, height: 560 };

interface Layout {
  older: [number, number];
  olderHeading: [number, number];
  olderKey: [number, number];
  group: [number, number];
  heading: [number, number];
  key: [number, number];
  end: number;
}
/** Under a chat's title, its day and what was asked. */
const OPEN_CASE: Layout = {
  older: [220, 430],
  olderHeading: [240, 260],
  olderKey: [390, 422],
  group: [679, 864],
  heading: [722, 742],
  key: [820, 852],
  end: 980 - WINDOW.height,
};

const box = (top: number, bottom: number) =>
  ({ top, bottom, height: bottom - top, left: 0, right: 600, width: 600, x: 0, y: top }) as DOMRect;

function layOut(layout: Layout) {
  const scrolled = new WeakMap<Element, number>();
  const top = (element: Element) => scrolled.get(element) ?? 0;
  const pane = () => document.querySelector("main");
  vi.spyOn(window, "innerHeight", "get").mockReturnValue(WINDOW.height);
  vi.spyOn(window, "innerWidth", "get").mockReturnValue(WINDOW.width);
  Object.defineProperty(HTMLElement.prototype, "scrollTop", {
    configurable: true,
    get(this: HTMLElement) {
      return top(this);
    },
    set(this: HTMLElement, value: number) {
      const end = this.tagName === "MAIN" ? layout.end : 0;
      scrolled.set(this, Math.max(0, Math.min(end, value)));
    },
  });
  Object.defineProperty(HTMLElement.prototype, "scrollHeight", {
    configurable: true,
    get(this: HTMLElement) {
      return this.tagName === "MAIN" ? layout.end + WINDOW.height : 0;
    },
  });
  Object.defineProperty(HTMLElement.prototype, "clientHeight", {
    configurable: true,
    get(this: HTMLElement) {
      return this.tagName === "MAIN" ? WINDOW.height : 0;
    },
  });
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
    if (this.tagName === "MAIN") return box(0, WINDOW.height);
    const by = top(pane() ?? this);
    const at = ([from, to]: [number, number]) => box(from - by, to - by);
    const frame = this.closest("[data-card], .dotlight, [data-frame]");
    const region = this.querySelector(":scope > section[aria-label]")?.getAttribute("aria-label");
    const name = (this.getAttribute("aria-label") ?? this.textContent ?? "").trim();
    if (region === "2 emails to send") return at(layout.group);
    if (region === "Email to lee@hooli.com: Following up") return at(layout.older);
    if (this.tagName === "H3" && name === "2 emails to send") return at(layout.heading);
    if (this.tagName === "H3" && name === "Email to lee@hooli.com: Following up")
      return at(layout.olderHeading);
    if (this.tagName === "BUTTON" && name === "Send all 2") return at(layout.key);
    if (
      this.tagName === "BUTTON" &&
      name === "Send" &&
      frame?.getAttribute("data-card") === "card-lee"
    )
      return at(layout.olderKey);
    return box(0, 0);
  });
}

function undoLayout() {
  for (const name of ["scrollTop", "scrollHeight", "clientHeight"] as const)
    Reflect.deleteProperty(HTMLElement.prototype, name);
}

beforeEach(() => {
  $target.set(null);
  $inView.set(null);
  $heard.set({});
});
afterEach(() => {
  vi.restoreAllMocks();
  undoLayout();
});

async function arriveAtOpenCase(layout: Layout = OPEN_CASE, via: "rail" | "palette" = "rail") {
  const engine = new FakeEngine();
  const page = await openMainWindow({ engine });
  reachAtlas();
  await page.user.type(messageBox(), "Follow up with everyone{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    engine.title(run.sessionId, "Open case");
    run.proposeCard("call-single", {
      ...letter("card-lee", "lee@hooli.com", 9),
      place: "chat",
      session_id: run.sessionId,
    });
    [letter("card-priya", "priya@acme.com", 1), letter("card-sam", "sam@globex.com", 2)].forEach(
      (card, n) =>
        run.proposeCard(`call-group-${n}`, {
          ...card,
          place: "chat",
          session_id: run.sessionId,
          group: `${run.sessionId}|email.send|google-1`,
        }),
    );
    run.complete("They wait for your Send.");
  });
  await screen.findByRole("region", { name: "2 emails to send" });
  await railTo(page.user, "Home");
  layOut(layout);
  if (via === "palette") {
    await page.user.keyboard("{Meta>}k{/Meta}");
    await page.user.type(screen.getByRole("combobox", { name: "Search" }), "Open case");
    await page.user.keyboard("{Enter}");
  } else {
    const chats = await screen.findByRole("group", { name: "Chats" });
    fireEvent.click(await within(chats).findByRole("button", { name: /^Open case/ }));
  }
  const group = await screen.findByRole("region", { name: "2 emails to send" });
  const older = await screen.findByRole("region", {
    name: "Email to lee@hooli.com: Following up",
  });
  return { ...page, engine, group, older };
}

const inWindow = (element: Element) => {
  const { top, bottom } = element.getBoundingClientRect();
  return top >= 0 && bottom <= WINDOW.height;
};

const pageScroll = () => (document.querySelector("main") as HTMLElement).scrollTop;

describe("a chat arrives with its lit card in view", () => {
  it("at 840x560 the open case arrives with the first letter's heading and Send in the window", async () => {
    const { older } = await arriveAtOpenCase();
    await waitFor(() => expect(document.querySelector(".dotlight")?.contains(older)).toBe(true));
    const heading = within(older).getByRole("heading", {
      name: "Email to lee@hooli.com: Following up",
    });
    await waitFor(() => expect(pageScroll()).toBeGreaterThan(0));
    expect(inWindow(within(older).getByRole("button", { name: /^Send$/ }))).toBe(true);
    expect(inWindow(heading)).toBe(true);
    expect(pageScroll()).toBeLessThan(OPEN_CASE.olderHeading[0]);
  });

  it("at 840x560 a chat opened from ⌘K arrives with its lit card in the window too", async () => {
    const { older } = await arriveAtOpenCase(OPEN_CASE, "palette");
    await waitFor(() => expect(document.querySelector(".dotlight")?.contains(older)).toBe(true));
    await waitFor(() => expect(pageScroll()).toBeGreaterThan(0));
    expect(inWindow(within(older).getByRole("button", { name: /^Send$/ }))).toBe(true);
  });

  it("stands nearest the newest turn that still holds the lit card's heading", () => {
    const pane = { seen: 560, end: 900 };
    expect(arrivalTarget({ heading: 300, key: 460 }, pane, 8)).toBe(300 - 8);
    expect(arrivalTarget({ heading: 1000, key: 1200 }, pane, 8)).toBe(900);
  });

  it("when the heading and the key cannot both fit, the newest turn wins", () => {
    const pane = { seen: 560, end: 900 };
    expect(arrivalTarget({ heading: 100, key: 800 }, pane, 8)).toBe(900);
  });
});

describe("a chat whose lit card is near its start", () => {
  it("shows its title too, whole, while the card's Send is in sight with it", async () => {
    const { older } = await arriveAtOpenCase({
      ...OPEN_CASE,
      older: [130, 340],
      olderHeading: [150, 170],
      olderKey: [300, 332],
    });
    await waitFor(() => expect(document.querySelector(".dotlight")?.contains(older)).toBe(true));
    expect(pageScroll()).toBe(0);
    expect(inWindow(within(older).getByRole("button", { name: /^Send$/ }))).toBe(true);
  });

  it("gives the title up for the card's Send where both can't show", async () => {
    const { older } = await arriveAtOpenCase({
      ...OPEN_CASE,
      older: [130, 640],
      olderHeading: [150, 170],
      olderKey: [600, 632],
    });
    await waitFor(() => expect(pageScroll()).toBeGreaterThan(0));
    expect(inWindow(within(older).getByRole("button", { name: /^Send$/ }))).toBe(true);
  });
});

describe("a spoken verb acts only while the lit card's main key is in view", () => {
  it("is refused for the older letter, lit with its Send out of view, and nothing is heard", async () => {
    const { say, older } = await arriveAtOpenCase();
    await waitFor(() => expect(pageScroll()).toBeGreaterThan(0));
    fireEvent.pointerDown(within(older).getByText("Any thoughts on the proposal?"));
    await waitFor(() => expect(document.querySelector(".dotlight")?.contains(older)).toBe(true));
    act(() => {
      (document.querySelector("main") as HTMLElement).scrollTop = OPEN_CASE.end;
    });
    const send = within(older).getByRole("button", { name: /^Send$/ });
    expect(inWindow(send)).toBe(false);

    expect(await say("send it")).toEqual({ ...NEEDS_A_CLICK, card: "card-lee" });
    expect($heard.get()).toEqual({});
  });

  it("acts once the lit letter's Send is in view", async () => {
    const { say, older } = await arriveAtOpenCase();
    await waitFor(() => expect(pageScroll()).toBeGreaterThan(0));
    fireEvent.pointerDown(within(older).getByText("Any thoughts on the proposal?"));
    await waitFor(() => expect(document.querySelector(".dotlight")?.contains(older)).toBe(true));
    act(() => {
      (document.querySelector("main") as HTMLElement).scrollTop = 0;
    });
    expect(inWindow(within(older).getByRole("button", { name: /^Send$/ }))).toBe(true);

    expect(await say("send it")).toMatchObject({ kind: "acted" });
    expect(Object.keys($heard.get())).toEqual(["card-lee"]);
  });
});

describe("a spoken verb and a lit card group", () => {
  async function sayToGroup(scrollTop: number) {
    const { say, group, engine } = await arriveAtOpenCase();
    await waitFor(() => expect(pageScroll()).toBeGreaterThan(0));
    fireEvent.pointerDown(within(group).getByRole("heading", { name: "2 emails to send" }));
    await waitFor(() => expect(document.querySelector(".dotlight")?.contains(group)).toBe(true));
    act(() => {
      (document.querySelector("main") as HTMLElement).scrollTop = scrollTop;
    });
    const before = sessionCalls(engine).length;
    const outcome = await say("send it");
    return { outcome, engine, group, before };
  }

  it("at 840x560 with Send all 2 below the window: refused, and nothing goes into the chat", async () => {
    const { outcome, engine, group, before } = await sayToGroup(0);
    expect(inWindow(within(group).getByRole("button", { name: "Send all 2" }))).toBe(false);
    expect(outcome).toEqual(NEEDS_A_CLICK);
    expect(sessionCalls(engine).slice(before)).toEqual([]);
    expect(engine.requests.filter((r) => /approval\.decide/.test(r.method))).toEqual([]);
    expect($heard.get()).toEqual({});
  });

  it("with Send all 2 in view: still a click, since a group takes no spoken yes", async () => {
    const { outcome, engine, group, before } = await sayToGroup(OPEN_CASE.end);
    expect(inWindow(within(group).getByRole("button", { name: "Send all 2" }))).toBe(true);
    expect(outcome).toEqual(NEEDS_A_CLICK);
    expect(sessionCalls(engine).slice(before)).toEqual([]);
    expect(engine.requests.filter((r) => /approval\.decide/.test(r.method))).toEqual([]);
  });
});

describe("a chat opened again, and a press on a card lit before", () => {
  it("opens on the first waiting card again, and lights the later one again on a press", async () => {
    const { user, group } = await arriveAtOpenCase();
    const press = (card: HTMLElement) =>
      fireEvent.pointerDown(within(card).getByRole("heading", { name: "2 emails to send" }));
    press(group);
    await waitFor(() => expect(document.querySelector(".dotlight")?.contains(group)).toBe(true));

    await railTo(user, "Home");
    const chats = await screen.findByRole("group", { name: "Chats" });
    fireEvent.click(await within(chats).findByRole("button", { name: /^Open case/ }));
    const again = await screen.findByRole("region", { name: "2 emails to send" });
    const first = await screen.findByRole("region", {
      name: "Email to lee@hooli.com: Following up",
    });
    await waitFor(() => expect(document.querySelector(".dotlight")?.contains(first)).toBe(true));

    press(again);
    await waitFor(() => expect(document.querySelector(".dotlight")?.contains(again)).toBe(true));
    expect(document.querySelectorAll(".dotlight")).toHaveLength(1);
  });
});
