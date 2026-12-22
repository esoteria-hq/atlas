// Background prewarming of upcoming engine updates (`installer.prewarm` and `stopPrewarm`).
import { writeFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { stopWhatIsLeft } from "../../src/main/mac-commands/family";
import type { SetUp } from "../../src/shared/self-hosting";
import {
  createInstallerHarness,
  environment,
  isAlive,
  ON_A_PC,
  PREWARM_FLAGS,
  REF,
  waitForPid,
} from "./self-hosting-installer-harness";

const { installer, tempFolder, standIn, missingAProgram, cleanup } = createInstallerHarness();
afterEach(cleanup);

describe("prewarming an upcoming engine update in the background", () => {
  const COMMIT_A = "0123456789abcdef0123456789abcdef01234567";
  const COMMIT_B = "fedcba9876543210fedcba9876543210fedcba98";

  function trapTermScript(trapExpr: string) {
    const folder = tempFolder("atlas-prewarm-trap-");
    const pidFile = join(folder, "installer.pid");
    const script = join(folder, "install.sh");
    writeFileSync(
      script,
      [
        `trap '${trapExpr}' TERM`,
        `printf '%s\\n' "$$" > '${pidFile}'`,
        "while true; do sleep 0.05; done",
      ].join("\n"),
    );
    return { folder, pidFile, script };
  }

  it("runs --prewarm --machine --ref <commit> without setting busy or emitting SetUp changes", async () => {
    const fake = standIn({ lines: ["step\tcode\tFetching", "done\tprewarm"], code: 0, hold: 0.2 });
    const seen: SetUp[] = [];
    const setUp = installer({ script: () => fake.script, environment, log: () => undefined });
    setUp.onChange((state) => seen.push(state));

    const running = setUp.prewarm(COMMIT_A);
    expect(setUp.busy()).toBe(false);
    expect(setUp.state()).toEqual({ phase: "idle" });
    await waitForPid(fake.pidFile);
    expect(setUp.busy()).toBe(false);
    await running;

    expect(setUp.busy()).toBe(false);
    expect(setUp.state()).toEqual({ phase: "idle" });
    expect(seen).toEqual([]);
    expect(fake.said()[0]).toBe(`${PREWARM_FLAGS} ${REF} ${COMMIT_A}`);
  });

  it("ignores invalid commit SHAs without running the installer", async () => {
    const script = vi.fn(() => {
      throw new Error("should not be called");
    });
    const setUp = installer({ script, environment, log: () => undefined });

    await setUp.prewarm("");
    await setUp.prewarm("main");
    await setUp.prewarm("0123456789ABCDEF0123456789ABCDEF01234567");
    await setUp.prewarm("0123456789abcdef");

    expect(script).not.toHaveBeenCalled();
  });

  it("deduplicates while prewarming and after a commit has succeeded", async () => {
    const fake = standIn({ lines: [], code: 0, hold: 0.2 });
    let scriptCalls = 0;
    const setUp = installer({
      script: () => {
        scriptCalls += 1;
        return fake.script;
      },
      environment,
      log: () => undefined,
    });

    const first = setUp.prewarm(COMMIT_A);
    const second = setUp.prewarm(COMMIT_A);
    expect(second).toBe(first);
    await first;
    await setUp.prewarm(COMMIT_A);

    expect(scriptCalls).toBe(1);
  });

  it("aborts an older commit's prewarm before starting a newer commit", async () => {
    const firstFake = standIn({ lines: [], code: 0, hold: 30 });
    const secondFake = standIn({ lines: [], code: 0 });
    let current = firstFake.script;
    const setUp = installer({ script: () => current, environment, log: () => undefined });

    const first = setUp.prewarm(COMMIT_A);
    const firstPid = await waitForPid(firstFake.pidFile);
    expect(isAlive(firstPid)).toBe(true);

    current = secondFake.script;
    await setUp.prewarm(COMMIT_B);
    await first;

    expect(isAlive(firstPid)).toBe(false);
    expect(secondFake.said()[0]).toBe(`${PREWARM_FLAGS} ${REF} ${COMMIT_B}`);
  });

  it("is a no-op while a foreground run is active", async () => {
    const fgFake = standIn({ lines: [], code: 0, hold: 0.3 });
    let scriptCalls = 0;
    const setUp = installer({
      script: () => {
        scriptCalls += 1;
        return fgFake.script;
      },
      environment,
      log: () => undefined,
    });

    const fg = setUp.run();
    await setUp.prewarm(COMMIT_A);
    await fg;

    expect(scriptCalls).toBe(1);
  });

  it("is preempted cleanly by a foreground run before the foreground installer starts", async () => {
    const prewarmFake = standIn({ lines: [], code: 0, hold: 30 });
    const fgFake = standIn({ lines: ["done\thttp://127.0.0.1:8700"], code: 0 });
    let current = prewarmFake.script;
    const order: string[] = [];
    const setUp = installer({
      script: () => current,
      environment: async () => {
        if (current === fgFake.script) order.push("fg-env");
        return environment();
      },
      log: () => undefined,
    });

    const prewarmed = setUp.prewarm(COMMIT_A).then(() => {
      order.push("prewarm-exited");
    });
    const prewarmPid = await waitForPid(prewarmFake.pidFile);
    expect(isAlive(prewarmPid)).toBe(true);

    current = fgFake.script;
    const ended = await setUp.run({ update: true });
    await prewarmed;

    expect(ended).toEqual({ phase: "done" });
    expect(isAlive(prewarmPid)).toBe(false);
    expect(order.indexOf("prewarm-exited")).toBeLessThan(order.indexOf("fg-env"));
  });

  it("stopPrewarm and stopAll stop an active prewarm without changing SetUp state", async () => {
    const fakeA = standIn({ lines: [], code: 0, hold: 30 });
    const fakeB = standIn({ lines: [], code: 0, hold: 30 });
    let current = fakeA.script;
    const seen: SetUp[] = [];
    const setUp = installer({ script: () => current, environment, log: () => undefined });
    setUp.onChange((state) => seen.push(state));

    const runA = setUp.prewarm(COMMIT_A);
    const pidA = await waitForPid(fakeA.pidFile);
    setUp.stopPrewarm();
    await runA;
    expect(isAlive(pidA)).toBe(false);

    current = fakeB.script;
    const runB = setUp.prewarm(COMMIT_B);
    const pidB = await waitForPid(fakeB.pidFile);
    setUp.stopAll();
    await runB;
    expect(isAlive(pidB)).toBe(false);

    expect(setUp.state()).toEqual({ phase: "idle" });
    expect(setUp.busy()).toBe(false);
    expect(seen).toEqual([]);
  });

  it("logs a failing prewarm silently without changing SetUp state or blocking future retries", async () => {
    const failing = standIn({ lines: ["failed\t6\tcouldn't fetch"], code: 6 });
    const succeeding = standIn({ lines: [], code: 0 });
    let current = failing.script;
    const logged: string[] = [];
    const seen: SetUp[] = [];
    const setUp = installer({
      script: () => current,
      environment,
      log: (line) => logged.push(line),
    });
    setUp.onChange((state) => seen.push(state));

    await setUp.prewarm(COMMIT_A);
    expect(setUp.state()).toEqual({ phase: "idle" });
    expect(setUp.busy()).toBe(false);
    expect(seen).toEqual([]);
    expect(logged.join("\n")).toContain("exited 6");

    current = succeeding.script;
    await setUp.prewarm(COMMIT_A);
    expect(succeeding.said()[0]).toBe(`${PREWARM_FLAGS} ${REF} ${COMMIT_A}`);
  });

  it.skipIf(ON_A_PC)(
    "escalates to SIGKILL when a prewarm child ignores SIGTERM so run() never hangs",
    async () => {
      const stubborn = trapTermScript("");
      const fgFake = standIn({ lines: ["done\thttp://127.0.0.1:8700"], code: 0 });
      let current = stubborn.script;
      const setUp = installer({
        script: () => current,
        environment,
        log: () => undefined,
        prewarmKillAfterMs: 120,
      });

      const prewarmed = setUp.prewarm(COMMIT_A);
      const pid = await waitForPid(stubborn.pidFile);
      expect(isAlive(pid)).toBe(true);

      current = fgFake.script;
      const started = Date.now();
      const ended = await setUp.run({ update: true });
      await prewarmed;

      expect(ended).toEqual({ phase: "done" });
      expect(isAlive(pid)).toBe(false);
      expect(Date.now() - started).toBeLessThan(3_000);
    },
  );

  it.skipIf(ON_A_PC)(
    "ends a program the first signal missed, so a foreground run never waits on it",
    async () => {
      const { script, pidFile } = missingAProgram();
      const fgFake = standIn({ lines: ["done\thttp://127.0.0.1:8700"], code: 0 });
      let current = script;
      const setUp = installer({ script: () => current, environment, log: () => undefined });

      const prewarmed = setUp.prewarm(COMMIT_A);
      const missed = await waitForPid(pidFile);

      current = fgFake.script;
      expect(await setUp.run({ update: true })).toEqual({ phase: "done" });
      await prewarmed;

      await vi.waitFor(() => expect(isAlive(missed)).toBe(false), { timeout: 3_000 });
    },
  );

  it.skipIf(ON_A_PC)(
    "keeps prewarmChild tracked after stopPrewarm so stopAll still kills a stubborn child",
    async () => {
      const stubborn = trapTermScript("");
      const setUp = installer({
        script: () => stubborn.script,
        environment,
        log: () => undefined,
        prewarmKillAfterMs: 120,
      });

      const prewarmed = setUp.prewarm(COMMIT_A);
      const pid = await waitForPid(stubborn.pidFile);
      setUp.stopPrewarm();
      setUp.stopAll();
      await prewarmed;

      expect(isAlive(pid)).toBe(false);
    },
  );

  it.skipIf(ON_A_PC)(
    "never caches a commit when a stopped prewarm exits 0 on SIGTERM or is killed by a signal",
    async () => {
      const trappedZero = trapTermScript("exit 0");
      const killed = standIn({ lines: [], code: 0, hold: 30 });
      const succeeding = standIn({ lines: [], code: 0 });
      let current = trappedZero.script;
      const logged: string[] = [];
      const setUp = installer({
        script: () => current,
        environment,
        log: (line) => logged.push(line),
      });

      const stoppedRun = setUp.prewarm(COMMIT_A);
      await waitForPid(trappedZero.pidFile);
      setUp.stopPrewarm();
      await stoppedRun;

      current = killed.script;
      const killedRun = setUp.prewarm(COMMIT_A);
      const killedPid = await waitForPid(killed.pidFile);
      process.kill(-killedPid, "SIGKILL");
      stopWhatIsLeft(killedPid);
      await killedRun;
      expect(logged.join("\n")).toContain("exited SIGKILL");

      current = succeeding.script;
      await setUp.prewarm(COMMIT_A);
      expect(succeeding.said()[0]).toBe(`${PREWARM_FLAGS} ${REF} ${COMMIT_A}`);
    },
  );
});
