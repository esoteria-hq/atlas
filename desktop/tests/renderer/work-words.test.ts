// The words an area page prints (FIX-SPEC-R6 S5, S6, S10, S17, R162): every form of the account,
// singular and plural, and what never appears in app/work/.
import { globSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { underWay } from "../../src/renderer/api/campaigns";
import { type AreaId, AREAS, areaById } from "../../src/renderer/app/work/areas";
import { nextFor, quoted } from "../../src/renderer/app/work/next-moves";
import { campaignCaption, openLine } from "../../src/renderer/app/work/board/board-words";
import { accountSentences, allOf, workOf } from "../../src/renderer/app/work/work-words";

describe("the account", () => {
  it("says what stops Atlas first, then what it did, here", () => {
    expect(accountSentences({ stopped: 1, ready: 4, actsThisWeek: 3 })).toEqual([
      "Atlas is stopped on 1 thing here.",
      "It did 3 things this week.",
    ]);
    expect(accountSentences({ stopped: 2, ready: 0, actsThisWeek: 1 })).toEqual([
      "Atlas is stopped on 2 things here.",
      "It did 1 thing this week.",
    ]);
  });

  it("says what waits on a yes when nothing stops Atlas", () => {
    expect(accountSentences({ stopped: 0, ready: 1, actsThisWeek: 0 })).toEqual([
      "Atlas has 1 thing here ready for your yes.",
    ]);
    expect(accountSentences({ stopped: 0, ready: 5, actsThisWeek: 2 })).toEqual([
      "Atlas has 5 things here ready for your yes.",
      "It did 2 things this week.",
    ]);
  });

  it("says what it did on its own when nothing waits", () => {
    expect(accountSentences({ stopped: 0, ready: 0, actsThisWeek: 1 })).toEqual([
      "Atlas did 1 thing here this week.",
    ]);
    expect(accountSentences({ stopped: 0, ready: 0, actsThisWeek: 7 })).toEqual([
      "Atlas did 7 things here this week.",
    ]);
  });

  it("says the one line that can never be false when there is nothing", () => {
    expect(accountSentences({ stopped: 0, ready: 0, actsThisWeek: 0 })).toEqual([
      "Atlas has nothing to show here yet.",
    ]);
  });

  it("never names the area or says Atlas hasn't worked", () => {
    const all = [0, 1, 2]
      .flatMap((s) => [0, 1, 2].flatMap((r) => [0, 1, 3].map((a) => [s, r, a] as const)))
      .flatMap(([stopped, ready, actsThisWeek]) =>
        accountSentences({ stopped, ready, actsThisWeek }),
      )
      .join(" ");
    for (const area of AREAS) expect(all).not.toContain(area.inWords);
    expect(all).not.toContain("hasn't worked");
  });
});

describe("the other words", () => {
  it("are word for word", () => {
    expect(allOf(4)).toBe("All 4");
    expect(campaignCaption(120, 9)).toBe("120 sent · 9 replied");
    expect(workOf({ label: "Sales" })).toBe("its sales work");
  });

  it("say whose move an open item is in four forms", () => {
    expect(openLine("user", null, "tomorrow")).toBe("Your move · Atlas looks again tomorrow");
    expect(openLine("other", "Dana", "Friday")).toBe("Dana's move · Atlas looks again Friday");
    expect(openLine("other", null, "Friday")).toBe("Their move · Atlas looks again Friday");
    expect(openLine("atlas", null, "today")).toBe("Atlas's move · Atlas looks again today");
    expect(openLine("nobody", null, "Monday")).toBe("Waiting · Atlas looks again Monday");
  });

  it("never print a price, a percentage of Atlas, ROI, hours, or the word job", () => {
    const WORK = join(__dirname, "..", "..", "src", "renderer", "app", "work");
    for (const file of globSync("**/*.{ts,tsx}", { cwd: WORK })) {
      const code = readFileSync(join(WORK, file), "utf8");
      for (const banned of ["$259", "per month", "ROI", "hours", "%"])
        expect(code, `${file} has ${banned}`).not.toContain(banned);
      expect(code, file).not.toMatch(/\bjobs?\b/i);
    }
  });
});

describe("Next's one move", () => {
  const sales = areaById("sales");
  if (!sales) throw new Error("table");
  const listed = sales.starters.map((s) => ({ ...s, canRun: true, needsName: null }));
  const suggestion = (id: string, area: AreaId) => ({
    id,
    area,
    name: id,
    what: "",
    cadence: "",
    evidence: id,
  });

  it("takes the area's first opening and queues the rest", () => {
    const moves = nextFor(
      sales,
      [
        suggestion("brief-before-meetings", "operations"),
        suggestion("deals-gone-cold", "sales"),
        suggestion("account-news", "sales"),
      ],
      listed,
    );
    expect(moves.opening?.id).toBe("deals-gone-cold");
    expect(moves.waiting.map((s) => s.id)).toEqual(["account-news"]);
  });

  it("quotes a whole sentence whole and an unfinished one with an ellipsis", () => {
    expect(quoted({ say: "Find me ", whole: false })).toBe("“Find me …”");
    expect(quoted({ say: "What changed?", whole: true })).toBe("“What changed?”");
  });
});

describe("a campaign under way", () => {
  it("has started and is not finished", () => {
    expect(underWay({ status: "running" })).toBe(true);
    expect(underWay({ status: "paused" })).toBe(true);
    expect(underWay({ status: "draft" })).toBe(false);
    expect(underWay({ status: "completed" })).toBe(false);
    expect(underWay({ status: "stopped" })).toBe(false);
  });
});
