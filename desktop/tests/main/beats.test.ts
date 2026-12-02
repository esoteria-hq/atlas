// The desktop's timings for the Trace: sent in order, held while the engine is out of reach and sent
// once it is back, never more than it holds.
import { EventEmitter } from "node:events";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterAll, describe, expect, it } from "vitest";
import type { WebContents } from "electron";
import type { DesktopBeat } from "../../src/contract/generated";
import { type ConnectionState, EngineError } from "../../src/shared/engine-client";
import { Beats, type BeatLine, beatErrors } from "../../src/main/beats";
import { LogFile, logWindow } from "../../src/main/log-file";

class FakeLine implements BeatLine {
  state: ConnectionState = "open";
  sent: DesktopBeat[][] = [];
  refuse = false;
  private listeners = new Set<(state: ConnectionState) => void>();

  async once(
    _method: "desktop.beats",
    params: { beats: DesktopBeat[] },
  ): Promise<{ kept: number }> {
    if (this.refuse || this.state !== "open") throw new Error("out of reach");
    this.sent.push(params.beats);
    return { kept: params.beats.length };
  }

  onState(listener: (state: ConnectionState) => void): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  become(state: ConnectionState): void {
    this.state = state;
    for (const listener of this.listeners) listener(state);
  }
}

// A Beats made without a tally counts into Atlas's home folder: this run's own, never the Mac's.
const home = process.env["ATLAS_HOME"];
process.env["ATLAS_HOME"] = mkdtempSync(join(tmpdir(), "beats-home-"));
afterAll(() => {
  if (home === undefined) delete process.env["ATLAS_HOME"];
  else process.env["ATLAS_HOME"] = home;
});

const settle = () => new Promise((resolve) => setTimeout(resolve, 0));

describe("the desktop's timings", () => {
  it("goes to the engine as it happens", async () => {
    const line = new FakeLine();
    const beats = new Beats(line, { now: () => 1_000_000 });

    beats.beat("compose.sent", "s1");
    await settle();

    expect(line.sent).toEqual([
      [{ kind: "compose.sent", at: 1_000, session_id: "s1", detail: "" }],
    ]);
  });

  it("holds what happens while the engine is out of reach and sends it once it is back", async () => {
    const line = new FakeLine();
    line.state = "reconnecting";
    const beats = new Beats(line, { now: () => 2_000_000 });

    beats.beat("compose.failed", null, "Atlas can't be reached");
    beats.beat("desktop.error", null, "helper exited");
    await settle();
    expect(line.sent).toEqual([]);
    line.become("open");
    await settle();

    expect(line.sent.flat().map((beat) => beat.kind)).toEqual(["compose.failed", "desktop.error"]);
  });

  it("sends a batch that got no answer again as it was, then what waits past it within what it holds", async () => {
    const line = new FakeLine();
    line.refuse = true;
    const beats = new Beats(line, { now: () => 3_000_000, holds: 2 });

    beats.beat("compose.pressed", null);
    beats.beat("compose.working", null);
    beats.beat("compose.sent", "s1");
    await settle();
    line.refuse = false;
    line.become("open");
    await settle();

    expect(line.sent.map((batch) => batch.map((beat) => beat.kind))).toEqual([
      ["compose.pressed"],
      ["compose.working", "compose.sent"],
    ]);
  });
});

describe("timings the engine refuses", () => {
  it("are dropped, so the next still go", async () => {
    const line = new FakeLine();
    const beats = new Beats(line, { now: () => 4_000_000 });
    const answered = line.once.bind(line);
    let refusals = 1;
    line.once = async (method, params) => {
      if (refusals-- > 0) throw new EngineError(-32602, "no such beat");
      return answered(method, params);
    };

    beats.beat("compose.sent", "s1");
    await settle();
    beats.beat("compose.typed", "s1", "Mail");
    await settle();

    expect(line.sent.flat().map((beat) => beat.kind)).toEqual(["compose.typed"]);
  });
});

// The desktop updates on its own schedule: an engine still on the contract before errors kept
// 4,000 characters refuses a batch holding a longer one as invalid (-32602).
describe("an engine that keeps 300 characters of an error", () => {
  /** An engine refusing any batch with a detail over `most` characters, as `DesktopBeatsParams`
   * did; how many batches it was sent, refused ones too. */
  const engineKeeping = (line: FakeLine, most: number) => {
    const answered = line.once.bind(line);
    let tries = 0;
    line.once = async (method, params) => {
      tries += 1;
      if (params.beats.some((beat) => beat.detail.length > most))
        throw new EngineError(-32602, "Invalid params");
      return answered(method, params);
    };
    return { tries: () => tries };
  };

  it("still gets every beat of the batch, the error cut to 300 characters", async () => {
    const line = new FakeLine();
    line.state = "reconnecting";
    engineKeeping(line, 300);
    const beats = new Beats(line, { now: () => 12_000_000 });

    beats.beat("compose.pressed", "s1", "where=app");
    beats.beat("desktop.error", "s1", "TypeError: rows\n".repeat(100));
    beats.beat("compose.sent", "s1");
    line.become("open");
    await settle();

    const sent = line.sent.flat();
    expect(sent.map((beat) => [beat.kind, beat.detail.length])).toEqual([
      ["compose.pressed", 9],
      ["desktop.error", 300],
      ["compose.sent", 0],
    ]);
    expect(sent[1]?.detail).toBe("TypeError: rows\n".repeat(100).slice(0, 300));
  });

  it("refusing the cut batch too, drops it once and sends what comes next", async () => {
    const line = new FakeLine();
    const engine = engineKeeping(line, 10);
    const beats = new Beats(line, { now: () => 13_000_000 });

    beats.beat("desktop.error", null, "y".repeat(1_000));
    await settle();
    await settle();
    beats.beat("compose.typed", "s1", "Mail");
    await settle();

    expect(engine.tries()).toBe(3);
    expect(line.sent.flat().map((beat) => beat.kind)).toEqual(["compose.typed"]);
  });

  it("is not what an engine keeping 4,000 characters gets", async () => {
    const line = new FakeLine();
    const engine = engineKeeping(line, 4_000);
    const beats = new Beats(line, { now: () => 14_000_000 });

    beats.beat("desktop.error", "s1", "z".repeat(5_000));
    await settle();

    expect(engine.tries()).toBe(1);
    expect(line.sent.flat().map((beat) => beat.detail.length)).toEqual([4_000]);
  });
});

describe("timings whose sending failed before the engine answered", () => {
  it("wait for the engine to be back", async () => {
    const line = new FakeLine();
    const beats = new Beats(line, { now: () => 5_000_000 });
    const answered = line.once.bind(line);
    let failures = 1;
    line.once = async (method, params) => {
      if (failures-- > 0) throw new EngineError(null, "connection closed");
      return answered(method, params);
    };

    beats.beat("compose.sent", "s1");
    await settle();
    line.become("open");
    await settle();

    expect(line.sent.flat().map((beat) => beat.kind)).toEqual(["compose.sent"]);
  });

  it("go again as the batch they were, under its key, with what came after sent next", async () => {
    const line = new FakeLine();
    const beats = new Beats(line, { now: () => 6_000_000 });
    const answered = line.once.bind(line);
    let lost = 1;
    // The engine keeps the batch, but its answer is lost on the way back.
    line.once = async (method, params) => {
      const kept = await answered(method, params);
      if (lost-- > 0) throw new EngineError(null, "connection closed");
      return kept;
    };

    beats.beat("compose.sent", "s1");
    await settle();
    beats.beat("compose.typed", "s1", "Mail");
    await settle();
    line.become("open");
    await settle();

    // The same batch again is the same intent, so the engine answers it from its key.
    const kinds = line.sent.map((batch) => batch.map((beat) => beat.kind));
    expect(kinds).toEqual([["compose.sent"], ["compose.sent"], ["compose.typed"]]);
  });
});

// FIX-SPEC-QUEUE Q2 (Q-R1): every beat is counted on this computer at the one door, first, whether
// it reaches the engine or not.
describe("the speech count's door", () => {
  type Counted = [kind: string, detail: string, atMs: number];
  const counter = () => {
    const counted: Counted[] = [];
    return { counted, tally: (...beat: Counted) => void counted.push(beat) };
  };

  it("counts each beat once, with its kind, detail and time", async () => {
    const line = new FakeLine();
    const { counted, tally } = counter();
    const beats = new Beats(line, { now: () => 7_000_000, tally });

    beats.beat("compose.pressed", null, "where=app look=picture follow=0 app=Mail");
    beats.beat("compose.answered", "s1", "done shown=card ms=1840", 7_001_840);
    await settle();

    expect(counted).toEqual([
      ["compose.pressed", "where=app look=picture follow=0 app=Mail", 7_000_000],
      ["compose.answered", "done shown=card ms=1840", 7_001_840],
    ]);
  });

  it("counts a beat while the engine is out of reach", () => {
    const line = new FakeLine();
    line.state = "closed";
    const { counted, tally } = counter();
    const beats = new Beats(line, { now: () => 8_000_000, tally });

    beats.beat("compose.pressed", null);

    expect(counted).toEqual([["compose.pressed", "", 8_000_000]]);
    expect(line.sent).toEqual([]);
  });

  it("has counted a beat later dropped for room", async () => {
    const line = new FakeLine();
    line.state = "reconnecting";
    const { counted, tally } = counter();
    const beats = new Beats(line, { now: () => 9_000_000, holds: 1, tally });

    beats.beat("compose.pressed", null);
    beats.beat("compose.working", null);
    line.become("open");
    await settle();

    expect(line.sent.flat().map((beat) => beat.kind)).toEqual(["compose.working"]);
    expect(counted.map(([kind]) => kind)).toEqual(["compose.pressed", "compose.working"]);
  });
});

// An error the main window logs reaches the Trace under the chat open in it then, with enough of
// its stack to read; any other error (main's own, another window's) under no chat. Every other
// beat stays a short word.
describe("an error the desktop logs", () => {
  const stack = `TypeError: cannot read 'rows' password="private words"\n${"    at render (Chat.tsx:12)\n".repeat(200)}`;

  /** A window's page as the log hears it: its console's messages. */
  const page = () => {
    const contents = new EventEmitter();
    return {
      contents: contents as unknown as WebContents,
      logs: (level: string, message: string) =>
        contents.emit("console-message", { level, message, sourceId: "app.js", lineNumber: 1 }),
    };
  };

  /** The log, its errors as beats, and the main window's page showing `open`'s chat. */
  const desktop = (open: () => string | null) => {
    const line = new FakeLine();
    const beats = new Beats(line, { now: () => 10_000_000 });
    const log = new LogFile(mkdtempSync(join(tmpdir(), "beats-log-")));
    const main = page();
    const capsule = page();
    logWindow(log, main.contents);
    logWindow(log, capsule.contents);
    beatErrors(log, beats.beat, (from) => (from === main.contents ? open() : null));
    return { line, log, main, capsule };
  };

  it("from the main window goes as a beat of the chat open in it, scrubbed, its first 4,000 characters", async () => {
    let open: string | null = "s-acme";
    const { line, main } = desktop(() => open);

    main.logs("error", stack);
    open = null;
    main.logs("error", "Uncaught TypeError: home");
    main.logs("warning", "slow helper");
    await settle();

    const sent = line.sent.flat();
    expect(sent.map((beat) => [beat.kind, beat.session_id])).toEqual([
      ["desktop.error", "s-acme"],
      ["desktop.error", null],
    ]);
    expect(sent[0]?.detail).toHaveLength(4_000);
    expect(sent[0]?.detail).toContain("[window] TypeError: cannot read 'rows'");
    expect(sent[0]?.detail).not.toContain("private words");
  });

  it("from main itself or another window goes with no chat, whatever the main window shows", async () => {
    const { line, log, capsule } = desktop(() => "s-acme");

    log.write("error", "[keys] the helper exited");
    capsule.logs("error", "Uncaught TypeError: capsule");
    await settle();

    expect(line.sent.flat().map((beat) => [beat.detail.split(" (")[0], beat.session_id])).toEqual([
      ["[keys] the helper exited", null],
      ["[window] Uncaught TypeError: capsule", null],
    ]);
  });

  it("keeps its long detail, where any other beat keeps 300 characters", async () => {
    const line = new FakeLine();
    const beats = new Beats(line, { now: () => 11_000_000 });

    beats.beat("compose.failed", "s1", "x".repeat(1_000));
    beats.beat("desktop.error", "s1", "y".repeat(5_000));
    await settle();

    expect(line.sent.flat().map((beat) => beat.detail.length)).toEqual([300, 4_000]);
  });
});
