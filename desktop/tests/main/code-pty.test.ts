// Real-PTY unit and integration tests for Atlas Code's main-process PTY manager.
import { mkdtempSync, realpathSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import { CodePtyManager } from "../../src/main/code-pty/manager";
import type { CodePtyDataEvent, CodePtyExitEvent } from "../../src/preload/edges/code-pty";

const tempDirs: string[] = [];
const managers: CodePtyManager[] = [];

function makeTempDir(): string {
  const dir = mkdtempSync(join(tmpdir(), "atlas-code-pty-test-"));
  tempDirs.push(dir);
  return realpathSync(dir);
}

function createManager(overrides: Partial<ConstructorParameters<typeof CodePtyManager>[0]> = {}): {
  manager: CodePtyManager;
  dataEvents: { ownerId: number; event: CodePtyDataEvent }[];
  exitEvents: { ownerId: number; event: CodePtyExitEvent }[];
  outputOf: (ptyId: string) => string;
  waitForOutput: (ptyId: string, match: string | RegExp, timeoutMs?: number) => Promise<string>;
  waitForExit: (ptyId: string, timeoutMs?: number) => Promise<CodePtyExitEvent>;
} {
  const dataEvents: { ownerId: number; event: CodePtyDataEvent }[] = [];
  const exitEvents: { ownerId: number; event: CodePtyExitEvent }[] = [];
  const outputWaiters = new Set<() => void>();
  const exitWaiters = new Set<() => void>();

  const manager = new CodePtyManager({
    shell: "/bin/sh",
    onData: (ownerId, event) => {
      dataEvents.push({ ownerId, event });
      for (const wake of outputWaiters) wake();
    },
    onExit: (ownerId, event) => {
      exitEvents.push({ ownerId, event });
      for (const wake of exitWaiters) wake();
    },
    ...overrides,
  });
  managers.push(manager);

  const outputOf = (ptyId: string) =>
    dataEvents
      .filter((entry) => entry.event.ptyId === ptyId)
      .map((entry) => entry.event.data)
      .join("");

  const waitForOutput = (ptyId: string, match: string | RegExp, timeoutMs = 5_000) =>
    new Promise<string>((resolve, reject) => {
      const check = () => {
        const text = outputOf(ptyId);
        const ok = typeof match === "string" ? text.includes(match) : match.test(text);
        if (!ok) return;
        clearTimeout(timer);
        outputWaiters.delete(check);
        resolve(text);
      };
      const timer = setTimeout(() => {
        outputWaiters.delete(check);
        reject(new Error(`Timed out waiting for ${String(match)}; got:\n${outputOf(ptyId)}`));
      }, timeoutMs);
      outputWaiters.add(check);
      check();
    });

  const waitForExit = (ptyId: string, timeoutMs = 5_000) =>
    new Promise<CodePtyExitEvent>((resolve, reject) => {
      const check = () => {
        const found = exitEvents.find((entry) => entry.event.ptyId === ptyId);
        if (!found) return;
        clearTimeout(timer);
        exitWaiters.delete(check);
        resolve(found.event);
      };
      const timer = setTimeout(() => {
        exitWaiters.delete(check);
        reject(new Error(`Timed out waiting for PTY ${ptyId} exit`));
      }, timeoutMs);
      exitWaiters.add(check);
      check();
    });

  return { manager, dataEvents, exitEvents, outputOf, waitForOutput, waitForExit };
}

afterEach(() => {
  while (managers.length > 0) {
    managers.pop()?.killAllNow();
  }
  while (tempDirs.length > 0) {
    const dir = tempDirs.pop();
    if (dir) rmSync(dir, { recursive: true, force: true });
  }
});

const itPosix = process.platform === "win32" ? it.skip : it;

describe("CodePtyManager", () => {
  itPosix(
    "spawns a real TTY in cwd with xterm-256color, streams output, resizes, handles Ctrl-C, and reports exit code",
    async () => {
      const cwd = makeTempDir();
      const { manager, waitForOutput, waitForExit } = createManager();

      const created = await manager.create(1, { cwd, cols: 90, rows: 28 });
      expect(created.ok).toBe(true);
      if (!created.ok) return;
      expect(created.cwd).toBe(cwd);
      expect(created.pid).toBeGreaterThan(0);

      manager.write(
        1,
        created.ptyId,
        'printf "TTY:%s TERM:%s PWD:%s\\n" "$([ -t 0 ] && echo yes || echo no)" "$TERM" "$(pwd)"\n',
      );
      const info = await waitForOutput(created.ptyId, `PWD:${cwd}`);
      expect(info).toContain("TTY:yes");
      expect(info).toContain("TERM:xterm-256color");

      manager.resize(1, created.ptyId, 117, 39);
      manager.write(1, created.ptyId, 'sleep 0.05; printf "SIZE:%s\\n" "$(stty size)"\n');
      await waitForOutput(created.ptyId, "SIZE:39 117");

      manager.write(
        1,
        created.ptyId,
        'printf "SLEEP_%s\\n" "READY" && sleep 30 && printf "SHOULD_%s_FINISH\\n" "NOT"\n',
      );
      await waitForOutput(created.ptyId, "SLEEP_READY");
      await new Promise((resolve) => setTimeout(resolve, 50));
      manager.write(1, created.ptyId, "\x03");
      manager.write(1, created.ptyId, 'printf "AFTER_%s\\n" "CTRL_C"\n');
      const afterInterrupt = await waitForOutput(created.ptyId, "AFTER_CTRL_C");
      expect(afterInterrupt).toContain("^C");
      expect(afterInterrupt).not.toContain("SHOULD_NOT_FINISH");

      manager.write(1, created.ptyId, "exit 7\n");
      const exit = await waitForExit(created.ptyId);
      expect(exit.exitCode).toBe(7);
      expect(manager.activeCount()).toBe(0);
    },
  );

  itPosix("isolates sessions by ownerId and cleans up on kill and killOwner", async () => {
    const cwd = makeTempDir();
    const { manager, waitForOutput, waitForExit } = createManager();

    const created = await manager.create(10, { cwd, cols: 80, rows: 24 });
    expect(created.ok).toBe(true);
    if (!created.ok) return;

    manager.write(99, created.ptyId, 'printf "IN%s\\n" "TRUDER"\n');
    await manager.kill(99, created.ptyId);
    expect(manager.activeCount()).toBe(1);

    manager.write(10, created.ptyId, 'printf "OWNER_%s\\n" "OK"\n');
    const out = await waitForOutput(created.ptyId, "OWNER_OK");
    expect(out).not.toContain("INTRUDER");

    await manager.killOwner(10);
    await waitForExit(created.ptyId);
    expect(manager.activeCount()).toBe(0);
  });

  itPosix("enforces maxSessions and falls back to home when cwd is empty", async () => {
    const home = makeTempDir();
    const { manager, waitForOutput } = createManager({ home, maxSessions: 1 });

    const first = await manager.create(1, { cwd: "", cols: 80, rows: 24 });
    expect(first.ok).toBe(true);
    if (!first.ok) return;
    expect(first.cwd).toBe(home);

    manager.write(1, first.ptyId, 'printf "HOME_PWD:%s\\n" "$(pwd)"\n');
    await waitForOutput(first.ptyId, `HOME_PWD:${home}`);

    const second = await manager.create(1, { cwd: home, cols: 80, rows: 24 });
    expect(second.ok).toBe(false);
  });

  it("rejects invalid cwd paths and unsupported platforms cleanly", async () => {
    const cwd = makeTempDir();
    const filePath = join(cwd, "plain.txt");
    writeFileSync(filePath, "hello", "utf8");

    const { manager } = createManager();
    const missing = await manager.create(1, { cwd: join(cwd, "missing-dir"), cols: 80, rows: 24 });
    expect(missing.ok).toBe(false);

    const notDir = await manager.create(1, { cwd: filePath, cols: 80, rows: 24 });
    expect(notDir.ok).toBe(false);

    const nulPath = await manager.create(1, { cwd: `${cwd}\0bad`, cols: 80, rows: 24 });
    expect(nulPath.ok).toBe(false);

    const { manager: winManager } = createManager({ platform: "win32" });
    const winRes = await winManager.create(1, { cwd, cols: 80, rows: 24 });
    expect(winRes.ok).toBe(false);
  });
});
