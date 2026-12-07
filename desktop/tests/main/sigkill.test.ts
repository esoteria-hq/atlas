// Killing a process Atlas started: one already gone is nothing to do, any other refusal is logged.
import { spawn } from "node:child_process";
import { once } from "node:events";
import { afterEach, expect, it, vi } from "vitest";
import { sigkill } from "../../src/main/mac-commands/family";

afterEach(() => vi.restoreAllMocks());

it("says nothing of a process already gone", async () => {
  const child = spawn("true");
  await once(child, "exit");
  const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);

  const pid = child.pid;
  if (pid === undefined) throw new Error("the child never started, so it has no pid to kill");
  sigkill(pid);

  expect(warn).not.toHaveBeenCalled();
});

it("logs a kill the system refused for another reason, and goes on", () => {
  vi.spyOn(process, "kill").mockImplementation(() => {
    throw Object.assign(new Error("kill EPERM"), { code: "EPERM" });
  });
  const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);

  sigkill(-4321);

  expect(warn).toHaveBeenCalledWith(expect.stringMatching(/-4321.*EPERM/));
});
