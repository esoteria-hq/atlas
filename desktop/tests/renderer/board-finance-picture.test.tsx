// When Finance reads the money apps (docs/adr/2026-11-18-the-round-never-reads-money-apps.md): once
// as Finance opens with a money app connected, and again only on the user's `Read again`. Never on
// a timer, on the window coming back to the front, on another area or with no money app; and
// nothing is kept, so Finance opened again reads them again.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { FinancePicture } from "../../src/contract/generated";
import { EngineClient } from "../../src/shared/engine-client";
import { STRIPE } from "./fake-catalogue";
import { connectionView } from "./fake-connections";
import type { FakeEngine } from "./fake-engine";
import { railTo, reachAtlas } from "./open-main-window";
import { engineWith, open, areaBox } from "./work-fixtures";

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

const PICTURE: FinancePicture = {
  cash: {
    amounts: [{ currency: "USD", amount_minor: 7_312_500, apps: ["Stripe"] }],
    apps: ["Stripe"],
  },
  owed_to_you: {
    amounts: [{ currency: "USD", amount_minor: 500_000, apps: ["Stripe"] }],
    apps: ["Stripe"],
  },
  overdue: { amounts: [], apps: ["Stripe"] },
  spent_this_month: { amounts: [], apps: [] },
  read_at: 1_794_000_000,
  failed: [],
  cut: [],
};

const main = () => screen.getByRole("main");
const reads = (engine: FakeEngine) =>
  engine.calls.filter((method) => method === "finance.picture").length;

function withStripe(picture: FinancePicture | null = PICTURE, { mail = true } = {}): FakeEngine {
  const engine = engineWith({ mail });
  engine.connectorEntries.push(STRIPE);
  engine.connections.push(
    connectionView("stripe-1", { provider: "stripe", address: "billing@esoteria.ai" }),
  );
  engine.money.picture = picture;
  return engine;
}

it("reads the money apps once as Finance opens, and again only on Read again", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = withStripe();
  const { user } = await open(engine, "Finance");
  await within(main()).findByRole("button", { name: "Cash, $73,125" });
  expect(reads(engine)).toBe(1);

  await act(() => vi.advanceTimersByTimeAsync(15 * 60_000));
  act(() => {
    window.dispatchEvent(new Event("focus"));
    window.dispatchEvent(new Event("online"));
    document.dispatchEvent(new Event("visibilitychange"));
  });
  await act(() => vi.advanceTimersByTimeAsync(60_000));
  expect(reads(engine)).toBe(1);

  await user.click(within(main()).getByRole("button", { name: "Read again" }));
  await waitFor(() => expect(reads(engine)).toBe(2));
  // Sixteen minutes of the window's own timers run in it, slow on a loaded machine.
}, 20_000);

it("leaves the money apps unread when a lost request turns out to have landed", async () => {
  const landed: (() => void)[] = [];
  const onLanded = EngineClient.prototype.onLanded;
  vi.spyOn(EngineClient.prototype, "onLanded").mockImplementation(function (
    this: EngineClient,
    listener: () => void,
  ) {
    landed.push(listener);
    return onLanded.call(this, listener);
  });
  const engine = withStripe();
  await open(engine, "Finance");
  await within(main()).findByRole("button", { name: "Cash, $73,125" });
  const trail = engine.calls.filter((method) => method === "trail.list").length;

  act(() => {
    for (const listener of landed) listener();
  });

  await waitFor(() =>
    expect(engine.calls.filter((method) => method === "trail.list").length).toBeGreaterThan(trail),
  );
  await act(() => new Promise((done) => setTimeout(done, 100)));
  expect(reads(engine)).toBe(1);
});

it("shows four quiet placeholders while the apps are read", async () => {
  const engine = withStripe(null);
  await open(engine, "Finance");
  await within(main()).findByRole("button", { name: "Cash, reading" });
  expect(main().querySelectorAll("[data-figure-reading]")).toHaveLength(4);
  expect(within(main()).queryByRole("button", { name: "Read again" })).toBeNull();
});

it("keeps nothing: Finance opened again reads the apps again", async () => {
  const engine = withStripe();
  const { user } = await open(engine, "Finance");
  await within(main()).findByRole("button", { name: "Cash, $73,125" });
  await railTo(user, "Sales");
  await screen.findByRole("heading", { level: 1, name: "Sales" });
  expect(reads(engine)).toBe(1);
  await railTo(user, "Finance");
  await within(main()).findByRole("button", { name: "Cash, $73,125" });
  expect(reads(engine)).toBe(2);
});

it("never reads them on another area", async () => {
  const stripe = withStripe();
  await open(stripe, "Sales");
  await within(main()).findByText("Atlas has nothing to show here yet.");
  expect(reads(stripe)).toBe(0);
});

it("reads Finance when a money app is connected even before email is connected", async () => {
  const engine = withStripe(PICTURE, { mail: false });
  engine.discovery = {
    state: "waiting",
    started_at: null,
    window_after: null,
    first_card_at: null,
    target_at: null,
    findings: [],
    accounts: [],
  };
  await open(engine, "Finance");
  await waitFor(() => expect(main().querySelector("[data-first-run]")).not.toBeNull());
  await waitFor(() => expect(reads(engine)).toBe(1));
  reachAtlas();
  expect(areaBox()).toHaveFocus();
});

it("never reads them on Finance with no money app connected", async () => {
  const none = engineWith();
  none.connectorEntries.push(STRIPE);
  none.money.picture = PICTURE;
  await open(none, "Finance");
  await within(main()).findByRole("button", { name: "Stripe" });
  expect(reads(none)).toBe(0);
  expect(within(main()).queryByRole("button", { name: /^Cash,/ })).toBeNull();
});

/** Holds each `finance.picture` until `land` answers it with `PICTURE`. */
function heldReads(engine: FakeEngine): { land: () => void } {
  const waiting: (() => void)[] = [];
  engine.handlers["finance.picture"] = (_params, { answer }) => {
    waiting.push(() => answer(structuredClone(PICTURE)));
  };
  return {
    land: () =>
      act(() => {
        for (const answer of waiting.splice(0)) answer();
      }),
  };
}

it("keeps focus on a figure as its read lands", async () => {
  const engine = withStripe(null);
  const held = heldReads(engine);
  await open(engine, "Finance");
  const reading = await within(main()).findByRole("button", { name: "Cash, reading" });
  act(() => reading.focus());

  held.land();

  const cash = await within(main()).findByRole("button", { name: "Cash, $73,125" });
  expect(document.activeElement).toBe(cash);
});

it("keeps focus on Read again while the apps are read again, and a press then reads nothing", async () => {
  const engine = withStripe();
  const { user } = await open(engine, "Finance");
  await within(main()).findByRole("button", { name: "Cash, $73,125" });
  const held = heldReads(engine);
  const again = within(main()).getByRole("button", { name: "Read again" });

  await user.click(again);
  await within(main()).findByRole("button", { name: "Reading…" });
  expect(document.activeElement).toBe(again);
  expect(again).not.toBeDisabled();
  expect(again).toHaveAttribute("aria-disabled", "true");
  await user.click(again);
  expect(reads(engine)).toBe(2);

  held.land();
  await within(main()).findByRole("button", { name: "Read again" });
  expect(document.activeElement).toBe(again);
});
