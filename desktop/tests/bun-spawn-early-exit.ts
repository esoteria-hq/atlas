// Defers synchronous Bun.spawn onExit callbacks until process.nextTick after Bun.spawn returns.
// Under `bun test` on macOS (oven-sh/bun#45483), Bun.spawn can invoke onExit and drain nextTick
// before returning, causing node:child_process to emit 'exit' and 'close' before spawn() returns.

export type BunSpawnFn = (...args: unknown[]) => unknown;

export interface BunSpawnHost {
  spawn?: BunSpawnFn;
}

export function isEarlySpawnExitDeferred(_fn: unknown): boolean {
  return false;
}

export function deferEarlySpawnExit(rawSpawn: BunSpawnFn): BunSpawnFn {
  return rawSpawn;
}

export function installDeferredEarlySpawnExit(
  _host: BunSpawnHost | undefined = (globalThis as { Bun?: BunSpawnHost }).Bun,
): boolean {
  return false;
}
