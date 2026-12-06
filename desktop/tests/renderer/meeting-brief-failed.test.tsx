// A meeting's brief or write-up Atlas couldn't write says so on its tab, with Try again.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 9, 10, 8));
});
afterEach(() => vi.useRealTimers());

function engineWithMeeting() {
  const engine = new FakeEngine();
  engine.calendar.accounts = [{ id: "rep", address: "rep@example.com", provider: "google" }];
  engine.calendar.meetings = [
    {
      id: "buyer",
      title: "Buyer call",
      start: new Date(2026, 9, 10, 9).toISOString(),
      end: new Date(2026, 9, 10, 10).toISOString(),
      attendees: ["buyer@acme.com"],
      transcript_state: "ready",
      briefs_enabled: true,
      brief_state: "absent",
      write_up_state: "absent",
    },
  ];
  return engine;
}

it("a brief Atlas couldn't write says so on the Brief tab and tries again", async () => {
  const engine = engineWithMeeting();
  const meeting = engine.calendar.meetings[0];
  if (!meeting) throw new Error("Missing test meeting");
  meeting.brief_state = "failed";
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: /Open the meeting/ }));
  const brief = within(await screen.findByRole("region", { name: "Brief" }));
  expect(await brief.findByText("Atlas couldn't write this brief.")).toBeVisible();
  expect(brief.queryByText(/Atlas writes it/)).not.toBeInTheDocument();
  await user.click(brief.getByRole("button", { name: "Try again" }));
  await waitFor(() =>
    expect(engine.requests.find((r) => r.method === "brief.generate")?.params).toEqual({
      kind: "pre",
      meeting_id: "buyer",
    }),
  );
  expect(await brief.findByText(/Atlas is writing it/)).toBeVisible();
});

it("a write-up Atlas couldn't write says so on the Write-up tab and tries again", async () => {
  vi.setSystemTime(new Date(2026, 9, 10, 11));
  const engine = engineWithMeeting();
  const meeting = engine.calendar.meetings[0];
  if (!meeting) throw new Error("Missing test meeting");
  meeting.write_up_state = "failed";
  engine.calendar.records.set("buyer", {
    id: "take",
    meeting_id: "buyer",
    title: "Buyer call",
    state: "ready",
    started_at: meeting.start,
    ended_at: meeting.end,
    turns: [{ at_sec: 12, speaker: "You", text: "I'll send the price by Friday." }],
  });
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: /Open the meeting/ }));
  const writeUp = within(await screen.findByRole("region", { name: "Write-up" }));
  expect(await writeUp.findByText("Atlas couldn't write this meeting up.")).toBeVisible();
  expect(writeUp.queryByText(/Nothing was recorded/)).not.toBeInTheDocument();
  await user.click(writeUp.getByRole("button", { name: "Try again" }));
  await waitFor(() =>
    expect(engine.requests.find((r) => r.method === "write_up.rewrite")?.params).toEqual({
      recording_id: "take",
    }),
  );
  expect(await writeUp.findByText("Atlas is writing it up from the recording.")).toBeVisible();
});
