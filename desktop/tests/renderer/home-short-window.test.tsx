// N4 (FIX-SPEC-R5 R10): on a window under 840 px tall, Home's Stopping Atlas is
// rows only, each one line, opening in place by a click, by Return or by saying "Show me", which
// the section's label line prints; from 840 px the first one is its card and "Show me" is not
// registered.
import { act, renderHook, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useShortWindow } from "../../src/renderer/lib/use-window-height";
import { phrasesSaid } from "../../src/renderer/store/say";
import { $arrived, $inView, $target, onRow, pickRow } from "../../src/renderer/store/voice";
import { atlasWork } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";
import { WAITING } from "../../preview/world-cards";

const EMAIL = (() => {
  const email = WAITING.find((card) => card.kind === "email.send");
  if (!email) throw new Error("The preview world has an email draft");
  return email;
})();

/** A window `height` px tall, as `matchMedia` answers for it; `change` re-answers its listeners. */
function windowOf(height: number) {
  const listeners = new Set<() => void>();
  const state = { height };
  vi.stubGlobal("matchMedia", (query: string) => {
    const max = /max-height: (\d+)px/.exec(query);
    return {
      get matches() {
        return max ? state.height <= Number(max[1]) : false;
      },
      addEventListener: (_: string, run: () => void) => listeners.add(run),
      removeEventListener: (_: string, run: () => void) => listeners.delete(run),
    };
  });
  return {
    resize(to: number) {
      state.height = to;
      for (const run of listeners) run();
    },
  };
}

/** Cards that failed with nothing gone, three unless told: each stops Atlas, so Home shows them. */
function stuckCards(engine: FakeEngine, count = 3) {
  for (let i = 0; i < count; i++) {
    const card = {
      ...structuredClone(EMAIL),
      id: `card-${i}`,
      proposed_at: Date.now() / 1000 - 600 - i * 60,
      status: "failed" as const,
      problem: "Gmail said the address bounced.",
      stuck: true,
    };
    card.summary = `Email to sam${i}@globex.com: Pricing ${i}`;
    engine.cards.set(card.id, card);
  }
}

afterEach(() => vi.unstubAllGlobals());

describe("useShortWindow", () => {
  it("is true under 840 px tall and follows a resize", () => {
    const window = windowOf(800);
    const { result } = renderHook(() => useShortWindow());
    expect(result.current).toBe(true);
    act(() => window.resize(900));
    expect(result.current).toBe(false);
    act(() => window.resize(839));
    expect(result.current).toBe(true);
    act(() => window.resize(840));
    expect(result.current).toBe(false);
  });
});

describe("Home's Stopping Atlas on a short window", () => {
  it("is one-line rows, opening in place by a click; nothing open at first", async () => {
    windowOf(800);
    const engine = new FakeEngine();
    stuckCards(engine);
    const { user } = await openMainWindow({ engine });
    const held = await screen.findByRole("region", { name: "Stopping Atlas" });
    const rows = await within(held).findAllByRole("button", { name: /^Email to sam/ });
    expect(rows).toHaveLength(3);
    expect(held.querySelector("[data-card]")).toBeNull();
    // One line: its title, the rest in its description, and it wears the pause mark.
    expect(rows[0]).toHaveAccessibleDescription(/^Atlas is stopped on this/);
    expect(rows[0]?.querySelector('[data-icon="pause"]')).not.toBeNull();
    expect(rows[0]?.querySelectorAll(".text-meta.leading-\\[18px\\]")).toHaveLength(0);
    // The label line prints the one thing to say; nothing is lit, and no door line (R41).
    expect(held).toHaveTextContent(/and say\s*“Show me”/);
    expect(document.querySelectorAll(".dotlight")).toHaveLength(0);
    expect(
      screen.queryAllByText("“What did you do today?”").filter((e) => !e.closest("[hidden]")),
    ).toHaveLength(0);

    await user.click(rows[1] as HTMLElement);
    const open = await within(held).findByRole("region", { name: /^Email to sam1@globex.com/ });
    expect(open.closest("[data-card]")).not.toBeNull();
    // It opened in its place, between the first row and the third.
    const order = [...held.querySelectorAll("[data-need-row], [data-need]")].map(
      (e) => e.getAttribute("data-need-row") ?? `open:${e.getAttribute("data-need")}`,
    );
    expect(order).toEqual(["card:card-0", "open:card:card-1", "card:card-2"]);
    // Something is open: "Show me" is no longer offered. A card whose yes failed takes no spoken
    // verb, so it is lit as an arrival's card is: the ordinary lit card, never open and unlit (W4).
    expect(held).not.toHaveTextContent("Show me");
    await waitFor(() => expect(open.closest(".dotlight")).not.toBeNull());
    expect($arrived.get()).toBe("card-1");
  });

  it("saying “Show me” opens the first row", async () => {
    windowOf(720);
    const engine = new FakeEngine();
    stuckCards(engine);
    const { say } = await openMainWindow({ engine });
    const held = await screen.findByRole("region", { name: "Stopping Atlas" });
    await within(held).findAllByRole("button", { name: /^Email to sam/ });
    expect(phrasesSaid("Show me")).toHaveLength(1);
    const outcome = await say("Show me");
    expect(outcome.kind).toBe("acted");
    expect(
      await within(held).findByRole("region", { name: /^Email to sam0@globex.com/ }),
    ).toBeInTheDocument();
  });

  it("on a tall window, the first is its card and “Show me” is not registered", async () => {
    windowOf(900);
    const engine = new FakeEngine();
    stuckCards(engine);
    await openMainWindow({ engine });
    const held = await screen.findByRole("region", { name: "Stopping Atlas" });
    expect(await within(held).findAllByRole("region", { name: /^Email to sam/ })).toHaveLength(1);
    expect(phrasesSaid("Show me")).toHaveLength(0);
    expect(held).not.toHaveTextContent("Show me");
  });
});

// R73: a resize opens, shuts, remounts and animates nothing on Home. The window's height on
// arrival decides once whether the list starts shut; at any height it draws three at most, the open
// card among them (ESO-655).
describe("a resize after arrival", () => {
  it("leaves a list that arrived short shut, with Show me still offered", async () => {
    const window = windowOf(720);
    const engine = new FakeEngine();
    stuckCards(engine);
    await openMainWindow({ engine });
    const held = await screen.findByRole("region", { name: "Stopping Atlas" });
    await within(held).findAllByRole("button", { name: /^Email to sam/ });
    act(() => window.resize(900));
    expect(within(held).queryAllByRole("region", { name: /^Email to sam/ })).toHaveLength(0);
    expect(held).toHaveTextContent("Show me");
    expect(phrasesSaid("Show me")).toHaveLength(1);
    expect($arrived.get()).toBeNull();
    act(() => window.resize(720));
    expect(within(held).queryAllByRole("region", { name: /^Email to sam/ })).toHaveLength(0);
    expect(held).toHaveTextContent("Show me");
  });

  it("draws all three rows of a list that arrived short, at any height", async () => {
    const window = windowOf(720);
    const engine = new FakeEngine();
    stuckCards(engine);
    await openMainWindow({ engine });
    const held = await screen.findByRole("region", { name: "Stopping Atlas" });
    await within(held).findAllByRole("button", { name: /^Email to sam/ });
    act(() => window.resize(900));
    expect(within(held).getAllByRole("button", { name: /^Email to sam/ })).toHaveLength(3);
  });

  it("draws three in all beside a card that arrived open, at any height", async () => {
    const window = windowOf(900);
    const engine = new FakeEngine();
    stuckCards(engine, 4);
    await openMainWindow({ engine });
    const held = await screen.findByRole("region", { name: "Stopping Atlas" });
    expect(await within(held).findAllByRole("region", { name: /^Email to sam/ })).toHaveLength(1);
    expect(within(held).getAllByRole("button", { name: /^Email to sam/ })).toHaveLength(2);
    act(() => window.resize(720));
    expect(within(held).getAllByRole("button", { name: /^Email to sam/ })).toHaveLength(2);
  });

  it("keeps a card that arrived open the same node, open and lit, both ways", async () => {
    const window = windowOf(900);
    const engine = new FakeEngine();
    stuckCards(engine);
    await openMainWindow({ engine });
    const held = await screen.findByRole("region", { name: "Stopping Atlas" });
    const [card] = await within(held).findAllByRole("region", { name: /^Email to sam/ });
    const lit = $arrived.get();
    act(() => window.resize(720));
    const [still] = within(held).getAllByRole("region", { name: /^Email to sam/ });
    expect(still).toBe(card);
    expect($arrived.get()).toBe(lit);
    act(() => window.resize(900));
    expect(within(held).getAllByRole("region", { name: /^Email to sam/ })[0]).toBe(card);
  });

  it("keeps the words typed in an open card's field", async () => {
    const window = windowOf(900);
    const engine = new FakeEngine();
    // A draft its own work is paused on: it stops Atlas, so Home shows it open, its fields inputs.
    atlasWork(
      engine,
      "parked",
      { title: "Follow-ups" },
      { status: "waiting", wait_reason: "approval" },
    );
    engine.cards.set("draft", {
      ...structuredClone(EMAIL),
      id: "draft",
      execution_id: "parked",
      place: "approvals",
      proposed_at: Date.now() / 1000 - 600,
    });
    const { user } = await openMainWindow({ engine });
    const held = await screen.findByRole("region", { name: "Stopping Atlas" });
    const [card] = await within(held).findAllByRole("region", { name: EMAIL.summary });
    const field = card ? within(card).queryAllByRole("textbox").at(-1) : undefined;
    expect(field).toBeDefined();
    if (!field) return;
    await user.click(field);
    await user.keyboard(" kept");
    const typed = document.activeElement as HTMLTextAreaElement;
    expect(typed.value).toContain("kept");
    act(() => window.resize(720));
    act(() => window.resize(900));
    expect(typed.isConnected).toBe(true);
    expect(typed.value).toContain("kept");
  });
});

// R74: Home prints the keycaps once at every size, from one invitation computed in HomeScreen.
describe("Home's one invitation", () => {
  const invitation = () =>
    document.querySelector("[data-home-invitation]")?.getAttribute("data-home-invitation");
  const keycapPairs = () =>
    [...document.querySelectorAll("main p")].filter(
      (line) => line.querySelectorAll("kbd").length > 0 && !line.closest("[hidden]"),
    ).length;

  it("something stops Atlas on a short window: Show me, one keycap pair, at every width", async () => {
    windowOf(720);
    const engine = new FakeEngine();
    stuckCards(engine);
    await openMainWindow({ engine });
    const held = await screen.findByRole("region", { name: "Stopping Atlas" });
    await within(held).findAllByRole("button", { name: /^Email to sam/ });
    expect(invitation()).toBe("show-me");
    const hint = within(held).getByText("and say").closest("p");
    // No container gate: the hint is drawn whatever the column's width.
    expect(hint?.className).not.toMatch(/(^|\s)hidden(\s|$)/);
    expect(keycapPairs()).toBe(1);
  });

  it("something stops Atlas on a tall window: the card's words", async () => {
    windowOf(900);
    const engine = new FakeEngine();
    stuckCards(engine);
    await openMainWindow({ engine });
    const held = await screen.findByRole("region", { name: "Stopping Atlas" });
    await within(held).findAllByRole("region", { name: /^Email to sam/ });
    expect(invitation()).toBe("card");
  });

  it("nothing stops Atlas: the door line, one keycap pair", async () => {
    windowOf(720);
    const engine = new FakeEngine();
    await openMainWindow({ engine });
    await screen.findByText("“What did you do today?”");
    expect(invitation()).toBe("door");
    expect(keycapPairs()).toBe(1);
  });
});

// R75 (found live): a row opened in place holds the light (R46); opening a Stopping row of Atlas's
// own work by "Show me" takes it, so the light is one, on the opened card.
describe("the light after opening a Stopping row", () => {
  it("leaves a row opened in place for the opened work card", async () => {
    // Nothing left lit or moved by an earlier test's window.
    act(() => {
      $target.set(null);
      $inView.set(null);
      $arrived.set(null);
    });
    windowOf(720);
    const engine = new FakeEngine();
    atlasWork(
      engine,
      "lost-slack",
      {
        title: "Slack stopped letting Atlas in",
        origin: { kind: "connection", id: "conn-1" },
        stuck_reason: "Slack no longer accepts Atlas's sign-in.",
        stuck_fix: "connect",
        stuck_connector: "slack",
      },
      { status: "waiting", wait_reason: "connect" },
    );
    const { user } = await openMainWindow({ engine });
    const held = await screen.findByRole("region", { name: "Stopping Atlas" });
    const row = await within(held).findByRole("button", { name: /Slack stopped letting Atlas in/ });
    // A Finding opened in place holds the light (R46).
    act(() => pickRow("finding:wingtip"));
    expect(onRow()).toBe(true);
    // The row opens by the same path "Show me" takes (openThis).
    await user.click(row);
    await within(held).findByRole("region", { name: "Slack stopped letting Atlas in" });
    expect(onRow()).toBe(false);
    expect($target.get()).toBe("lost-slack");
    // One light, on the opened card.
    await waitFor(() => expect(document.querySelectorAll(".dotlight")).toHaveLength(1));
    expect(
      within(held)
        .getByRole("region", { name: "Slack stopped letting Atlas in" })
        .closest(".dotlight"),
    ).not.toBeNull();
  });
});
