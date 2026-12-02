// What Atlas did's month line counts every say-so an action went on, so its parts add up to the
// month's total: a request the user made ("you asked for") and an earlier Allow once too.
import { describe, expect, it } from "vitest";
import type { TrailRecord } from "../../src/renderer/api/trail";
import { byWords, monthSaid } from "../../src/renderer/app/trail/trail-words";

const NOW = new Date(2026, 9, 29, 9, 30);

const out = (id: string, by: TrailRecord["by"]): TrailRecord => ({
  id,
  kind: "did",
  at: new Date(2026, 9, 28, 10).toISOString(),
  text: "Sent it",
  out: true,
  by,
});

describe("the month's line", () => {
  it("names a request the user made and an earlier Allow once, so its parts add up", () => {
    const records = [
      out("a", { kind: "yes" }),
      out("b", { kind: "asked" }),
      out("c", { kind: "asked" }),
      out("d", { kind: "allowed_once" }),
      out("e", { kind: "auto_review" }),
    ];

    expect(monthSaid(records, NOW)).toBe(
      "This month Atlas acted in your name 5 times: 1 on your yes, 2 you asked for, 1 allowed by Auto Review and 1 allowed by your Allow once.",
    );
  });

  it("still says every one on your yes when each went on a click, a spoken or a typed yes", () => {
    const records = [
      out("a", { kind: "yes" }),
      out("b", { kind: "spoken" }),
      out("c", { kind: "typed" }),
    ];

    expect(monthSaid(records, NOW)).toBe(
      "This month Atlas acted in your name 3 times, every one on your yes.",
    );
  });

  // "Send it" written in the chat while the card showed is the user pressing Send, in words.
  it("words a typed yes as the user's own", () => {
    expect(byWords({ kind: "typed" })).toBe("On your typed yes");
  });

  // A Wake-up the hourly round started says so, with the round's one-line reason.
  it("words a Wake-up the hourly round started with the round's reason", () => {
    expect(byWords({ kind: "round", name: "Acme's deal moved to Contract sent." })).toBe(
      "Started by the hourly round: Acme's deal moved to Contract sent.",
    );
    expect(byWords({ kind: "own" })).toBe("On its own");
  });

  // A Wake-up the hourly tidy-up started to redo a card out of date says so, with what changed.
  it("words a Wake-up the hourly tidy-up started with what changed", () => {
    expect(byWords({ kind: "tidy_up", name: "The call moved to 4 pm." })).toBe(
      "Started by the hourly tidy-up: The call moved to 4 pm.",
    );
  });

  // The round's Wake-ups are Atlas's own work, so the month counts them with it.
  it("counts a Wake-up the hourly round started as on its own", () => {
    const records = [
      out("a", { kind: "own" }),
      out("b", { kind: "round", name: "Acme's deal moved to Contract sent." }),
    ];

    expect(monthSaid(records, NOW)).toBe(
      "This month Atlas acted in your name 2 times: 2 on its own.",
    );
  });

  // R48: the seeded month, word for word, one line on the smallest window.
  it("says the seeded month in its short words", () => {
    const records = [
      out("a", { kind: "yes" }),
      out("b", { kind: "asked" }),
      out("c", { kind: "asked" }),
      out("d", { kind: "rule", name: "Send Acme follow-ups without asking" }),
    ];
    expect(monthSaid(records, NOW)).toBe(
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
    const records = kinds.map((kind, i) =>
      out(String(i), kind === "routine" || kind === "rule" ? { kind, name: "X" } : { kind }),
    );
    const said = monthSaid(records, NOW) ?? "";
    const total = Number(/acted in your name (\d+) times/.exec(said)?.[1]);
    const parts = [...said.matchAll(/(?:: |, | and )(\d+) /g)].reduce(
      (sum, m) => sum + Number(m[1]),
      0,
    );
    expect(total).toBe(kinds.length);
    expect(parts).toBe(total);
  });
});
