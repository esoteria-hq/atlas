// Home's Updates & Meetings sections, quick prompt chips, and click-anywhere card collapse.
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { atlasWork, routineRun } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { FakeMeetings } from "./fake-meetings";
import { EMAIL, NOW } from "./approvals-world";
import { atMidday } from "./midday";
import { openMainWindow, railTo } from "./open-main-window";

atMidday();

it("collapses an expanded card when clicking its non-interactive surface, not when clicking editable text", async () => {
  const engine = new FakeEngine();
  engine.cards.set(EMAIL.id, structuredClone(EMAIL));

  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);

  const card = await screen.findByRole("region", { name: EMAIL.summary });
  // Clicking the editable body preview opens the textarea instead of collapsing the card.
  await user.click(within(card).getByText(/Thursday at 2 works/));
  expect(within(card).getByRole("textbox", { name: "Body" })).toBeVisible();
  expect(screen.getByRole("region", { name: EMAIL.summary })).toBeInTheDocument();

  cleanup();

  // Clicking non-interactive surface on a read-only card collapses it cleanly.
  const engine2 = new FakeEngine();
  atlasWork(engine2, "work-linear", {
    title: "Atlas stopped watching Linear",
    stuck: { fix: "try_again", reason: "Linear sync paused." },
    needs_you: true,
    scheduled_at: NOW + 120,
  });
  const page2 = await openMainWindow({ engine: engine2 });
  await railTo(page2.user, /^Needs you/);

  const stuckCard = await screen.findByRole("region", { name: "Atlas stopped watching Linear" });
  await page2.user.click(within(stuckCard).getByText("Linear sync paused."));
  await waitFor(() =>
    expect(screen.queryByRole("region", { name: "Atlas stopped watching Linear" })).toBeNull(),
  );
});

it("labels Home sections Updates and Meetings without eye icons, and starts a chat from a quick prompt", async () => {
  const now = new Date();
  const soonStart = new Date(now.getTime() + 60 * 60_000).toISOString();
  const soonEnd = new Date(now.getTime() + 90 * 60_000).toISOString();
  const engine = new FakeEngine();
  routineRun(engine, "finding-1", "Deal watch", {
    title: "Acme requested updated pricing",
    communication: "Priya sent an email asking for updated pricing.",
    scheduled_at: Math.floor(now.getTime() / 1000) - 60,
  });
  const meetings = new FakeMeetings([
    {
      id: "m-1",
      title: "Daily Catch-Up",
      start: soonStart,
      end: soonEnd,
      attendees: ["akash@esoteria.ai"],
      brief: { state: "ready" },
      recording: { writeUp: { state: "absent" }, transcript: { state: "absent" } },
    },
  ]);

  const { user } = await openMainWindow({
    engine,
    served: { meetings: "engine" },
    sources: meetings.sources,
  });

  const updates = await screen.findByRole("region", { name: "Updates" });
  expect(updates.querySelector('[data-icon="eye"]')).toBeNull();
  const meetingsSection = await screen.findByRole("region", { name: "Meetings" });
  expect(meetingsSection).toHaveTextContent("Daily Catch-Up");
  expect(meetingsSection).toHaveTextContent("Brief ready");
  expect(screen.queryByRole("region", { name: "Today" })).toBeNull();

  const chip = await screen.findByRole("button", { name: "Prep for Daily Catch-Up" });
  await user.click(chip);
  expect((await engine.nextRun()).prompt).toBe("Prep for Daily Catch-Up");
});
