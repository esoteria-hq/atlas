// Home's two Today lists on the user's own clock, not this computer's.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, screen, waitFor, within } from "@testing-library/react";
import type { Meeting as EngineMeeting } from "../../src/contract/generated";
import type { CalendarMeeting } from "../../src/renderer/api/meetings";
import { routineRun } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { FakeMeetings } from "./fake-meetings";
import { did, minutesAgo, report } from "./home-today-world";
import { openMainWindow } from "./open-main-window";

const HONOLULU = async () => ({ name: "Pacific/Honolulu", from: null });

const meeting = (id: string, title: string, start: string): CalendarMeeting => ({
  id,
  title,
  start,
  end: new Date(Date.parse(start) + 30 * 60_000).toISOString(),
  attendees: ["priya@acme.com"],
  brief: { state: "absent" },
});

const engineMeeting = (title: string): EngineMeeting => ({
  id: "acme",
  title,
  start: "2027-01-01T08:00:00Z",
  end: "2027-01-01T08:30:00Z",
  attendees: ["priya@acme.com"],
  brief_state: "absent",
  write_up_state: "absent",
  transcript_state: "absent",
});

const regions = () => screen.findAllByRole("region", { name: "Updates" });

describe("Home's Today in the user's time zone", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    // 8:00 pm on Sunday, December 6 in Honolulu, while this computer's UTC clock is on Monday.
    vi.setSystemTime(new Date("2026-12-07T06:00:00Z"));
  });
  afterEach(() => vi.useRealTimers());

  it("lists the meetings left in the user's day, at their times there", async () => {
    const meetings = new FakeMeetings([
      meeting("acme", "Acme pilot review", "2026-12-07T08:00:00Z"),
      meeting("globex", "Globex early sync", "2026-12-07T12:00:00Z"),
    ]);
    await openMainWindow({
      served: { meetings: "engine" },
      sources: { ...meetings.sources, timeZone: HONOLULU },
    });

    const row = await screen.findByRole("button", { name: "10:00 pm Acme pilot review" });
    expect(row).toHaveTextContent("10:00 pm");
    expect(screen.getByText("Acme pilot review at 10:00 pm.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Globex early sync/ })).toBeNull();
  });

  it("lists what Atlas made this morning in the user's day, at its time there", async () => {
    const engine = new FakeEngine();
    report(engine, "Morning pipeline.md", "Pipeline check", 600);
    engine.trail.records = [
      did({
        id: "card:globex",
        text: "Moved Globex renewal to Negotiation in HubSpot",
        origin: "crm",
        at: minutesAgo(590),
        by: { kind: "auto_review", name: null },
      }),
    ];
    routineRun(engine, "contoso-run", "Weekly prospects", {
      title: "Contoso is ready to expand to the EU team",
      communication: "Ana Silva wrote that Contoso's EU team wants the same plan.",
      scheduled_at: minutesAgo(580),
    });
    await openMainWindow({
      engine,
      served: { meetings: "engine" },
      sources: { timeZone: HONOLULU },
    });

    const [output] = await regions();
    if (!output) throw new Error("Home has no Today");
    expect(
      await within(output).findByRole("button", { name: /^Morning pipeline/ }),
    ).toHaveTextContent("10:00 am");
    expect(within(output).getByRole("button", { name: /^Moved Globex renewal/ })).toHaveTextContent(
      "10:10 am",
    );
    expect(within(output).getByRole("button", { name: /^Contoso is ready/ })).toHaveTextContent(
      "10:20 am",
    );
  });

  it("shows a meeting changed on the user's day when this computer is already in the next month", async () => {
    // 8:00 pm on December 31 in Honolulu, already January 1 on this computer's UTC clock.
    vi.setSystemTime(new Date("2027-01-01T06:00:00Z"));
    const engine = new FakeEngine();
    engine.pages.follows = ["calendar"];
    engine.calendar.meetings = [engineMeeting("Acme pilot review")];
    await openMainWindow({
      engine,
      served: { meetings: "engine" },
      sources: { timeZone: HONOLULU },
    });
    await screen.findByRole("button", { name: "10:00 pm Acme pilot review" });

    engine.calendar.meetings = [engineMeeting("Acme renewal review")];
    act(() => engine.pages.changed(["calendar"]));

    expect(
      await screen.findByRole("button", { name: "10:00 pm Acme renewal review" }),
    ).toBeInTheDocument();
  });

  it("keeps a Finding the user read today read when their time zone is read after the cards", async () => {
    const engine = new FakeEngine();
    routineRun(engine, "contoso-run", "Weekly prospects", {
      title: "Contoso is ready to expand to the EU team",
      communication: "Ana Silva wrote that Contoso's EU team wants the same plan.",
      scheduled_at: minutesAgo(30),
    });
    localStorage.setItem(
      "atlas.home.found-today",
      JSON.stringify({ day: "2026-12-06", found: {}, read: ["contoso-run"], gone: [] }),
    );
    const late = () =>
      new Promise<{ name: string; from: null }>((resolve) =>
        setTimeout(() => resolve({ name: "Pacific/Honolulu", from: null }), 500),
      );
    await openMainWindow({ engine, served: { meetings: "engine" }, sources: { timeZone: late } });

    const row = () => screen.getByRole("button", { name: /^Contoso is ready/ });
    await waitFor(() => expect(row()).toHaveTextContent("7:30 pm"), { timeout: 3000 });
    expect(row()).toBe(
      screen.getByRole("button", { name: "Contoso is ready to expand to the EU team" }),
    );
  });
});
