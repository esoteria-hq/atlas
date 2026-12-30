// A routine's schedule and runs in words (ported from old Atlas tests/routines_paper.test.tsx).
import { describe, expect, it } from "vitest";
import type { Routine, Run, SkipReason } from "../../src/renderer/api/routines";
import {
  cadenceOf,
  howOften,
  RUN_ROWS,
  runAt,
  runCountWords,
  runRows,
  lastRunWords,
  nextWhen,
  runWhen,
  sentenceOf,
  stopReasonLabel,
  totalsOf,
  waitsOn,
  whenSaid,
} from "../../src/renderer/app/routines/routine-words";

const routine = (over: Partial<Routine>): Routine => ({
  id: "brief",
  name: "Morning brief",
  does: "Reads the night, then tells you what actually needs you.",
  cadence: "every morning",
  builtIn: true,
  on: true,
  muted: false,
  stopReason: null,
  stopNote: null,
  runCount: 0,
  failureCount: 0,
  checkScript: null,
  next: null,
  running: false,
  hasRuns: true,
  runsLeftOut: false,
  runs: [],
  ...over,
});

describe("each routine's runs", () => {
  const now = new Date(2026, 8, 27, 13, 40);
  const at = (d: number, h: number, m = 0) => new Date(2026, 8, d, h, m).toISOString();
  const run = (
    over: {
      at?: string;
      status?: Run["status"];
      taskId?: string;
      said?: string | null;
      heading?: string | null;
      quiet?: boolean;
      made?: number;
      skipped?: SkipReason | null;
      tool?: string | null;
    } = {},
  ): Run => {
    const when = over.at ?? at(27, 7, 2);
    const refs = over.taskId ? { taskId: over.taskId } : undefined;
    if (over.status === "skipped") {
      return {
        status: "skipped",
        at: when,
        ...(refs ? { refs } : {}),
        ...(over.said !== undefined ? { said: over.said } : {}),
        skip: {
          ...(over.skipped !== undefined ? { reason: over.skipped } : {}),
          ...(over.tool !== undefined ? { tool: over.tool } : {}),
        },
      };
    }
    return {
      status: over.status ?? "ran",
      at: when,
      ...(refs ? { refs } : {}),
      output: {
        ...(over.said !== undefined ? { said: over.said } : {}),
        ...(over.heading !== undefined ? { heading: over.heading } : {}),
        ...(over.quiet !== undefined ? { quiet: over.quiet } : {}),
        ...(over.made !== undefined ? { made: over.made } : {}),
      },
    };
  };

  it("says a run's time the way the prototype does", () => {
    expect(runWhen(at(27, 7, 2), now)).toBe("7:02 am");
    expect(runWhen(at(26, 7, 1), now)).toBe("yesterday 7:01 am");
    expect(runWhen(at(22, 7, 3), now)).toBe("Tue 7:03 am");
    expect(runWhen(at(10, 7, 3), now)).toBe("Sep 10");
  });

  it("says a run's time in its row in bold the way the approved panel does", () => {
    expect(runAt(at(27, 7, 2), now)).toBe("Today, 7:02 am");
    expect(runAt(at(26, 7, 1), now)).toBe("Yesterday, 7:01 am");
    expect(runAt(at(22, 7, 3), now)).toBe("Tuesday, 7:03 am");
    expect(runAt(at(10, 7, 3), now)).toBe("Sep 10, 7:03 am");
  });

  it("says a run's day and time on the clock of the user's time zone, not this computer's", () => {
    // Monday 3 am on this computer's clock (UTC) is Sunday 8 pm in Los Angeles.
    const monday = new Date("2026-09-28T03:00:00Z");
    const zone = "America/Los_Angeles";
    expect(runWhen("2026-09-27T15:00:00Z", monday, zone)).toBe("8 am");
    expect(runAt("2026-09-27T15:00:00Z", monday, zone)).toBe("Today, 8 am");
    expect(runAt("2026-09-26T15:00:00Z", monday, zone)).toBe("Yesterday, 8 am");
    expect(runAt("2026-09-25T15:00:00Z", monday, zone)).toBe("Friday, 8 am");
    expect(runWhen("2026-09-10T06:00:00Z", monday, zone)).toBe("Sep 9");
  });

  it("a card says its last run in one line; a skip the user caused is not news", () => {
    expect(lastRunWords(routine({ runs: [run({})] }), now)).toBe(
      "last run today 7:02 am · nothing new to report",
    );
    const replies = routine({
      name: "Inbox replies",
      runs: [
        run({ status: "skipped", skipped: "off", at: at(27, 13, 31) }),
        run({ at: at(27, 10, 31), said: "Read 6 new emails; none needed a draft." }),
      ],
    });
    expect(lastRunWords(replies, now)).toBe(
      "last run today 10:31 am · Read 6 new emails; none needed a draft",
    );
    expect(
      lastRunWords(routine({ runs: [run({ heading: "Nina leads sales at Fabrikam now." })] }), now),
    ).toBe("last run today 7:02 am · Nina leads sales at Fabrikam now");
    expect(
      lastRunWords(routine({ runs: [run({ quiet: true, said: "Only newsletters." })] }), now),
    ).toBe("last run today 7:02 am · nothing new");
    expect(
      lastRunWords(
        routine({ runs: [run({ heading: "3 emails worth a look", said: "Priya asked…" })] }),
        now,
      ),
    ).toBe("last run today 7:02 am · 3 emails worth a look");
    expect(
      lastRunWords(routine({ runs: [run({ status: "failed", at: at(26, 7, 1) })] }), now),
    ).toBe("last run yesterday 7:01 am · didn't finish");
    expect(
      lastRunWords(
        routine({
          runs: [
            run({
              status: "failed",
              at: at(26, 7, 1),
              said: "Pre-check script failed (exit 2): token missing",
            }),
          ],
        }),
        now,
      ),
    ).toBe("last run yesterday 7:01 am · Failed: Pre-check script failed (exit 2): token missing");
    expect(
      lastRunWords(routine({ runs: [run({ status: "skipped", skipped: "budget" })] }), now),
    ).toBe("last run today 7:02 am · skipped");
    expect(lastRunWords(routine({ hasRuns: false, runs: [run({})] }), now)).toBeNull();
    expect(lastRunWords(routine({}), now)).toBeNull();
  });

  it("a routine that waits on a tool says so, and its runs say it waited", () => {
    const waiting = routine({
      runs: [run({ status: "skipped", skipped: "waitsOnTool", tool: "a CRM", at: at(27, 3, 30) })],
    });
    expect(waitsOn(waiting)).toBe("a CRM");
    expect(lastRunWords(waiting, now)).toBe("waits on a CRM");
    expect(runRows(waiting, now)[0]?.outcome).toBe("Waited on a CRM");
    expect(waitsOn(routine({ runs: [run({ status: "skipped", skipped: "budget" })] }))).toBeNull();
  });

  it("the brief's row says its count without naming itself again", () => {
    const brief = routine({
      runs: [run({ said: "Morning brief: 0 waiting for your yes · 1 held" })],
    });
    expect(lastRunWords(brief, now)).toBe(
      "last run today 7:02 am · 0 waiting for your yes · 1 held",
    );
  });

  it("each run is a row in its own words: when, its outcome, what it said, and whether it found something", () => {
    const rows = runRows(
      routine({
        runs: [
          run({
            taskId: "t3",
            at: at(27, 9),
            quiet: true,
            said: "Only newsletters since yesterday.",
          }),
          run({
            taskId: "t2",
            at: at(21, 9),
            heading: "3 emails worth a look",
            said: "Priya Shah asked to move the pilot review.",
          }),
          run({ taskId: "t1", at: at(20, 9), status: "failed" }),
        ],
      }),
      now,
    );
    expect(rows).toEqual([
      {
        taskId: "t3",
        at: "Today, 9 am",
        outcome: "Nothing new",
        text: "Only newsletters since yesterday.",
        found: false,
      },
      {
        taskId: "t2",
        at: "Monday, 9 am",
        outcome: "3 emails worth a look",
        text: "Priya Shah asked to move the pilot review.",
        found: true,
      },
      {
        taskId: "t1",
        at: "Sep 20, 9 am",
        outcome: "Didn't finish",
        text: "It tries again on its next run.",
        found: false,
        failed: true,
      },
    ]);
  });

  it("shows the real failure reason on failed runs and formats run/failure counts", () => {
    const rows = runRows(
      routine({
        runs: [
          run({
            taskId: "t-fail",
            at: at(27, 9),
            status: "failed",
            said: "OAuth token expired\nReconnect Gmail in Settings.",
          }),
        ],
      }),
      now,
    );
    expect(rows[0]).toMatchObject({
      taskId: "t-fail",
      outcome: "Failed: OAuth token expired",
      text: "OAuth token expired\nReconnect Gmail in Settings.",
      failed: true,
      found: false,
    });
    expect(runCountWords({ runCount: 0, failureCount: 0 })).toBeNull();
    expect(runCountWords({ runCount: 1, failureCount: 0 })).toBe("1 run");
    expect(runCountWords({ runCount: 12, failureCount: 2 })).toBe("12 runs · 2 failed");
    expect(stopReasonLabel("too_noisy", "Sent 10 cards a day")).toBe(
      "Too noisy: Sent 10 cards a day",
    );
    expect(stopReasonLabel("recurring_auth_failure", null)).toBe("Sign-in kept failing");
  });

  it("a routine's runs fold skips that said the same thing, newest first, then the rest of the week", () => {
    const skipped = Array.from({ length: 9 }, (_, i) =>
      run({ at: at(27, 13, 31 - i * 10), status: "skipped", skipped: "budget" }),
    );
    const replies = routine({
      runs: [
        ...skipped.slice(0, 3),
        run({ at: at(27, 10, 31), said: "Read 6 new emails; none needed a draft" }),
        ...skipped.slice(3).map((x, i) => ({ ...x, at: at(27, 10, 21 - i * 10) })),
      ],
    });
    const rows = runRows(replies, now);
    expect(rows.map((x) => x.text)).toEqual([
      "over this month's budget",
      "Read 6 new emails; none needed a draft",
      "over this month's budget",
    ]);
    expect(rows[0]?.at).toMatch(/ to 1:31 pm, 3 runs$/);
    const many = routine({
      runs: Array.from({ length: RUN_ROWS + 4 }, (_, i) => run({ said: `Brief ${i}` })),
    });
    const folded = runRows(many, now);
    expect(folded).toHaveLength(RUN_ROWS + 1);
    expect(folded.at(-1)?.outcome).toBe("4 earlier runs this week");
  });

  it("runs in the same minute are one time in its runs, never '2:27 pm to 2:27 pm'", () => {
    const later = new Date(2026, 8, 28, 15, 0);
    const failed = (m: number, s: number) =>
      run({ status: "failed", at: new Date(2026, 8, 28, 14, m, s).toISOString() });
    expect(runRows(routine({ runs: [failed(27, 40), failed(27, 10)] }), later)[0]?.at).toBe(
      "2:27 pm, 2 runs",
    );
    expect(runRows(routine({ runs: [failed(37, 0), failed(27, 0)] }), later)[0]?.at).toBe(
      "2:27 pm to 2:37 pm, 2 runs",
    );
  });

  it("a run with nothing said says what it made, or that it had nothing new", () => {
    expect(runRows(routine({ runs: [run({ made: 3 })] }), now)[0]?.outcome).toBe("Made 3");
    expect(runRows(routine({ runs: [run({})] }), now)[0]?.outcome).toBe("Nothing new to report");
  });
});

describe("when a routine runs next, in words", () => {
  const now = new Date(2026, 8, 28, 9, 0);
  it("today, tomorrow, a weekday this week, a date further out", () => {
    expect(nextWhen(new Date(2026, 8, 28, 22, 55).toISOString(), now)).toBe("today 10:55 pm");
    expect(nextWhen(new Date(2026, 8, 29, 6, 0).toISOString(), now)).toBe("tomorrow 6 am");
    expect(nextWhen(new Date(2026, 9, 2, 16, 0).toISOString(), now)).toBe("Fri 4 pm");
    expect(nextWhen(new Date(2026, 9, 12, 9, 0).toISOString(), now)).toBe("Oct 12, 9 am");
    expect(nextWhen("not a date", now)).toBe("");
  });
});

describe("a routine in a sentence", () => {
  it("Edit starts from what the routine does in the user's words", () => {
    expect(
      sentenceOf({
        cadence: "every Monday at 7 am",
        does: "Lays out your week, meeting by meeting.",
      }),
    ).toBe("Every Monday at 7 am, lays out your week, meeting by meeting.");
    expect(sentenceOf({ cadence: "every Monday at 7 am", does: "" })).toBe("Every Monday at 7 am");
  });

  it("how often a routine runs leaves out the user's own zone and names one they chose", () => {
    const often = (trigger: Exclude<NonNullable<Routine["schedule"]>["trigger"], undefined>) =>
      howOften({ schedule: { trigger }, cadence: "x" });
    expect(often({ kind: "schedule", cron: "0 9 * * 1-5" })).toBe("Every weekday at 9 am");
    expect(often({ kind: "schedule", cron: "0 9 * * 1-5", timezone: "America/New_York" })).toBe(
      "Every weekday at 9 am (America/New_York)",
    );
    const morning = { schedule: { trigger: null }, cadence: "every day at 6 am (Europe/Berlin)" };
    expect(howOften(morning, "Europe/Berlin")).toBe("Every day at 6 am");
    expect(howOften(morning, "America/New_York")).toBe("Every day at 6 am (Europe/Berlin)");
    expect(often({ kind: "once", at: 1793404800 })).toBe("Once");
    expect(howOften({ schedule: { trigger: null }, cadence: "after meetings" })).toBe(
      "After meetings",
    );
  });

  it("a routine GitHub starts names its pull request or Repository", () => {
    const often = (trigger: Exclude<NonNullable<Routine["schedule"]>["trigger"], undefined>) =>
      howOften({ schedule: { trigger }, cadence: "x" });
    expect(often({ kind: "github", repo: "acme/site", pr: 12, events: ["pr-merged"] })).toBe(
      "On GitHub, pull request #12 in acme/site",
    );
    expect(often({ kind: "github", repo: "acme/site", events: ["pr-opened"] })).toBe(
      "On GitHub events in acme/site",
    );
    expect(whenSaid({ kind: "github", repo: "acme/site", events: ["pr-opened"] }, null)).toBe(
      "On GitHub events in acme/site",
    );
  });

  it("the row's words fit in 40 characters", () => {
    expect(cadenceOf("Every weekday at 8 am")).toBe("every weekday at 8 am");
    const long = cadenceOf("First Monday of each month at 8 am, after the board pack");
    expect(long.length).toBeLessThanOrEqual(40);
    expect(long.endsWith("…")).toBe(true);
  });
});

describe("a schedule in words", () => {
  it("says the schedules routines are saved with, and nothing it can't say plainly", async () => {
    const { cronSaid } = await import("../../src/renderer/api/routines");
    expect(cronSaid("0 16 * * 5")).toBe("Every Friday at 4 pm");
    expect(cronSaid("0 8 * * 1-5")).toBe("Every weekday at 8 am");
    expect(cronSaid("30 9 * * *")).toBe("Every day at 9:30 am");
    expect(cronSaid("0 9 * * 1,4")).toBe("Every Monday and Thursday at 9 am");
    expect(cronSaid("0 9 * * 0")).toBe("Every Sunday at 9 am");
    expect(cronSaid("0 9 1 * *")).toBe("On the 1st of each month at 9 am");
    expect(cronSaid("*/15 * * * *")).toBeNull();
  });

  it("says an hourly schedule, as a watch is often saved with", async () => {
    const { cronSaid } = await import("../../src/renderer/api/routines");
    expect(cronSaid("0 * * * *")).toBe("Every hour");
    expect(cronSaid("30 * * * *")).toBe("Every hour at 30 past");
    expect(cronSaid("0 * * * 1-5")).toBeNull();
  });
});

it("timed routines with no next run never claim an app event", () => {
  expect(whenSaid({ kind: "schedule", cron: "0 16 * * 5" }, null)).toBe("Every Friday at 4 pm");
  expect(whenSaid({ kind: "once", at: 1793404800 }, null)).toBe("Once");
});

it("Edit reads an end in the routine's clock rather than this computer's", () => {
  expect(
    sentenceOf({
      cadence: "every Monday at 7 am (Pacific/Honolulu)",
      does: "Read the market sources",
      schedule: {
        timezone: "Pacific/Honolulu",
        endsAt: Date.UTC(2026, 9, 31, 17, 30) / 1000,
      },
    }),
  ).toBe(
    "Every Monday at 7 am (Pacific/Honolulu), read the market sources. Stop on October 31, 2026 at 7:30 am.",
  );
});

it("adds the month's money to one figure a book, never across currencies", () => {
  const at = (book: "grow" | "save", usd: number) => ({ book, usd, basis: "" });
  const euros = { ...at("grow", 0), other: { amount: 5_000, currency: "EUR" } };
  expect(
    totalsOf([at("grow", 31_500), at("save", 6_400), at("grow", 18_000), euros, at("save", 4_200)]),
  ).toMatchObject([
    { book: "grow", usd: 49_500 },
    { book: "grow", usd: 0, other: { amount: 5_000, currency: "EUR" } },
    { book: "save", usd: 10_600 },
  ]);
});
