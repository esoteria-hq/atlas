import { screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { UpcomingRun } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";

beforeEach(() => vi.useFakeTimers({ toFake: ["Date"] }));
afterEach(() => vi.useRealTimers());

const zone = "America/Los_Angeles";
const cadence = `Daily at 06:00 (${zone})`;
const morning: UpcomingRun = {
  at: Date.parse("2026-10-09T13:00:00Z") / 1000,
  routine_id: "brief:morning",
  name: "Morning brief",
  kind: "morning",
};
const market: UpcomingRun = {
  at: Date.parse("2026-10-09T14:30:00Z") / 1000,
  routine_id: "market-read",
  name: "Market read",
  kind: "routine",
};

function setMorning(engine: FakeEngine, enabled: boolean) {
  engine.morningBrief = enabled;
  engine.routines.set(morning.routine_id, {
    id: morning.routine_id,
    name: morning.name,
    instruction: "Write the morning brief.",
    trigger: null,
    timezone: zone,
    enabled,
    next_at: null,
    built_in: true,
    cadence,
    runs: [],
    skipped: [],
  });
}

it.each([
  { enabled: true, listed: true, showsNext: true },
  { enabled: false, listed: true, showsNext: false },
  { enabled: true, listed: false, showsNext: false },
])(
  "shows the Morning brief's Next only when on and listed ($enabled, $listed)",
  async ({ enabled, listed, showsNext }) => {
    vi.setSystemTime(new Date("2026-10-09T03:00:00Z"));
    const engine = new FakeEngine();
    setMorning(engine, enabled);
    engine.routines.set(market.routine_id, {
      id: market.routine_id,
      name: market.name,
      instruction: "Read the market.",
      trigger: { kind: "schedule", cron: "30 7 * * *" },
      timezone: zone,
      enabled: true,
      next_at: market.at,
      runs: [],
      skipped: [],
    });
    engine.handlers["routine.upcoming"] = (_params, { answer }) =>
      answer({
        timezone: zone,
        days: [{ date: "2026-10-09", runs: listed ? [morning, market] : [market] }],
      });

    const { user } = await openMainWindow({ engine });
    await railTo(user, "Routines");
    const coming = await screen.findByRole("region", { name: "Coming up" });
    expect(await within(coming).findByText("Tomorrow")).toBeVisible();
    if (listed) expect(coming).toHaveTextContent("6:00 amMorning brief");

    const latest = await screen.findByRole("button", { name: "Latest: Morning brief" });
    const row = latest.closest("li");
    if (!row) throw new Error("no Morning brief row");
    expect(row).toHaveTextContent(cadence);
    if (showsNext) expect(row).toHaveTextContent("· next tomorrow 6:00 am");
    else expect(row).not.toHaveTextContent(/· next/);
    if (!enabled) expect(within(row).getByText("Off")).toBeVisible();

    const yours = screen.getByRole("region", { name: "Your routines" });
    const marketButton = within(yours).getByRole("button", { name: market.name });
    expect(marketButton.closest("li")).toHaveTextContent("· next tomorrow 7:30 am");
    await user.click(marketButton);
    const marketSheet = await screen.findByRole("dialog", { name: market.name });
    expect(within(marketSheet).getByText("Tomorrow 7:30 am")).toBeVisible();
    await user.keyboard("{Escape}");

    await user.click(latest);
    const sheet = await screen.findByRole("dialog", { name: morning.name });
    expect(within(sheet).getByText(cadence)).toBeVisible();
    if (showsNext) {
      expect(within(sheet).getByText("Next")).toBeVisible();
      expect(within(sheet).getByText("Tomorrow 6:00 am")).toBeVisible();
    } else {
      expect(within(sheet).queryByText("Next")).toBeNull();
    }
    if (!enabled) expect(within(sheet).getByText("Off, reads nothing")).toBeVisible();
  },
);

it.each([
  { case: "exactly now", ms: 0, tomorrow: true, next: "today 6:00 am", count: 2 },
  {
    case: "a past run and a future run",
    ms: 30_000,
    tomorrow: true,
    next: "tomorrow 6:00 am",
    count: 1,
  },
  { case: "all brief runs in the past", ms: 60_000, tomorrow: false, next: null, count: 0 },
])(
  "matches Coming up's cached Morning brief cutoff: $case",
  async ({ ms, tomorrow, next, count }) => {
    vi.setSystemTime(new Date(morning.at * 1000 + ms));
    const engine = new FakeEngine();
    setMorning(engine, true);
    engine.handlers["routine.upcoming"] = (_params, { answer }) =>
      answer({
        timezone: zone,
        days: [
          { date: "2026-10-09", runs: [morning, market] },
          ...(tomorrow
            ? [{ date: "2026-10-10", runs: [{ ...morning, at: morning.at + 86_400 }] }]
            : []),
        ],
      });

    const { user } = await openMainWindow({ engine });
    await railTo(user, "Routines");
    const coming = await screen.findByRole("region", { name: "Coming up" });
    expect(await within(coming).findByText(market.name)).toBeVisible();
    expect(within(coming).queryAllByText(morning.name)).toHaveLength(count);
    const latest = await screen.findByRole("button", { name: `Latest: ${morning.name}` });
    const row = latest.closest("li");
    if (!row) throw new Error("no Morning brief row");
    expect(row).toHaveTextContent(cadence);
    if (next) expect(row).toHaveTextContent(`· next ${next}`);
    else expect(row).not.toHaveTextContent(/· next/);

    await user.click(latest);
    const sheet = within(await screen.findByRole("dialog", { name: morning.name }));
    if (next) {
      expect(sheet.getByText("Next")).toBeVisible();
      expect(sheet.getByText(new RegExp(`^${next}$`, "i"))).toBeVisible();
    } else {
      expect(sheet.queryByText("Next")).toBeNull();
    }
  },
);
