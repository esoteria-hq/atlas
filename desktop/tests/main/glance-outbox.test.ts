// Kept Glances wait on disk and go to the engine oldest first, leaving only once it confirms them.
import { mkdir, mkdtemp, readdir, rm, stat, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { DesktopGlancesParams, Glance } from "../../src/contract/generated";
import { RPC_ERROR_CODES } from "../../src/contract/generated";
import { forgetGlanceOutbox, holdGlanceOutbox, releaseGlanceOutbox } from "../../src/main/glances";
import { GlanceOutbox, type GlanceLine, SEND_EVERY_MS } from "../../src/main/glances/outbox";
import { GlanceTally } from "../../src/main/glances/tally";
import { type SocketConnectionState, EngineError } from "../../src/shared/engine-client";

const fsOps = vi.hoisted(() => ({ mkdir: 0, chmod: 0, readdir: 0, tracked: "" }));

vi.mock("node:fs/promises", async (load) => {
  const fs = await load<typeof import("node:fs/promises")>();
  const matches = (target: unknown) => fsOps.tracked !== "" && String(target) === fsOps.tracked;
  return {
    ...fs,
    mkdir: (async (...args: Parameters<typeof fs.mkdir>) => {
      if (matches(args[0])) fsOps.mkdir += 1;
      return fs.mkdir(...args);
    }) as typeof fs.mkdir,
    chmod: (async (...args: Parameters<typeof fs.chmod>) => {
      if (matches(args[0])) fsOps.chmod += 1;
      return fs.chmod(...args);
    }) as typeof fs.chmod,
    readdir: (async (...args: Parameters<typeof fs.readdir>) => {
      if (matches(args[0])) fsOps.readdir += 1;
      return fs.readdir(...args);
    }) as typeof fs.readdir,
  };
});

class FakeLine implements GlanceLine {
  state: SocketConnectionState = "open";
  sent: DesktopGlancesParams[] = [];
  failing: Error | null = null;
  refusing = new Set<string>();
  private listeners = new Set<(state: SocketConnectionState) => void>();

  onRequest: () => void = () => undefined;

  async once(_method: "desktop.glances", params: DesktopGlancesParams) {
    this.onRequest();
    if (this.state !== "open") throw new EngineError(null, "out of reach");
    if (this.failing) throw this.failing;
    if (params.glances.some((glance) => this.refusing.has(glance.id)))
      throw new EngineError(RPC_ERROR_CODES.INVALID_PARAMS, "Invalid params");
    this.sent.push(params);
    return { kept: params.glances.length };
  }

  onState(listener: (state: SocketConnectionState) => void): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  become(state: SocketConnectionState): void {
    this.state = state;
    for (const listener of this.listeners) listener(state);
  }

  ids(): string[][] {
    return this.sent.map((batch) => batch.glances.map((glance) => glance.id));
  }
}

const glance = (id: string, takenAt: number): Glance => ({
  id,
  taken_at: takenAt,
  app: "Dia",
  bundle_id: "company.thebrowser.dia",
  title: `Page ${id}`,
  url: `https://example.com/${id}`,
  text: `The words on page ${id}`,
});

describe("the Glance outbox", () => {
  let directory = "";
  let line: FakeLine;
  let logged: string[];
  let on: boolean;
  let signedIn: string | null;
  const boxes: GlanceOutbox[] = [];

  const outbox = () => {
    const box = new GlanceOutbox({
      directory,
      line,
      deviceId: () => "mac-1",
      switchedOn: () => on,
      signedIn: () => signedIn,
      tally: new GlanceTally((text) => logged.push(text)),
    });
    boxes.push(box);
    return box;
  };

  beforeEach(async () => {
    directory = join(await mkdtemp(join(tmpdir(), "atlas-glances-")), "glance-outbox");
    line = new FakeLine();
    logged = [];
    on = true;
    signedIn = "dana";
  });

  afterEach(async () => {
    fsOps.tracked = "";
    for (const box of boxes.splice(0)) box.stop();
    vi.useRealTimers();
    vi.unstubAllEnvs();
    await rm(directory, { recursive: true, force: true });
  });

  it("keeps each Glance in a file only the user can read, until the engine has it", async () => {
    line.state = "reconnecting";
    const box = outbox();

    await box.put(glance("a", 1_000));
    await box.send();

    const files = await readdir(directory);
    expect(files).toHaveLength(1);
    // Windows has no file modes: the user's profile folder's ACL keeps it theirs.
    if (process.platform !== "win32") {
      expect((await stat(join(directory, files[0] ?? ""))).mode & 0o777).toBe(0o600);
      expect((await stat(directory)).mode & 0o777).toBe(0o700);
    }
    expect(line.sent).toEqual([]);
  });

  it("sends what is held after quitting and starting again, oldest first, then lets it go", async () => {
    line.state = "reconnecting";
    const before = outbox();
    await before.put(glance("later", 2_000));
    await before.put(glance("earlier", 1_000));
    before.stop();

    line.state = "open";
    const after = outbox();
    await after.send();

    expect(line.sent).toEqual([
      { device_id: "mac-1", glances: [glance("earlier", 1_000), glance("later", 2_000)] },
    ]);
    expect(await readdir(directory)).toEqual([]);
  });

  it("sends at most 50 in a batch", async () => {
    const box = outbox();
    line.state = "reconnecting";
    for (let n = 0; n < 120; n += 1) await box.put(glance(`g${n}`, 1_000 + n));
    line.state = "open";

    await box.send();

    expect(line.sent.map((batch) => batch.glances.length)).toEqual([50, 50, 20]);
    expect(line.ids().flat()).toEqual(Array.from({ length: 120 }, (_, n) => `g${n}`));
  });

  it("keeps a batch the engine didn't confirm, refused or out of reach, to send again", async () => {
    const box = outbox();
    line.failing = new EngineError(RPC_ERROR_CODES.INVALID_PARAMS, "Glances isn't switched on");
    await box.put(glance("a", 1_000));
    await box.send();
    line.failing = new EngineError(null, "the connection dropped");
    await box.send();
    expect(await readdir(directory)).toHaveLength(1);

    line.failing = null;
    await box.send();

    expect(line.ids()).toEqual([["a"]]);
    expect(await readdir(directory)).toEqual([]);
  });

  it("drops only a Glance the engine refuses, saying so without its words, and sends the rest", async () => {
    const warned = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    const box = outbox();
    line.refusing.add("bad");
    await box.put(glance("a", 1_000));
    await box.put(glance("bad", 2_000));
    await box.put(glance("c", 3_000));

    await box.send();
    await box.put(glance("d", 4_000));
    await box.send();

    expect(line.ids().flat()).toEqual(["a", "c", "d"]);
    expect(await readdir(directory)).toEqual([]);
    const said = warned.mock.calls.map((call) => String(call[0]));
    warned.mockRestore();
    expect(said).toEqual(["[glances] the engine refused Glance bad; it was dropped"]);
    expect(said.join("")).not.toContain("The words on page");
  });

  it("sends every few minutes and as soon as the engine is back", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    line.state = "reconnecting";
    const box = outbox();
    box.start();
    await box.put(glance("a", 1_000));

    line.become("open");
    await vi.waitFor(() => expect(line.ids()).toEqual([["a"]]));

    await box.put(glance("b", 2_000));
    expect(line.ids()).toEqual([["a"]]);
    await vi.advanceTimersByTimeAsync(SEND_EVERY_MS);
    await vi.waitFor(() => expect(line.ids()).toEqual([["a"], ["b"]]));
  });

  it("sends again once a send under way ends, when the engine came back meanwhile", async () => {
    await outbox().put(glance("a", 1_000));
    const box = outbox();
    const once = line.once.bind(line);
    let lost: () => void = () => undefined;
    let asked = false;
    line.once = async () => {
      line.once = once;
      asked = true;
      await new Promise<void>((done) => (lost = done));
      throw new EngineError(null, "out of reach");
    };
    box.start();
    await vi.waitFor(() => expect(asked).toBe(true));

    line.become("reconnecting");
    line.become("open");
    lost();

    await vi.waitFor(() => expect(line.ids()).toEqual([["a"]]));
  });

  it("sends nothing while the Glances switch is off, and keeps what it holds", async () => {
    on = false;
    const box = outbox();
    await box.put(glance("a", 1_000));

    await box.send();

    expect(line.sent).toEqual([]);
    expect(await readdir(directory)).toHaveLength(1);
  });

  it("says in the log what it sent and what it holds while the engine is out of reach", async () => {
    const box = outbox();
    await box.put(glance("a", 1_000));
    await box.send();
    line.state = "reconnecting";
    await box.put(glance("b", 2_000));
    await box.put(glance("c", 3_000));
    await box.send();

    box.tally.report();

    expect(logged).toEqual([
      "1 sent, 0 dropped as near-copies, 0 dropped as never read, 0 dropped as an account not connected, 2 held while offline",
    ]);
  });

  it("held for Forget everything, empties and sends or keeps nothing until it is let go", async () => {
    line.state = "reconnecting";
    const box = outbox();
    await box.put(glance("a", 1_000));
    await box.put(glance("b", 2_000));

    await box.hold();
    line.state = "open";
    await box.send();
    await box.put(glance("c", 3_000));

    expect(await readdir(directory)).toEqual([]);
    expect(line.sent).toEqual([]);

    box.release();
    await box.put(glance("d", 4_000));
    await box.send();
    expect(line.ids()).toEqual([["d"]]);
  });

  it("held while sending, stops after the batch under way and sends nothing more", async () => {
    line.state = "reconnecting";
    const box = outbox();
    for (let n = 0; n < 120; n += 1) await box.put(glance(`g${n}`, 1_000 + n));
    line.state = "open";
    let held: Promise<void> | undefined;
    line.onRequest = () => {
      held ??= box.hold();
    };

    await box.send();
    await held;

    expect(line.sent.map((batch) => batch.glances.length)).toEqual([50]);
    expect(await readdir(directory)).toEqual([]);
  });

  it("is held by Forget everything on this computer, before Glances started too", async () => {
    vi.stubEnv("ATLAS_HOME", join(directory, ".."));
    line.state = "reconnecting";
    const box = outbox();
    await box.put(glance("a", 1_000));
    box.stop();

    await holdGlanceOutbox();
    releaseGlanceOutbox();

    expect(await readdir(directory).catch(() => [])).toEqual([]);
  });

  it("sends a Glance only under the sign-in it was taken in: whoever signs in next never sends it", async () => {
    line.state = "reconnecting";
    const box = outbox();
    await box.put(glance("from-dana", 1_000));

    signedIn = "sam";
    line.state = "open";
    await box.send();
    expect(line.sent).toEqual([]);
    expect(await readdir(directory)).toEqual([]);

    await box.put(glance("from-sam", 2_000));
    await box.send();
    expect(line.ids()).toEqual([["from-sam"]]);
  });

  it("keeps no Glance taken while this computer is signed out", async () => {
    signedIn = null;
    const box = outbox();

    await box.put(glance("from-nobody", 1_000));
    signedIn = "dana";
    await box.send();

    expect(line.sent).toEqual([]);
    expect(await readdir(directory).catch(() => [])).toEqual([]);
  });

  it("lets go of a Glance that names no sign-in", async () => {
    await mkdir(directory, { recursive: true });
    await writeFile(
      join(directory, "000000000000500-older.json"),
      JSON.stringify(glance("older", 500)),
    );
    const box = outbox();

    await box.send();

    expect(line.sent).toEqual([]);
    expect(await readdir(directory)).toEqual([]);
  });

  it("emptied at sign-out, deletes what waits and keeps the Glances taken after; twice, the same", async () => {
    vi.stubEnv("ATLAS_HOME", join(directory, ".."));
    line.state = "reconnecting";
    const box = outbox();
    await box.put(glance("a", 1_000));
    await box.put(glance("b", 2_000));

    await forgetGlanceOutbox();
    await forgetGlanceOutbox();
    expect(await readdir(directory).catch(() => [])).toEqual([]);

    await box.put(glance("c", 3_000));
    line.state = "open";
    await box.send();
    expect(line.ids()).toEqual([["c"]]);
  });

  it("lets go of a file it can't read, so it never holds the rest up", async () => {
    await mkdir(directory, { recursive: true });
    await writeFile(join(directory, "000000000000500-broken.json"), "{not json");
    const box = outbox();
    await box.put(glance("a", 1_000));

    await box.send();

    expect(line.ids()).toEqual([["a"]]);
    expect(await readdir(directory)).toEqual([]);
  });

  it("prepares the folder once, skips re-scanning disk under maxHeld, and recovers if the folder is deleted", async () => {
    await mkdir(directory, { recursive: true });
    await writeFile(
      join(directory, "000000001000000-pre1.json"),
      JSON.stringify({ ...glance("pre1", 1_000), signed_in: "dana" }),
    );
    await writeFile(
      join(directory, "000000002000000-pre2.json"),
      JSON.stringify({ ...glance("pre2", 2_000), signed_in: "dana" }),
    );

    const box = new GlanceOutbox({
      directory,
      line,
      deviceId: () => "mac-1",
      switchedOn: () => on,
      signedIn: () => signedIn,
      tally: new GlanceTally((text) => logged.push(text)),
      maxHeld: 4,
    });
    boxes.push(box);

    fsOps.tracked = directory;
    fsOps.mkdir = 0;
    fsOps.chmod = 0;
    fsOps.readdir = 0;

    await box.put(glance("g3", 3_000));
    await box.put(glance("g4", 4_000));

    expect(fsOps.mkdir).toBe(1);
    expect(fsOps.readdir).toBe(1);

    await box.put(glance("g5", 5_000));
    fsOps.tracked = "";
    const afterTrim = (await readdir(directory)).sort();
    expect(afterTrim.map((name) => name.split("-")[1])).toEqual([
      "pre2.json",
      "g3.json",
      "g4.json",
      "g5.json",
    ]);

    await rm(directory, { recursive: true, force: true });
    fsOps.tracked = directory;
    fsOps.mkdir = 0;
    fsOps.readdir = 0;

    await box.put(glance("g6", 6_000));
    await box.put(glance("g7", 7_000));

    expect(fsOps.mkdir).toBe(1);
    expect(fsOps.readdir).toBe(1);
    fsOps.tracked = "";
    const afterRecreate = (await readdir(directory)).sort();
    expect(afterRecreate.map((name) => name.split("-")[1])).toEqual(["g6.json", "g7.json"]);
  });
});
