// What Atlas did's folded housekeeping said as counts in plain words (issue 76), and the apps
// Atlas watches, which never come to nothing while an app is connected.
import { describe, expect, it } from "vitest";
import type { SourceHealth, SourceListResult } from "../../src/contract/generated";
import type { TrailRecord } from "../../src/renderer/api/trail";
import { watchedApps } from "../../src/renderer/app/trail/Watching";
import { behindSaid } from "../../src/renderer/app/trail/trail-words";

const record = (id: string, from: string, more: Partial<TrailRecord> = {}): TrailRecord => ({
  id,
  kind: "did",
  at: null,
  text: id,
  from,
  ...more,
});

describe("behind the scenes, closed", () => {
  it("counts the Rolodex's pages, its routine, the Open items checked and what it learned", () => {
    expect(
      behindSaid([
        record("Updated Tushar Vora's page", "rolodex", { kind: "learned" }),
        record("Updated 141 more pages", "rolodex", { kind: "learned", covers: 141 }),
        record("Read what's new into your Rolodex", "inbox-sweep"),
        record("Weekday unread mail digest", "cron:digest", {
          by: { kind: "routine", name: "mail digest" },
        }),
        record("Red CI on main", "atlas:check"),
        record("Prefers short answers", "memory", { kind: "learned" }),
        record("Works Fridays", "memory", { kind: "learned" }),
        record("Sells to CFOs", "memory", { kind: "learned" }),
      ]),
    ).toBe(
      "Kept 142 Rolodex pages up to date · Ran your mail digest routine · Checked 1 open item · " +
        "Learned 3 things about how you work",
    );
  });

  it("says a routine's runs, several routines, and a reading alone in counts", () => {
    const digest = { kind: "routine", name: "mail digest" } as const;
    expect(
      behindSaid([
        record("a", "cron:digest", { by: digest }),
        record("b", "cron:digest", { by: digest }),
      ]),
    ).toBe("Ran your mail digest routine 2 times");
    expect(behindSaid([record("a", "cron:digest"), record("b", "cron:recap")])).toBe(
      "Ran 2 of your routines",
    );
    expect(
      behindSaid([
        record("Couldn't read", "inbox-sweep", { inboxRun: { status: "failed", count: 1 } }),
      ]),
    ).toBe("Couldn't read what's new into your Rolodex");
  });

  it("says the coding jobs Atlas handed off, never as other things", () => {
    const fix = "Handed “Fix the login” to Atlas's coding agent";
    expect(behindSaid([record(fix, "coding_job")])).toBe(fix);
    expect(behindSaid([record("a", "coding_job"), record("b", "coding_job")])).toBe(
      "Handed 2 coding jobs to coding agents",
    );
  });

  it("only counts rows of no kind: a Slack card that didn't go never reads as sent", () => {
    // Live 2026-11-04 the closed line read "Slack to #deals: Globex renewal note" for a failed send.
    expect(behindSaid([record("Slack to #deals: Globex renewal note", "slack")])).toBe(
      "1 other thing",
    );
    expect(behindSaid([record("a", "slack"), record("b", "email_draft")])).toBe("2 other things");
  });
});

const google = (product: string, state: SourceHealth["state"]): SourceHealth => ({
  connection_id: "c-google",
  provider: "google",
  product,
  state,
  reason: "",
});
const sources = (...connections: SourceHealth[]): SourceListResult => ({
  catalogue: [
    { provider: "google", transport: "push", reason: "", products: ["Gmail", "Calendar"] },
    { provider: "hubspot", transport: "none", reason: "" },
  ],
  connections,
});
const tiles = [{ id: "c-google", connector: "google", name: "Google" }];

describe("what Atlas is watching", () => {
  it("names each product it watches, and an app by its tile where the product is the app", () => {
    const hubspot: SourceHealth = {
      connection_id: "c-hubspot",
      provider: "hubspot",
      product: "hubspot",
      state: "none",
      reason: "",
    };
    expect(
      watchedApps(sources(google("Gmail", "none"), google("Calendar", "needs_setup"), hubspot), [
        ...tiles,
        { id: "hubspot", name: "HubSpot" },
      ]),
    ).toEqual({ reading: ["Gmail", "Calendar", "HubSpot"], unreachable: [], paused: false });
  });

  it("says paused, unreachable or nothing connected, never that nothing is watched", () => {
    expect(watchedApps(sources(google("Gmail", "paused")), tiles)).toEqual({
      reading: [],
      unreachable: [],
      paused: true,
    });
    expect(
      watchedApps(sources(google("Gmail", "monitoring"), google("Calendar", "interrupted")), tiles),
    ).toEqual({ reading: ["Gmail"], unreachable: ["Calendar"], paused: false });
    expect(watchedApps(sources(), [])).toEqual({ reading: [], unreachable: [], paused: false });
  });
});
