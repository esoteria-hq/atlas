// Actual engine routine and task state rendered through the main window.
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import type { TaskView } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, statuses } from "./open-main-window";
import { atMidday } from "./midday";

atMidday();

async function rowNamed(name: string): Promise<HTMLElement> {
  const yours = await screen.findByRole("region", { name: "Your routines" });
  const row = (await within(yours).findByRole("button", { name })).closest("li");
  if (!row) throw new Error(`no row for ${name}`);
  return row;
}

const screens = vi.hoisted(() => ({ made: 0 }));
vi.mock("../../src/renderer/store/screen", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../src/renderer/store/screen")>();
  return {
    ...actual,
    createScreen: (...args: Parameters<typeof actual.createScreen>) => {
      screens.made++;
      return actual.createScreen(...args);
    },
  };
});

it("shows why Atlas created a routine and its retained origin", async () => {
  const engine = new FakeEngine();
  engine.routines.set("invoice-reminder", {
    id: "invoice-reminder",
    name: "Invoice reminder",
    instruction: "Remind me about invoice 123",
    trigger: null,
    timezone: "UTC",
    enabled: true,
    next_at: 1800000000,
    automation: {
      subject: "invoice:123",
      reason: "The invoice needs attention tomorrow",
      goal: "Handle invoice 123",
      explicit_timing: true,
      completion_condition: "Reminder delivered",
      unbounded: false,
      state: "active",
      origins: [
        {
          creator_task_id: "creator",
          owner_task_id: "creator",
          source_routine_id: null,
          request: "Remind me about invoice 123 tomorrow",
          trigger: "chat",
          created_at: 1799990000,
        },
      ],
    },
    runs: [],
    skipped: [],
  });
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Routines");
  await user.click(await screen.findByRole("button", { name: /^Invoice reminder/ }));
  expect(await screen.findByText("The invoice needs attention tomorrow")).toBeInTheDocument();
  expect(screen.getByText("Remind me about invoice 123 tomorrow")).toBeInTheDocument();
  expect(screen.getByText("Reminder delivered")).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Stop this goal" }));
  await waitFor(() => expect(screen.getByText("stopped")).toBeInTheDocument());
  expect(screen.queryByRole("button", { name: "Resume routine" })).not.toBeInTheDocument();
});

it("shows an engine budget wait as waiting rather than a skipped run", async () => {
  const engine = new FakeEngine();
  engine.routines.set("renewal", {
    skipped: [],
    id: "renewal",
    name: "Renewal research",
    instruction: "Research Acme renewals",
    trigger: { kind: "schedule", cron: "0 9 * * *", timezone: "UTC" },
    timezone: "UTC",
    enabled: true,
    next_at: 1800000000,
    runs: [
      {
        steps: [],
        id: "task",
        session_id: "routine-session",
        instruction: "Research Acme renewals",
        parent_id: null,
        status: "waiting",
        wait_reason: "budget",
        result: "",
        stop_requested: false,
        iterations: 1,
        spent_usd: 0.9,
        created_at: Date.now() / 1000,
        updated_at: Date.now() / 1000,
      },
    ],
  });
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Routines");
  await screen.findByText("Renewal research");
  expect(await screen.findByText(/paused at its spending limit/i)).toBeInTheDocument();
  expect(screen.queryByText(/budget/)).toBeNull();
  expect(engine.calls).toContain("routine.list");
});

it("a queued run's row says when it ran, without leaving the page (live 2026-11-03)", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  try {
    const engine = new FakeEngine();
    const run = {
      steps: [],
      id: "tip-run",
      session_id: "routine-session",
      instruction: "Write one cold-call opener tip",
      parent_id: null,
      status: "ready" as const,
      wait_reason: null,
      result: "",
      stop_requested: false,
      iterations: 0,
      spent_usd: 0,
      created_at: Date.now() / 1000,
      updated_at: Date.now() / 1000,
    };
    engine.routines.set("tip", {
      skipped: [],
      id: "tip",
      name: "Weekday cold-call opener tip",
      instruction: "Write one cold-call opener tip",
      trigger: { kind: "schedule", cron: "0 9 * * 1-5", timezone: "UTC" },
      timezone: "UTC",
      enabled: true,
      next_at: 1800000000,
      runs: [run],
    });
    const { user } = await openMainWindow({ engine });
    await railTo(user, "Routines");
    expect(await screen.findByText(/queued/)).toBeInTheDocument();

    Object.assign(run, { status: "completed", result: "Open with their last post." });
    await vi.advanceTimersByTimeAsync(5_000);

    expect(await screen.findByText(/Last run .* Open with their last post/)).toBeInTheDocument();
  } finally {
    vi.useRealTimers();
  }
});

const COLD = {
  id: "deals-gone-cold",
  area: "sales" as const,
  name: "Deals gone cold",
  what: "finds the open deals whose people went quiet and drafts a check-in for each",
  cadence: "every Monday at 9 am",
  evidence: "Contoso renewal has gone quiet: you and Elena Ruiz last wrote 14 days ago.",
  turns_on: null,
};
const OWED = {
  id: "replies-i-owe",
  area: "sales" as const,
  name: "Replies I owe",
  what: "lists who is waiting on your reply and what you promised, with a draft for each",
  cadence: "every weekday at 8 am",
  evidence: "Elena Ruiz and Kai Moto are waiting on your reply.",
  turns_on: null,
};

it("shows the engine's suggestions with their evidence; Add saves one, Not now has Undo", async () => {
  const engine = new FakeEngine();
  engine.work.suggestions = [COLD, OWED];
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Routines");
  const offer = await screen.findByRole("article", { name: "Deals gone cold" });
  expect(within(offer).getByText(COLD.evidence)).toBeInTheDocument();
  expect(within(offer).getByText("Would run every Monday at 9 am")).toBeInTheDocument();

  await user.click(within(offer).getByRole("button", { name: "Add routine" }));
  await waitFor(() =>
    expect(statuses().some((said) => said?.startsWith("Added Deals gone cold."))).toBe(true),
  );
  const yours = screen.getByRole("region", { name: "Your routines" });
  expect(within(yours).getByRole("button", { name: "Deals gone cold" })).toBeInTheDocument();
  expect(screen.queryByRole("article", { name: "Deals gone cold" })).toBeNull();

  const owed = await screen.findByRole("article", { name: "Replies I owe" });
  await user.click(within(owed).getByRole("button", { name: "Not now" }));
  await waitFor(() => expect(screen.queryByRole("article", { name: "Replies I owe" })).toBeNull());
  await user.click(
    screen.getByRole("button", {
      name: "Undo: Dismissed Replies I owe. Atlas won't suggest it again for 30 days",
    }),
  );
  expect(await screen.findByRole("article", { name: "Replies I owe" })).toBeInTheDocument();
  expect(engine.requests.filter((r) => r.method.startsWith("routine.suggestion_"))).toEqual([
    expect.objectContaining({
      method: "routine.suggestion_add",
      params: { suggestion_id: "deals-gone-cold" },
    }),
    expect.objectContaining({
      method: "routine.suggestion_dismiss",
      params: { suggestion_id: "replies-i-owe" },
    }),
    expect.objectContaining({
      method: "routine.suggestion_restore",
      params: { suggestion_id: "replies-i-owe" },
    }),
  ]);
});

it("adding a suggestion that stands for a built-in routine says it is on again", async () => {
  const engine = new FakeEngine();
  engine.work.suggestions = [
    {
      id: "brief-before-meetings",
      area: "operations",
      name: "Brief before every external meeting",
      what: "turns pre-meeting briefs back on",
      cadence: "a day before each meeting",
      evidence:
        "Pre-meeting briefs are off, and you have 1 meeting with people outside your company this week.",
      turns_on: "brief:pre",
    },
  ];
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Routines");
  const offer = await screen.findByRole("article", { name: "Brief before every external meeting" });
  await user.click(within(offer).getByRole("button", { name: "Add routine" }));
  await waitFor(() =>
    expect(statuses()).toContain(
      "Brief before every external meeting is on: it runs a day before each meeting.",
    ),
  );
});

it("a built-in brief's sheet says what it does in the rep's words and offers no Edit", async () => {
  const engine = new FakeEngine();
  engine.routines.set("brief:morning", {
    skipped: [],
    id: "brief:morning",
    name: "Morning brief",
    instruction: "Use the current morning-brief skill to prepare the rep's brief.",
    trigger: null,
    timezone: "UTC",
    enabled: true,
    next_at: null,
    built_in: true,
    cadence: "Daily at 06:00 (UTC)",
    runs: [],
  });
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Routines");
  await user.click(await screen.findByRole("button", { name: "Latest: Morning brief" }));

  const sheet = await screen.findByRole("dialog", { name: "Morning brief" });
  expect(sheet).toHaveTextContent("What needs you, each morning.");
  expect(sheet).not.toHaveTextContent(/skill|the rep's/);
  expect(sheet).toHaveTextContent("Each brief lands on Home, under Today.");
  expect(within(sheet).queryByRole("button", { name: "Edit" })).toBeNull();
  expect(within(sheet).getByRole("button", { name: "Run it now" })).toBeInTheDocument();
});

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
    engine.routines.set("brief:morning", {
      skipped: [],
      id: "brief:morning",
      name: "Morning brief",
      trigger: null,
      timezone: "America/Los_Angeles",
      enabled,
      next_at: null,
      built_in: true,
      cadence: "Daily at 06:00 (America/Los_Angeles)",
      runs: [],
    });
    const next = Date.parse("2026-10-09T14:30:00Z") / 1000;
    engine.routines.set("market-read", {
      skipped: [],
      id: "market-read",
      name: "Market read",
      trigger: { kind: "schedule", cron: "30 7 * * *" },
      timezone: "America/Los_Angeles",
      enabled: true,
      next_at: next,
      runs: [],
    });
    engine.handlers["routine.upcoming"] = (_params, { answer }) =>
      answer({
        timezone: "America/Los_Angeles",
        days: [
          {
            date: "2026-10-09",
            runs: [
              ...(listed
                ? [
                    {
                      at: Date.parse("2026-10-09T13:00:00Z") / 1000,
                      routine_id: "brief:morning",
                      name: "Morning brief",
                      kind: "morning" as const,
                    },
                  ]
                : []),
              { at: next, routine_id: "market-read", name: "Market read", kind: "routine" },
            ],
          },
        ],
      });

    const { user } = await openMainWindow({ engine });
    await railTo(user, "Routines");
    const coming = await screen.findByRole("region", { name: "Coming up" });
    expect(await within(coming).findByText("Tomorrow")).toBeVisible();
    if (listed) expect(coming).toHaveTextContent("6:00 amMorning brief");

    const latest = await screen.findByRole("button", { name: "Latest: Morning brief" });
    const row = latest.closest("li");
    if (!row) throw new Error("no Morning brief row");
    expect(row).toHaveTextContent("Daily at 06:00 (America/Los_Angeles)");
    if (showsNext) expect(row).toHaveTextContent("· next tomorrow 6:00 am");
    else expect(row).not.toHaveTextContent(/· next/);
    if (!enabled) expect(within(row).getByText("Off")).toBeVisible();

    const market = await rowNamed("Market read");
    expect(market).toHaveTextContent("· next tomorrow 7:30 am");
    await user.click(within(market).getByRole("button", { name: "Market read" }));
    const marketSheet = await screen.findByRole("dialog", { name: "Market read" });
    expect(within(marketSheet).getByText("Tomorrow 7:30 am")).toBeVisible();
    await user.keyboard("{Escape}");

    await user.click(latest);
    const sheet = await screen.findByRole("dialog", { name: "Morning brief" });
    expect(within(sheet).getByText("Daily at 06:00 (America/Los_Angeles)")).toBeVisible();
    if (showsNext) {
      expect(within(sheet).getByText("Next")).toBeVisible();
      expect(within(sheet).getByText("Tomorrow 6:00 am")).toBeVisible();
    } else {
      expect(within(sheet).queryByText("Next")).toBeNull();
    }
    if (!enabled) expect(within(sheet).getByText("Off, reads nothing")).toBeVisible();
  },
);

it("a routine's schedule reads in words, never as the clock's code", async () => {
  const engine = new FakeEngine();
  engine.routines.set("tips", {
    skipped: [],
    id: "tips",
    name: "Cold-call opener tip",
    instruction: "Give me one cold-call opener tip",
    trigger: { kind: "schedule", cron: "0 16 * * 5", timezone: "UTC" },
    timezone: "UTC",
    enabled: true,
    next_at: 1800000000,
    runs: [],
  });
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Routines");
  const row = await rowNamed("Cold-call opener tip");
  expect(row).toHaveTextContent(/every Friday at 4 pm/i);
  expect(row).not.toHaveTextContent("* *");
});

it("a routine's row names the area the engine placed it in, and none where it placed it in none", async () => {
  const engine = new FakeEngine();
  const tips = {
    skipped: [],
    instruction: "Give me one cold-call opener tip",
    trigger: { kind: "schedule" as const, cron: "0 16 * * 5", timezone: "UTC" },
    timezone: "UTC",
    enabled: true,
    next_at: 1800000000,
    runs: [],
  };
  engine.routines.set("tips", { ...tips, id: "tips", name: "Cold-call opener tip", area: "sales" });
  engine.routines.set("notes", { ...tips, id: "notes", name: "Desk notes" });
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Routines");
  expect(within(await rowNamed("Cold-call opener tip")).getByText("Sales")).toBeVisible();
  expect(await rowNamed("Desk notes")).not.toHaveTextContent(/Sales|Operations|Finance/);
});

it("Coming up says each day and time in the user's own time zone, not this computer's", async () => {
  // 8 pm on Thursday in Los Angeles; Friday 3 am on this computer's clock (UTC).
  vi.setSystemTime(new Date("2026-10-09T03:00:00Z"));
  const engine = new FakeEngine();
  const run = (name: string, at: string) => ({
    at: Date.parse(at) / 1000,
    routine_id: name,
    name,
    kind: "routine" as const,
  });
  engine.handlers["routine.upcoming"] = (_params, { answer }) =>
    answer({
      timezone: "America/Los_Angeles",
      days: [
        { date: "2026-10-08", runs: [run("Evening wrap", "2026-10-09T03:30:00Z")] },
        { date: "2026-10-09", runs: [run("Market read", "2026-10-09T14:30:00Z")] },
      ],
    });
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Routines");

  const coming = await screen.findByRole("region", { name: "Coming up" });
  const days = within(coming)
    .getAllByRole("listitem")
    .filter((item) => item.parentElement?.tagName === "OL");
  expect(days.map((day) => day.firstElementChild?.textContent)).toEqual(["Today", "Tomorrow"]);
  expect(days[0]).toHaveTextContent("8:30 pmEvening wrap");
  expect(days[1]).toHaveTextContent("7:30 amMarket read");
});

it("the page says every engine time in the user's own time zone, not this computer's", async () => {
  // 8 pm on Thursday in Los Angeles; Friday 3 am on this computer's clock (UTC).
  vi.setSystemTime(new Date("2026-10-09T03:00:00Z"));
  const at = (iso: string) => Date.parse(iso) / 1000;
  const engine = new FakeEngine();
  const settings = engine.handlers["brief.settings"];
  engine.handlers["brief.settings"] = (params, reply) =>
    settings?.(params, {
      ...reply,
      answer: (value) => reply.answer({ ...value, timezone: "America/Los_Angeles" }),
    });
  engine.work.suggestions = [{ ...COLD, next_at: at("2026-10-09T09:00:00Z") }];
  engine.routines.set("market-read", {
    skipped: [],
    id: "market-read",
    name: "Market read",
    instruction: "Read the market",
    trigger: { kind: "schedule", cron: "30 7 * * *" },
    timezone: "America/Los_Angeles",
    enabled: true,
    next_at: at("2026-10-09T14:30:00Z"),
    runs: [],
  });
  builtInBrief(engine, "post", "Post-meeting brief");
  const post = engine.routines.get("brief:post");
  if (post) post.skipped = [{ at: at("2026-10-08T15:00:00Z"), reason: "Nothing to write up." }];
  engine.handlers["routine.upcoming"] = (_params, { answer }) =>
    answer({
      timezone: "America/Los_Angeles",
      days: [
        {
          date: "2026-10-09",
          runs: [
            {
              at: at("2026-10-09T14:30:00Z"),
              routine_id: "market-read",
              name: "Market read",
              kind: "routine",
            },
          ],
        },
      ],
    });
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Routines");

  const offer = await screen.findByRole("article", { name: "Deals gone cold" });
  expect(offer).toHaveTextContent("Would run every Monday at 9 am · first tomorrow 2:00 am");
  expect(await screen.findByText(/next is Market read, tomorrow 7:30 am/)).toBeInTheDocument();
  expect(await rowNamed("Market read")).toHaveTextContent("tomorrow 7:30 am");
  const own = screen.getByRole("region", { name: "Atlas's own" });
  expect(within(own).getByText(/^Last run today 8:00 am/)).toBeInTheDocument();
});

function builtInBrief(engine: FakeEngine, kind: "pre" | "post", name: string) {
  engine.routines.set(`brief:${kind}`, {
    skipped: [],
    id: `brief:${kind}`,
    name,
    instruction: "Use the current meeting-brief skill to prepare the rep's brief.",
    trigger: null,
    timezone: "UTC",
    enabled: true,
    next_at: null,
    built_in: true,
    runs: [],
  });
}

function meetingInTwoDays(engine: FakeEngine, title: string, guest: string) {
  const start = Date.now() + 2 * 86_400_000;
  engine.calendar.accounts = [{ id: "rep", address: "rep@example.com", provider: "google" }];
  engine.calendar.meetings = [
    {
      id: title,
      title,
      start: new Date(start).toISOString(),
      end: new Date(start + 3_600_000).toISOString(),
      attendees: ["rep@example.com", guest],
      transcript_state: "absent",
      brief_state: "absent",
      write_up_state: "absent",
    },
  ];
}

async function runItNow(engine: FakeEngine, name: string) {
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Routines");
  await user.click(await screen.findByRole("button", { name: `Latest: ${name}` }));
  const sheet = await screen.findByRole("dialog", { name });
  await user.click(within(sheet).getByRole("button", { name: "Run it now" }));
  return sheet;
}

it("a pre-meeting brief's Run it now prepares the next meeting with outside guests", async () => {
  const engine = new FakeEngine();
  builtInBrief(engine, "pre", "Pre-meeting brief");
  meetingInTwoDays(engine, "Acme renewal", "priya@acme.com");
  await runItNow(engine, "Pre-meeting brief");

  await waitFor(() =>
    expect(statuses()).toContain(
      "Writing Pre-meeting brief now. It appears on Home under Today and in Documents.",
    ),
  );
});

it.each([
  ["pre", "Pre-meeting brief", "You have no meeting with outside guests in the next 7 days."],
  ["post", "Post-meeting brief", "You have no recorded meeting to write up yet."],
] as const)(
  "with nothing to run on, the %s brief's Run it now gives way to Atlas's sentence",
  async (kind, name, said) => {
    const engine = new FakeEngine();
    builtInBrief(engine, kind, name);
    meetingInTwoDays(engine, "Team standup", "ana@example.com");
    const sheet = await runItNow(engine, name);

    expect(await within(sheet).findByText(said)).toBeInTheDocument();
    expect(within(sheet).queryByRole("button", { name: "Run it now" })).toBeNull();
    expect(statuses().join(" ")).not.toContain("couldn't start");
  },
);

it("with no calendar, a pre-meeting brief's Run it now is a Connect card for the calendar", async () => {
  const engine = new FakeEngine();
  builtInBrief(engine, "pre", "Pre-meeting brief");
  engine.providers.push("google");
  const sheet = await runItNow(engine, "Pre-meeting brief");

  const connect = within(await within(sheet).findByRole("region", { name: "Connect Google" }));
  expect(
    connect.getByText("Connect your calendar so Atlas can find your next meeting."),
  ).toBeVisible();
  expect(connect.getByText("Answer")).toBeVisible();
  await userEvent.click(connect.getByRole("button", { name: "Connect" }));
  expect(await screen.findByRole("dialog", { name: /Google/ })).toBeVisible();
});

it("a write-up's Run it now writes the latest recorded meeting up again", async () => {
  const engine = new FakeEngine();
  builtInBrief(engine, "post", "Post-meeting brief");
  engine.calendar.records.set("acme", {
    id: "take",
    meeting_id: "acme",
    title: "Acme renewal",
    state: "ready",
    started_at: new Date(Date.now() - 86_400_000).toISOString(),
    ended_at: new Date(Date.now() - 82_800_000).toISOString(),
    turns: [],
  });
  await runItNow(engine, "Post-meeting brief");

  await waitFor(() =>
    expect(statuses()).toContain(
      "Writing Post-meeting brief now. It appears on Home under Today and in Documents.",
    ),
  );
});

it("a refused Run it now says the engine's reason", async () => {
  const engine = new FakeEngine();
  builtInBrief(engine, "pre", "Pre-meeting brief");
  meetingInTwoDays(engine, "Acme renewal", "priya@acme.com");
  engine.calendar.problem = "Atlas couldn't read your connected calendar.";
  await runItNow(engine, "Pre-meeting brief");

  await waitFor(() =>
    expect(statuses()).toContain("Atlas couldn't read your calendar just now. Try again shortly."),
  );
});

it("a routine's sheet shows its name, what it does in the user's words, when it runs with the pages it watches and its end, never its instruction", async () => {
  const engine = new FakeEngine();
  engine.routines.set("pricing", {
    skipped: [],
    id: "pricing",
    name: "Acme pricing",
    instruction: "Tell Rowan when Acme's pricing changes, and by how much.",
    description: "Tells you when Acme's pricing changes, and by how much.",
    trigger: {
      kind: "schedule",
      cron: "0 9 * * *",
      watches: [{ kind: "page", url: "https://acme.com/pricing" }],
    },
    ends_at: Date.UTC(2030, 2, 17, 12) / 1000,
    timezone: "UTC",
    enabled: true,
    next_at: 1800000000,
    runs: [],
  });
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Routines");
  await user.click(await screen.findByRole("button", { name: /^Acme pricing/ }));

  const sheet = await screen.findByRole("dialog", { name: "Acme pricing" });
  expect(sheet).toHaveTextContent("Tells you when Acme's pricing changes, and by how much.");
  expect(sheet).not.toHaveTextContent("Tell Rowan");
  expect(sheet).toHaveTextContent(/Every day at 9 am, watching acme\.com\/pricing/);
  expect(sheet).toHaveTextContent("Mar 17, 2030");
});

it("a routine watching the web for a topic names the topic it watches for", async () => {
  const engine = new FakeEngine();
  engine.routines.set("acme-funding", {
    skipped: [],
    id: "acme-funding",
    name: "Acme funding",
    instruction: "Tell Rowan when Acme raises money.",
    description: "Tells you when Acme raises money.",
    trigger: {
      kind: "schedule",
      cron: "0 9 * * *",
      watches: [{ kind: "web", query: "Acme funding round", looking_for: "", domains: [] }],
    },
    timezone: "UTC",
    enabled: true,
    next_at: 1800000000,
    runs: [],
  });
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Routines");
  await user.click(await screen.findByRole("button", { name: /^Acme funding/ }));

  const sheet = await screen.findByRole("dialog", { name: "Acme funding" });
  expect(sheet).toHaveTextContent(/Every day at 9 am, watching the web for “Acme funding round”/);
});

it("a routine the engine says is stuck shows its reason and fix on its card", async () => {
  const engine = new FakeEngine();
  engine.routines.set("pipeline", {
    id: "pipeline",
    name: "Pipeline review",
    instruction: "Review my pipeline",
    trigger: { kind: "schedule", cron: "0 9 * * 1", timezone: "UTC" },
    timezone: "UTC",
    enabled: true,
    next_at: 1800000000,
    stuck: { reason: "HubSpot refused Atlas's sign-in.", fix: "try_again", connector: null },
    runs: [],
    skipped: [],
  });
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Routines");
  const card = await rowNamed("Pipeline review");
  expect(within(card).getByText("Stuck: HubSpot refused Atlas's sign-in.")).toBeInTheDocument();
  expect(within(card).getByRole("button", { name: "Try again" })).toBeInTheDocument();
});

it("Try again on a stuck routine asks the engine to fix it, and its card says so", async () => {
  const engine = new FakeEngine();
  engine.routines.set("pipeline", {
    id: "pipeline",
    name: "Pipeline review",
    instruction: "Review my pipeline",
    trigger: { kind: "schedule", cron: "0 9 * * 1", timezone: "UTC" },
    timezone: "UTC",
    enabled: true,
    next_at: 1800000000,
    stuck: { reason: "HubSpot didn't answer.", fix: "try_again", connector: null },
    runs: [],
    skipped: [],
  });
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Routines");
  const card = await rowNamed("Pipeline review");
  await user.click(within(card).getByRole("button", { name: "Try again" }));
  await waitFor(() => expect(within(card).queryByText(/^Stuck:/)).toBeNull());
  expect(screen.queryByText(/^Stuck:/)).toBeNull();
  expect(engine.routines.get("pipeline")?.stuck).toBeNull();
  expect(await screen.findByText("Pipeline review runs again now.")).toBeInTheDocument();
});

it("Take over on a stuck routine first makes its screen, and Hand back tries it again", async () => {
  const engine = new FakeEngine();
  engine.routines.set("pipeline", {
    id: "pipeline",
    name: "Pipeline review",
    instruction: "Review my pipeline",
    trigger: { kind: "schedule", cron: "0 9 * * 1", timezone: "UTC" },
    timezone: "UTC",
    enabled: true,
    next_at: 1800000000,
    stuck: { reason: "HubSpot asked Atlas to sign in again.", fix: "take_over", connector: null },
    runs: [],
    skipped: [],
  });
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Routines");
  const card = await rowNamed("Pipeline review");
  const before = screens.made;
  expect(within(card).queryByRole("complementary", { name: "Screen" })).toBeNull();
  await user.click(within(card).getByRole("button", { name: "Take over" }));

  expect(screens.made).toBe(before + 1);
  expect(engine.screenControl).toEqual([{ asked: "take_over", session: null }]);
  const computer = within(await within(card).findByRole("complementary", { name: "Screen" }));
  expect(engine.requests.some((r) => r.method === "routine.fix")).toBe(false);
  await user.click(computer.getByRole("button", { name: "Hand back" }));

  await waitFor(() => expect(engine.routines.get("pipeline")?.stuck).toBeNull());
  expect(engine.screenControl.at(-1)).toMatchObject({ asked: "hand_back" });
});

it("an answer to a stuck routine's question says it runs once Atlas has written it in", async () => {
  const engine = new FakeEngine();
  engine.routines.set("kofi", {
    id: "kofi",
    name: "Kofi reply watch",
    instruction: "Watch for Kofi's reply",
    trigger: { kind: "schedule", cron: "0 9 * * 1", timezone: "UTC" },
    timezone: "UTC",
    enabled: true,
    next_at: 1800000000,
    stuck: {
      reason: "You have two Gmail accounts connected.",
      fix: "answer",
      connector: null,
      question: "Which of your two Gmail accounts should I watch?",
    },
    runs: [],
    skipped: [],
  });
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Routines");
  const card = await rowNamed("Kofi reply watch");
  await user.type(
    within(card).getByRole("textbox", { name: "Which of your two Gmail accounts should I watch?" }),
    "The work one",
  );
  await user.click(within(card).getByRole("button", { name: "Answer" }));

  expect(
    await screen.findByText("Kofi reply watch runs again once Atlas adds your answer to it."),
  ).toBeInTheDocument();
});

it("a routine's runs are rows in their own words: a cut one opens in place, and only one waiting for the user has Review", async () => {
  const engine = new FakeEngine();
  const now = Date.now() / 1000;
  const run = (id: string, at: number, over: Partial<TaskView> = {}): TaskView => ({
    steps: [],
    id,
    session_id: `${id}-session`,
    instruction: "Go through the unread mail in Rowan's Gmail inbox.",
    parent_id: null,
    status: "completed",
    wait_reason: null,
    result: "",
    stop_requested: false,
    iterations: 1,
    spent_usd: 0,
    created_at: at,
    updated_at: at,
    ...over,
  });
  const found =
    "Priya Shah asked to move Thursday's pilot review to Friday morning. Marcus Lee wants the " +
    "renewal order form before his Wednesday call. Elena Ruiz sent the signed NDA back.";
  const waiting = run("draft-run", now - 7200, {
    status: "waiting",
    wait_reason: "answer",
    result: "Which address should the reply to Nina go to?",
  });
  engine.tasks.set(waiting.id, waiting);
  engine.executions.set(waiting.id, {
    id: waiting.id,
    routine_id: "digest",
    origin: { kind: "routine", id: "digest" },
    title: "Weekday unread mail digest",
    scheduled_at: now - 7200,
    task: waiting,
    needs_you: true,
    files: [],
    followups: [],
    discussion: [],
    category: "answer",
  });
  engine.routines.set("digest", {
    skipped: [],
    id: "digest",
    name: "Weekday unread mail digest",
    instruction: "Go through the unread mail in Rowan's Gmail inbox. Results go to Rowan.",
    description: "Picks out the unread emails from real people in your Gmail.",
    trigger: { kind: "schedule", cron: "0 9 * * 1-5" },
    timezone: "UTC",
    enabled: true,
    next_at: 1800000000,
    checks: [{ task_id: "quiet-run", at: now - 60, outcome: "quiet" }],
    run_words: {
      "quiet-run": { heading: null, text: "Only newsletters since yesterday." },
      "found-run": { heading: "3 emails worth a look", text: found },
    },
    runs: [
      run("quiet-run", now - 60, { result: "Only newsletters since yesterday." }),
      run("found-run", now - 3600, { result: found }),
      waiting,
    ],
  });
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Routines");
  const card = await screen.findByRole("button", { name: "Weekday unread mail digest" });
  expect(card).toHaveAccessibleDescription(
    /Picks out the unread emails from real people in your Gmail\..*Last run today .* · nothing new/,
  );
  expect(card).not.toHaveTextContent(/Last run|nothing new/);
  expect(card).not.toHaveAccessibleDescription(/Rowan's Gmail inbox/);
  await user.click(card);

  const sheet = await screen.findByRole("dialog", { name: "Weekday unread mail digest" });
  expect(sheet).not.toHaveTextContent("Rowan's Gmail inbox");
  const runs = within(sheet).getByRole("list", { name: "Recent runs" });
  expect(runs).toHaveTextContent("· Nothing new");
  expect(runs).toHaveTextContent("· 3 emails worth a look");
  const cut = within(runs).getByRole("button", { name: /3 emails worth a look/ });
  expect(cut).toHaveAttribute("aria-expanded", "false");
  cut.focus();
  await user.keyboard("{Enter}");
  expect(cut).toHaveAttribute("aria-expanded", "true");
  expect(within(runs).getByText(found)).toBeVisible();
  const reviews = within(runs).getAllByRole("button", { name: "Review" });
  expect(reviews).toHaveLength(1);
  await user.click(reviews[0] as HTMLElement);
  expect(await screen.findByRole("heading", { level: 1, name: "Needs you" })).toBeInTheDocument();
});
