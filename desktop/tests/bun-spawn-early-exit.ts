// Defers synchronous Bun.spawn onExit callbacks until process.nextTick after Bun.spawn returns.
// Under `bun test` on macOS (oven-sh/bun#45483), Bun.spawn can invoke onExit and drain nextTick
// before returning, causing node:child_process to emit 'exit' and 'close' before spawn() returns.

export type BunSpawnFn = (...args: unknown[]) => unknown;

export interface BunSpawnHost {
  spawn?: BunSpawnFn;
}

interface CapturedExit {
  readonly receiver: unknown;
  readonly args: unknown[];
}

const DEFERRED = new WeakSet<BunSpawnFn>();

export function isEarlySpawnExitDeferred(fn: unknown): boolean {
  return typeof fn === "function" && DEFERRED.has(fn as BunSpawnFn);
}

export function deferEarlySpawnExit(rawSpawn: BunSpawnFn): BunSpawnFn {
  if (DEFERRED.has(rawSpawn)) return rawSpawn;
  const deferredBunSpawn: BunSpawnFn = function deferredBunSpawn(
    this: unknown,
    ...args: unknown[]
  ): unknown {
    const optionsIndex = Array.isArray(args[0]) ? 1 : 0;
    const rawOptions = args[optionsIndex];
    if (rawOptions === null || typeof rawOptions !== "object") {
      return rawSpawn.apply(this, args);
    }
    const options = rawOptions as Record<string, unknown>;
    const onExit = options["onExit"];
    if (typeof onExit !== "function") {
      return rawSpawn.apply(this, args);
    }
    const exitCallback = onExit as (this: unknown, ...exitArgs: unknown[]) => unknown;
    let returned = false;
    let earlyExit: CapturedExit | null = null;
    const patchedArgs = [...args];
    patchedArgs[optionsIndex] = {
      ...options,
      onExit(this: unknown, ...exitArgs: unknown[]): unknown {
        if (!returned) {
          earlyExit = { receiver: this, args: exitArgs };
          return undefined;
        }
        return exitCallback.apply(this, exitArgs);
      },
    };
    const handle = rawSpawn.apply(this, patchedArgs);
    returned = true;
    if (earlyExit !== null) {
      const captured: CapturedExit = earlyExit;
      process.nextTick(() => {
        exitCallback.apply(captured.receiver, captured.args);
      });
    }
    return handle;
  };
  DEFERRED.add(deferredBunSpawn);
  return deferredBunSpawn;
}

export function installDeferredEarlySpawnExit(
  host: BunSpawnHost | undefined = (globalThis as { Bun?: BunSpawnHost }).Bun,
): boolean {
  if (!host || typeof host.spawn !== "function" || DEFERRED.has(host.spawn)) return false;
  host.spawn = deferEarlySpawnExit(host.spawn);
  return true;
}
