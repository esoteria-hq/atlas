// The wait (FIX-SPEC-PILL P25): the answer lands whole within 600 ms, not at 45 ms a word; short
// answers keep the word-by-word pace. No invented progress: a working capsule prints only what
// Atlas heard, the look, the two notes on the press, the busy line and the engine's Status line.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { revealedAt } from "../../src/renderer/app/capsule/reveal";
import { REVEAL_MOST_MS, revealMs } from "../../src/shared/capsule-pace";

const words = (n: number) => Array.from({ length: n }, (_, i) => `word${i}`).join(" ");

describe("the answer lands in 600 ms (P25)", () => {
  it("pays short answers out a word at a time, and a long one whole by 600 ms", () => {
    expect(REVEAL_MOST_MS).toBe(600);
    expect(revealMs(words(5))).toBe(225);
    expect(revealMs(words(400))).toBe(600);
    expect(revealedAt(words(400), 600)).toBe(words(400));
    expect(revealedAt(words(400), 300).split(" ").length).toBeGreaterThan(150);
  });
});

describe("no invented progress (P25)", () => {
  it("a working view from main/compose prints only its allowed lines", () => {
    const dir = join(__dirname, "../../src/main/compose");
    const text = ["controller.ts", "controller-base.ts", "press-phase.ts"]
      .map((name) => readFileSync(join(dir, name), "utf8"))
      .join("\n");
    const lines = [...text.matchAll(/kind: "working",[^}]*?line: ([^,}\n]+)/g)].map((m) =>
      (m[1] ?? "").trim(),
    );
    const allowed = new Set(["null", "shown", "RECONNECTING", "line", "lookingAt"]);
    for (const line of lines) expect(allowed.has(line.replace(/\(.*$/, "")), line).toBe(true);
    for (const banned of ["Still thinking", "%", "Almost there", "Working on it"])
      expect(text).not.toContain(banned);
  });
});
