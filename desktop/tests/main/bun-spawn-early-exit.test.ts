import { execFile, spawn } from "node:child_process";
import { chmodSync, existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeAll, describe, expect, it } from "vitest";
import { planPrograms } from "../../src/main/self-hosting/plan-programs";
import {
  type BunSpawnFn,
  type BunSpawnHost,
  deferEarlySpawnExit,
  installDeferredEarlySpawnExit,
  isEarlySpawnExitDeferred,
} from "../bun-spawn-early-exit";

const bunHost = (globalThis as { Bun?: BunSpawnHost }).Bun;
const temps: string[] = [];

const makeTemp = (): string => {
  const dir = mkdtempSync(join(tmpdir(), "atlas-bun-spawn-early-exit-"));
  temps.push(dir);
  return dir;
};

afterEach(() => {
  for (const dir of temps.splice(0)) rmSync(dir, { recursive: true, force: true });
});

beforeAll(async () => {
  // Load Bun's internal stdio stream module while process.nextTick is untouched so it never
  // caches the temporary nextTick drain used below to simulate JSC's native->JS boundary.
  await new Promise<void>((resolve) => {
    const child = spawn(process.execPath, ["-e", ""], { stdio: ["ignore", "pipe", "pipe"] });
    child.on("close", () => resolve());
  });
});

/** Wraps a real Bun.spawn so options.onExit runs synchronously and drains nextTick before
 * Bun.spawn returns, replicating oven-sh/bun#45483 on macOS. */
function makeEarlyExitSpawn(
  realSpawn: BunSpawnFn,
  { omitPipes = false }: { omitPipes?: boolean } = {},
): BunSpawnFn {
  return function earlyExitSpawn(this: unknown, ...args: unknown[]): unknown {
    const isTwoArg = Array.isArray(args[0]);
    const optsIndex = isTwoArg ? 1 : 0;
    const rawOpts = args[optsIndex];
    const opts =
      rawOpts !== null && typeof rawOpts === "object"
        ? (rawOpts as Record<string, unknown>)
        : undefined;
    const onExit = opts?.["onExit"];
    const nextArgs = [...args];
    if (opts) nextArgs[optsIndex] = { ...opts, onExit: undefined };
    const handle = realSpawn.apply(this, nextArgs) as {
      pid: number;
      stdout?: unknown;
      stderr?: unknown;
      stdin?: unknown;
      kill?: () => void;
    };
    const returnedHandle = omitPipes
      ? { pid: handle.pid, kill: handle.kill?.bind(handle) }
      : handle;
    if (typeof onExit === "function") {
      const queued: Array<() => void> = [];
      const origNextTick = process.nextTick;
      process.nextTick = ((fn: (...a: unknown[]) => void, ...a: unknown[]) => {
        queued.push(() => fn(...a));
      }) as typeof process.nextTick;
      try {
        (onExit as (...a: unknown[]) => void)(returnedHandle, 0, null, undefined);
        while (queued.length > 0) queued.shift()?.();
      } finally {
        process.nextTick = origNextTick;
      }
    }
    return returnedHandle;
  };
}

function withBunSpawn<T>(impl: BunSpawnFn, fn: () => T): T {
  if (!bunHost?.spawn) throw new Error("Expected Bun.spawn to exist under bun test");
  const saved = bunHost.spawn;
  bunHost.spawn = impl;
  try {
    return fn();
  } finally {
    bunHost.spawn = saved;
  }
}

async function withBunSpawnAsync<T>(impl: BunSpawnFn, fn: () => Promise<T>): Promise<T> {
  if (!bunHost?.spawn) throw new Error("Expected Bun.spawn to exist under bun test");
  const saved = bunHost.spawn;
  bunHost.spawn = impl;
  try {
    return await fn();
  } finally {
    bunHost.spawn = saved;
  }
}

describe("deferEarlySpawnExit", () => {
  it("defers a synchronous onExit from 1-arg Bun.spawn(options) until process.nextTick after return", async () => {
    const order: string[] = [];
    const seen: unknown[][] = [];
    const fakeHandle = { pid: 1234 };
    const raw: BunSpawnFn = (opts) => {
      const onExit = (opts as { onExit?: (...a: unknown[]) => void }).onExit;
      order.push("inside-spawn");
      onExit?.(fakeHandle, 2, null, undefined);
      order.push("before-return");
      return fakeHandle;
    };

    const wrapped = deferEarlySpawnExit(raw);
    const returned = wrapped({
      cmd: ["/bin/true"],
      onExit: (...exitArgs: unknown[]) => {
        order.push("onExit");
        seen.push(exitArgs);
      },
    });
    order.push("after-return");

    expect(returned).toBe(fakeHandle);
    expect(order).toEqual(["inside-spawn", "before-return", "after-return"]);
    expect(seen).toEqual([]);

    await new Promise<void>((resolve) => process.nextTick(resolve));
    expect(order).toEqual(["inside-spawn", "before-return", "after-return", "onExit"]);
    expect(seen).toEqual([[fakeHandle, 2, null, undefined]]);
  });

  it("defers a synchronous onExit from 2-arg Bun.spawn(cmd, options)", async () => {
    const events: string[] = [];
    const fakeHandle = { pid: 5678 };
    const raw: BunSpawnFn = (_cmd, opts) => {
      const onExit = (opts as { onExit?: (...a: unknown[]) => void }).onExit;
      onExit?.(fakeHandle, 0, null, undefined);
      return fakeHandle;
    };

    const wrapped = deferEarlySpawnExit(raw);
    const returned = wrapped(["/bin/true"], {
      onExit: () => events.push("onExit"),
    });
    events.push("after-return");

    expect(returned).toBe(fakeHandle);
    expect(events).toEqual(["after-return"]);

    await new Promise<void>((resolve) => process.nextTick(resolve));
    expect(events).toEqual(["after-return", "onExit"]);
  });

  it("forwards asynchronous onExit directly and does not fire onExit when spawn throws", () => {
    let savedOnExit: ((...a: unknown[]) => void) | undefined;
    const called: unknown[][] = [];
    const raw: BunSpawnFn = (opts) => {
      savedOnExit = (opts as { onExit?: (...a: unknown[]) => void }).onExit;
      return { pid: 99 };
    };
    const wrapped = deferEarlySpawnExit(raw);
    wrapped({ onExit: (...a: unknown[]) => called.push(a) });
    savedOnExit?.({ pid: 99 }, 0, null, undefined);
    expect(called).toEqual([[{ pid: 99 }, 0, null, undefined]]);

    const throwing: BunSpawnFn = (opts) => {
      const onExit = (opts as { onExit?: (...a: unknown[]) => void }).onExit;
      onExit?.({ pid: 1 }, 1, null, undefined);
      throw new Error("ENOENT");
    };
    const onExitAfterThrow: unknown[][] = [];
    expect(() =>
      deferEarlySpawnExit(throwing)({ onExit: (...a: unknown[]) => onExitAfterThrow.push(a) }),
    ).toThrow("ENOENT");
    expect(onExitAfterThrow).toEqual([]);
  });

  it("is installed idempotently on Bun.spawn by bun-setup.ts", () => {
    expect(isEarlySpawnExitDeferred(bunHost?.spawn)).toBe(true);
    expect(installDeferredEarlySpawnExit(bunHost)).toBe(false);

    const fakeHost: BunSpawnHost = { spawn: () => ({ pid: 1 }) };
    expect(installDeferredEarlySpawnExit(fakeHost)).toBe(true);
    expect(isEarlySpawnExitDeferred(fakeHost.spawn)).toBe(true);
    expect(installDeferredEarlySpawnExit(fakeHost)).toBe(false);
  });

  it("keeps child.exitCode null on return and delivers spawn, exit, close, and stdio for node:child_process.spawn", async () => {
    if (!bunHost?.spawn) throw new Error("Expected Bun.spawn to exist under bun test");
    const wrapped = deferEarlySpawnExit(makeEarlyExitSpawn(bunHost.spawn));

    const ignoreChild = withBunSpawn(wrapped, () =>
      spawn(process.execPath, ["-e", ""], { stdio: ["ignore", "ignore", "ignore"] }),
    );
    expect(ignoreChild.exitCode).toBeNull();
    const ignoreEvents: string[] = [];
    ignoreChild.on("spawn", () => ignoreEvents.push("spawn"));
    ignoreChild.on("exit", (code) => ignoreEvents.push(`exit:${String(code)}`));
    const ignoreClosed = await Promise.race([
      new Promise<string>((resolve) =>
        ignoreChild.on("close", (code) => {
          ignoreEvents.push(`close:${String(code)}`);
          resolve("closed");
        }),
      ),
      new Promise<string>((resolve) => setTimeout(() => resolve("timed-out"), 1_000)),
    ]);
    expect(ignoreClosed).toBe("closed");
    expect(ignoreEvents).toEqual(["spawn", "exit:0", "close:0"]);

    const pipeChild = withBunSpawn(wrapped, () =>
      spawn(
        process.execPath,
        ["-e", "process.stdout.write('hello'); process.stderr.write('oops')"],
        { stdio: ["ignore", "pipe", "pipe"] },
      ),
    );
    expect(pipeChild.exitCode).toBeNull();
    const pipeEvents: string[] = [];
    let out = "";
    let err = "";
    pipeChild.stdout.on("data", (chunk: Buffer) => {
      out += chunk.toString();
    });
    pipeChild.stderr.on("data", (chunk: Buffer) => {
      err += chunk.toString();
    });
    pipeChild.on("spawn", () => pipeEvents.push("spawn"));
    pipeChild.on("exit", (code) => pipeEvents.push(`exit:${String(code)}`));
    const pipeClosed = await Promise.race([
      new Promise<string>((resolve) =>
        pipeChild.on("close", (code) => {
          pipeEvents.push(`close:${String(code)}`);
          resolve("closed");
        }),
      ),
      new Promise<string>((resolve) => setTimeout(() => resolve("timed-out"), 2_000)),
    ]);
    expect(pipeClosed).toBe("closed");
    expect(pipeEvents).toEqual(["spawn", "exit:0", "close:0"]);
    expect(out).toBe("hello");
    expect(err).toBe("oops");
  });

  it("delivers execFile callbacks when Bun.spawn fires onExit synchronously", async () => {
    if (!bunHost?.spawn) throw new Error("Expected Bun.spawn to exist under bun test");
    const wrapped = deferEarlySpawnExit(makeEarlyExitSpawn(bunHost.spawn, { omitPipes: true }));

    const outcome = await Promise.race([
      new Promise<string>((resolve) => {
        withBunSpawn(wrapped, () =>
          execFile(process.execPath, ["-e", ""], (error) => {
            resolve(error ? `error:${error.message}` : "called-back");
          }),
        );
      }),
      new Promise<string>((resolve) => setTimeout(() => resolve("timed-out"), 1_000)),
    ]);
    expect(outcome).toBe("called-back");
  });

  it.skipIf(process.platform === "win32")(
    "resolves planPrograms.signIn and clears claude.sign-out-due when Bun.spawn fires onExit synchronously",
    async () => {
      if (!bunHost?.spawn) throw new Error("Expected Bun.spawn to exist under bun test");
      const root = makeTemp();
      const home = join(root, "home");
      const bin = join(home, ".local", "bin");
      const atlasHome = join(root, "atlas");
      mkdirSync(bin, { recursive: true });
      mkdirSync(join(atlasHome, "plans", "claude"), { recursive: true });

      const marker = join(atlasHome, "plans", "claude.sign-out-due");
      writeFileSync(marker, "");
      const fakeClaude = join(bin, "claude");
      writeFileSync(fakeClaude, "#!/bin/sh\nexit 0\n");
      chmodSync(fakeClaude, 0o755);

      const programs = planPrograms({
        home,
        atlasHome,
        root,
        environment: async () => ({ PATH: bin }),
        install: async () => undefined,
        open: async () => undefined,
        log: () => undefined,
      });

      const wrapped = deferEarlySpawnExit(makeEarlyExitSpawn(bunHost.spawn, { omitPipes: true }));
      const outcome = await withBunSpawnAsync(wrapped, () =>
        Promise.race([
          programs.signIn("claude", "atlas"),
          new Promise<string>((resolve) => setTimeout(() => resolve("timed-out"), 1_000)),
        ]),
      );
      expect(outcome).toBe("done");
      expect(existsSync(marker)).toBe(false);
    },
  );
});
