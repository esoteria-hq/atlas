// The speech count on this computer (FIX-SPEC-QUEUE Q2, Q-R1, Q-R2, Q-R14): numbers only, by
// day, in a file the user reads with `cat`. The day function and the path are passed in, so no
// test depends on this Mac's zone or home folder.
import * as fs from "node:fs";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  createTally,
  flushSpeech,
  readSpeechCounts,
  tallySpeech,
} from "../../src/main/speech-counts";

vi.mock("node:fs", async (importOriginal) => {
  const real = await importOriginal<typeof import("node:fs")>();
  return {
    ...real,
    readFileSync: vi.fn(real.readFileSync),
    writeFileSync: vi.fn(real.writeFileSync),
    renameSync: vi.fn(real.renameSync),
    mkdirSync: vi.fn(real.mkdirSync),
  };
});

const DAY_MS = 86_400_000;
/** Day n counts back from 2026-11-12 (day 1). */
const dayAt = (n: number) => Date.UTC(2026, 10, 12, 12) - (n - 1) * DAY_MS;
const utcDay = (atMs: number) => new Date(atMs).toISOString().slice(0, 10);
const TODAY = dayAt(1);

let path: string;
beforeEach(() => {
  path = join(mkdtempSync(join(tmpdir(), "speech-counts-")), "speech-counts.json");
});
afterEach(() => {
  vi.useRealTimers();
  vi.clearAllMocks();
});

const fresh = () => createTally({ path, dayOf: utcDay });
const today = () => readSpeechCounts(path).days["2026-11-12"] ?? {};

function press(tally: ReturnType<typeof createTally>) {
  tally.tally("compose.pressed", "", TODAY);
  tally.tally("compose.working", "", TODAY);
  tally.tally("compose.sent", "", TODAY);
  tally.tally("compose.answered", "", TODAY);
}

describe("the speech count", () => {
  it("counts the four beats of a press, and again for a second press", () => {
    const counts = fresh();
    press(counts);
    counts.flush();
    expect(today()).toEqual({
      "compose.answered": 1,
      "compose.pressed": 1,
      "compose.sent": 1,
      "compose.working": 1,
    });
    press(counts);
    counts.flush();
    expect(Object.values(today())).toEqual([2, 2, 2, 2]);
  });

  it("keeps a press's where, look and follow, and never the app's name", () => {
    const counts = fresh();
    counts.tally("compose.pressed", "where=app look=picture follow=0 app=Mail", TODAY);
    counts.flush();
    expect(today()).toEqual({
      "compose.pressed": 1,
      "compose.pressed follow=0": 1,
      "compose.pressed look=picture": 1,
      "compose.pressed where=app": 1,
    });
    expect(readFileSync(path, "utf8")).not.toContain("Mail");
  });

  it("keeps an answer's status and where it was shown, and never its time", () => {
    const counts = fresh();
    counts.tally("compose.answered", "done shown=card ms=1840", TODAY);
    counts.flush();
    expect(today()).toEqual({
      "compose.answered": 1,
      "compose.answered shown=card": 1,
      "compose.answered status=done": 1,
    });
    expect(readFileSync(path, "utf8")).not.toContain("1840");
  });

  it("lets no word of a detail reach the file", () => {
    const counts = fresh();
    counts.tally("compose.failed", "MARKERONE could not reach Atlas", TODAY);
    counts.tally("compose.typed", "MARKERTWO", TODAY);
    counts.tally("compose.pressed", "where=app app=MARKERTHREE", TODAY);
    counts.tally("compose.pressed", "markerfour=app where=markerfive_markerfive_marker", TODAY);
    counts.tally("compose.answered", "done outcome=MarkerSix shown=Marker_seven", TODAY);
    counts.flush();
    const text = readFileSync(path, "utf8").toLowerCase();
    for (const marker of ["markerone", "markertwo", "markerthree", "markerfour", "markerfive"])
      expect(text).not.toContain(marker);
    expect(text).not.toContain("markersix");
    expect(text).not.toContain("marker_seven");
    expect(today()["compose.failed"]).toBe(1);
    expect(today()["compose.typed"]).toBe(1);
  });

  it("counts no beat that is not a press's or Dictate's, and kinds still to come", () => {
    const counts = fresh();
    counts.tally("desktop.error", "helper exited", TODAY);
    counts.flush();
    expect(readSpeechCounts(path).days).toEqual({});
    counts.tally("dictate.typed", "", TODAY);
    counts.tally("compose.cancelled", "", TODAY);
    counts.flush();
    expect(today()).toEqual({ "compose.cancelled": 1, "dictate.typed": 1 });
  });

  it("puts a beat on its own day, and drops a day past what it keeps", () => {
    const counts = fresh();
    counts.tally("compose.pressed", "", dayAt(401));
    counts.flush();
    expect(Object.keys(readSpeechCounts(path).days)).toEqual(["2025-10-08"]);
    counts.tally("compose.pressed", "", dayAt(2));
    counts.tally("compose.pressed", "", dayAt(400));
    counts.tally("compose.pressed", "", TODAY);
    counts.flush();
    expect(Object.keys(readSpeechCounts(path).days)).toEqual([
      "2026-11-12",
      "2026-11-11",
      "2025-10-09",
    ]);
  });

  it("writes once, a second after the beats, and touches no file as it counts", () => {
    vi.useFakeTimers();
    const counts = fresh();
    vi.clearAllMocks();
    for (let n = 0; n < 10; n++) counts.tally("compose.pressed", "", TODAY);
    expect(fs.readFileSync).not.toHaveBeenCalled();
    expect(fs.writeFileSync).not.toHaveBeenCalled();
    expect(fs.renameSync).not.toHaveBeenCalled();
    vi.advanceTimersByTime(999);
    expect(fs.writeFileSync).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1);
    expect(fs.writeFileSync).toHaveBeenCalledTimes(1);
    expect(today()["compose.pressed"]).toBe(10);
  });

  it("never throws for a path it can't write, and replaces a file of rubbish", () => {
    const blocked = createTally({ path: join(path, "under-a-file", "x.json"), dayOf: utcDay });
    writeFileSync(path, "not json {");
    expect(() => blocked.tally("compose.pressed", "", TODAY)).not.toThrow();
    expect(() => blocked.flush()).not.toThrow();

    expect(readSpeechCounts(path)).toEqual({ v: 1, days: {} });
    const counts = fresh();
    counts.tally("compose.pressed", "", TODAY);
    counts.flush();
    expect(today()).toEqual({ "compose.pressed": 1 });
  });

  it("is written for a person to read with cat: newest day first, keys in order, one to a line", () => {
    const counts = fresh();
    counts.tally("compose.working", "", dayAt(2));
    counts.tally("compose.sent", "", TODAY);
    counts.tally("compose.pressed", "", dayAt(3));
    counts.tally("compose.answered", "done", TODAY);
    counts.tally("compose.pressed", "", TODAY);
    counts.flush();
    expect(readFileSync(path, "utf8")).toBe(
      [
        "{",
        '  "v": 1,',
        '  "days": {',
        '    "2026-11-12": {',
        '      "compose.answered": 1,',
        '      "compose.answered status=done": 1,',
        '      "compose.pressed": 1,',
        '      "compose.sent": 1',
        "    },",
        '    "2026-11-11": {',
        '      "compose.working": 1',
        "    },",
        '    "2026-11-10": {',
        '      "compose.pressed": 1',
        "    }",
        "  }",
        "}",
        "",
      ].join("\n"),
    );
    expect(readSpeechCounts(path)).toEqual({
      v: 1,
      days: {
        "2026-11-12": {
          "compose.answered": 1,
          "compose.answered status=done": 1,
          "compose.pressed": 1,
          "compose.sent": 1,
        },
        "2026-11-11": { "compose.working": 1 },
        "2026-11-10": { "compose.pressed": 1 },
      },
    });
  });
});

// Code review of PR #312: the counts are written at most once a second, on a timer that never
// holds the app open, so a press made in the second before Atlas quit was never written.
describe("this computer's own counter", () => {
  it("writes what it holds at once when the app quits", () => {
    const home = mkdtempSync(join(tmpdir(), "speech-home-"));
    const was = process.env["ATLAS_HOME"];
    process.env["ATLAS_HOME"] = home;
    try {
      tallySpeech("compose.pressed", "", TODAY);
      flushSpeech();
      const written = readSpeechCounts(join(home, "speech-counts.json"));
      expect(Object.values(written.days)).toEqual([{ "compose.pressed": 1 }]);
    } finally {
      if (was === undefined) delete process.env["ATLAS_HOME"];
      else process.env["ATLAS_HOME"] = was;
    }
  });
});
