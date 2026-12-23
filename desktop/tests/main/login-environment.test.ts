// A program the app starts finds what the user installed, beyond launchd's short PATH.
import { mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, describe, expect, it, onTestFinished, vi } from "vitest";
import { loginEnvironment, withFullPath } from "../../src/main/login-environment";
import { sigkill } from "../../src/main/mac-commands/family";
import { boxShellOf, shellOf } from "../../src/main/mac-commands/shell";
import { leavesAProgram, missTheGroupOnce, stillRunning } from "./processes";

describe("the computer's own shell", () => {
  it("is zsh as a login shell on a Mac, PowerShell on Windows", () => {
    expect(shellOf("darwin", { SHELL: "/bin/bash" })("ls")).toEqual({
      program: "/bin/zsh",
      args: ["-l", "-c", "ls"],
    });
    expect(shellOf("win32", {})("ls").program).toBe("powershell.exe");
  });

  it("is the user's own login shell on Linux, where zsh is often missing, else bash", () => {
    expect(shellOf("linux", { SHELL: "/usr/bin/fish" })("ls")).toEqual({
      program: "/usr/bin/fish",
      args: ["-l", "-c", "ls"],
    });
    for (const env of [{}, { SHELL: "" }, { SHELL: "fish" }])
      expect(shellOf("linux", env)("ls")).toEqual({
        program: "/bin/bash",
        args: ["-l", "-c", "ls"],
      });
  });
});

describe("the shell inside a coding job's box", () => {
  it("reads no startup file: zsh on a Mac, bash on Linux, where zsh is often missing", () => {
    expect(boxShellOf("darwin")("ls")).toEqual({ program: "/bin/zsh", args: ["-f", "-c", "ls"] });
    expect(boxShellOf("linux")("ls")).toEqual({
      program: "/bin/bash",
      args: ["--noprofile", "--norc", "-c", "ls"],
    });
  });
});

describe("the user's environment for a program the app starts", () => {
  afterEach(() => vi.restoreAllMocks());

  it("puts where Claude Code, Codex and Homebrew install after launchd's short PATH", () => {
    const env = withFullPath(
      { PATH: "/usr/bin:/bin:/usr/sbin:/sbin", HOME: "/Users/ada" },
      "/Users/ada",
    );

    expect(env["PATH"]?.split(":")).toEqual([
      "/usr/bin",
      "/bin",
      "/usr/sbin",
      "/sbin",
      "/Users/ada/.local/bin",
      "/opt/homebrew/bin",
      "/usr/local/bin",
    ]);
    expect(env["HOME"]).toBe("/Users/ada");
  });

  it("keeps the user's own order, and gives a PATH where there was none", () => {
    expect(withFullPath({ PATH: "/opt/homebrew/bin:/Users/ada/bin" }, "/Users/ada")["PATH"]).toBe(
      "/opt/homebrew/bin:/Users/ada/bin:/Users/ada/.local/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
    );
    expect(withFullPath({}, "/h")["PATH"]).toBe(
      "/h/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
    );
  });

  // A login shell is read on a Mac or Linux alone: a Windows app has the user's whole environment.
  it.skipIf(process.platform === "win32")(
    "reads the login shell's environment past what its startup files print",
    async () => {
      const shell = (command: string) => ({
        program: "/bin/sh",
        args: ["-c", `echo 'welcome to my shell'; export ATLAS_TEST_LOGIN=from-login; ${command}`],
      });

      const env = await loginEnvironment(shell, { PATH: "/usr/bin:/bin" }, "/");

      expect(env["ATLAS_TEST_LOGIN"]).toBe("from-login");
    },
  );

  it.skipIf(process.platform === "win32")(
    "ends every program of a login shell that takes too long, one its first signal missed too",
    async () => {
      const fallback = { PATH: "/usr/bin:/bin" };
      const file = join(mkdtempSync(join(tmpdir(), "atlas-login-")), "pid");
      const shell = () => ({ program: "/bin/sh", args: ["-c", leavesAProgram(file)] });

      const asked = loginEnvironment(shell, fallback, "/", 2_000);
      const left = await vi.waitFor(() => Number(readFileSync(file, "utf8")), { timeout: 2_000 });
      onTestFinished(() => sigkill(left));
      missTheGroupOnce();

      expect(await asked).toBe(fallback);
      expect(await stillRunning(left)).toBe(false);
    },
  );

  it("falls back to the app's own environment when the shell can't say", async () => {
    const fallback = { PATH: "/usr/bin:/bin", ONLY: "app" };
    const shell = () => ({ program: "/nonexistent/shell", args: [] });

    expect(await loginEnvironment(shell, fallback, "/")).toBe(fallback);
  });
});
