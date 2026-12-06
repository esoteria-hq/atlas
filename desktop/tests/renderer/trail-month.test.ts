// What Atlas did's month line counts every say-so an action went on, so its parts add up to the
// total.
import { describe, expect, it } from "vitest";
import type { MonthBy } from "../../src/renderer/api/trail";
import { byWords, monthSaid } from "../../src/renderer/app/trail/trail-words";

const out = (by: NonNullable<MonthBy["by"]>): MonthBy => ({ by, count: 1 });

describe("the month's line", () => {
  it("names a request the user made and an earlier Allow once, so its parts add up", () => {
    const month = [
      out({ kind: "yes" }),
      out({ kind: "asked" }),
      out({ kind: "asked" }),
      out({ kind: "allowed_once" }),
      out({ kind: "auto_review" }),
    ];

    expect(monthSaid(month)).toBe(
      "This month Atlas acted in your name 5 times: 1 on your yes, 2 you asked for, 1 allowed by Auto Review and 1 allowed by your Allow once.",
    );
  });

  it("still says every one on your yes when each went on a click, a spoken or a typed yes", () => {
    const month = [out({ kind: "yes" }), out({ kind: "spoken" }), out({ kind: "typed" })];

    expect(monthSaid(month)).toBe(
      "This month Atlas acted in your name 3 times, every one on your yes.",
    );
  });

  it("words a typed yes as the user's own", () => {
    expect(byWords({ kind: "typed" })).toBe("On your typed yes");
  });

  it("words a Wake-up the hourly round started with the round's reason", () => {
    expect(byWords({ kind: "round", name: "Acme's deal moved to Contract sent." })).toBe(
      "Started by the hourly round: Acme's deal moved to Contract sent.",
    );
    expect(byWords({ kind: "own" })).toBe("On its own");
  });

  it("words a Wake-up the hourly tidy-up started with what changed", () => {
    expect(byWords({ kind: "tidy_up", name: "The call moved to 4 pm." })).toBe(
      "Started by the hourly tidy-up: The call moved to 4 pm.",
    );
  });

  it("counts a Wake-up the hourly round started as on its own", () => {
    const month = [
      out({ kind: "own" }),
      out({ kind: "round", name: "Acme's deal moved to Contract sent." }),
    ];

    expect(monthSaid(month)).toBe("This month Atlas acted in your name 2 times: 2 on its own.");
  });

  it("says the seeded month in its short words", () => {
    const month = [
      out({ kind: "yes" }),
      out({ kind: "asked" }),
      out({ kind: "asked" }),
      out({ kind: "rule", name: "Send Acme follow-ups without asking" }),
    ];
    expect(monthSaid(month)).toBe(
      "This month Atlas acted in your name 4 times: 1 on your yes, 2 you asked for and 1 under your rules.",
    );
  });

  it("counts every kind of say-so, so a month of every kind still adds up to its total", () => {
    const kinds = [
      "yes",
      "asked",
      "routine",
      "rule",
      "always_allow",
      "auto_review",
      "allowed_once",
      "own",
    ] as const;
    const month = kinds.map((kind) =>
      out(kind === "routine" || kind === "rule" ? { kind, name: "X" } : { kind }),
    );
    const said = monthSaid(month) ?? "";
    const total = Number(/acted in your name (\d+) times/.exec(said)?.[1]);
    const parts = [...said.matchAll(/(?:: |, | and )(\d+) /g)].reduce(
      (sum, m) => sum + Number(m[1]),
      0,
    );
    expect(total).toBe(kinds.length);
    expect(parts).toBe(total);
  });
});
