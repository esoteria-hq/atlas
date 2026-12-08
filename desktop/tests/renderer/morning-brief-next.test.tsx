import { screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { UpcomingRun } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { atMidday } from "./midday";
import { openMainWindow, railTo } from "./open-main-window";

atMidday();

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

it.each([
  { enabled: true, listed: true, showsNext: true },
  { enabled: false, listed: true, showsNext: false },
  { enabled: true, listed: false, showsNext: false },
])(
  "shows the Morning brief's Next only when on and listed ($enabled, $listed)",
  async ({ enabled, listed, showsNext }) => {
    vi.setSystemTime(new Date("2026-10-09T03:00:00Z"));
    const engine = new FakeEngine();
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
