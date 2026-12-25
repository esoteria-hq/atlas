// Memory in words (old Atlas tests/knowledge_memory.test.ts, the pure half).
import { describe, expect, it } from "vitest";
import type { LearnedLineItem } from "../../src/renderer/api/memory";
import { NO_FILES } from "./fake-memory";
import { learnedFrom, thisWeek, weekStart } from "../../src/renderer/app/memory/memory-words";

describe("the sections Memory draws", () => {});

describe("where a line came from, in the prototype's words", () => {});

describe("the prototype's header and cites", () => {
  it("this week starts Monday at midnight, local", () => {
    const sun = new Date(2026, 8, 27, 10, 0);
    expect(new Date(weekStart(sun)).getDay()).toBe(1);
    expect(new Date(weekStart(sun)).getDate()).toBe(21);
    const line = (text: string, at: Date): LearnedLineItem => ({
      key: text,
      text,
      shown: text,
      file: null,
      at: at.toISOString(),
    });
    const lines = [
      line("Monday.", new Date(2026, 8, 21, 0, 5)),
      line("Last Sunday.", new Date(2026, 8, 20, 23, 55)),
    ];
    const files = { ...NO_FILES, learned: { lines, heard: [] } };
    expect(thisWeek(files, sun).map((l) => l.text)).toEqual(["Monday."]);
  });

  it("a voice learned this week is new this week with what Atlas learned, newest first", () => {
    const sun = new Date(2026, 8, 27, 10, 0);
    const files = {
      ...NO_FILES,
      voice: {
        learned: [],
        said: [],
        readFrom: null,
        readOn: null,
        lines: ["Opens with “Hey”."],
        learnedAt: new Date(2026, 8, 26, 19, 34).toISOString(),
      },
      learned: {
        lines: [
          {
            key: "l-1",
            text: "Covers the Nordics.",
            shown: "Covers the Nordics.",
            file: "about" as const,
            at: new Date(2026, 8, 22, 9, 0).toISOString(),
          },
        ],
        heard: [],
      },
    };
    const week = thisWeek(files, sun);
    expect(week.map((l) => [l.text, l.section])).toEqual([
      ["Opens with “Hey”.", "voice"],
      ["Covers the Nordics.", "learned"],
    ]);
    expect(week.map(learnedFrom)[0]).toBe("your sent mail");
    const lastWeek = {
      ...files.voice,
      learnedAt: new Date(2026, 8, 18, 9, 0).toISOString(),
    };
    expect(thisWeek({ ...files, voice: lastWeek }, sun).map((l) => l.section)).toEqual(["learned"]);
  });
});
