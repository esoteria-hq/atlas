// Updating the user's own Claude Code or Codex CLI through main/self-hosting/plan-programs.ts.
import { chmodSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { planPrograms, planUpdateCommand } from "../../src/main/self-hosting/plan-programs";

const WINDOWS = process.platform === "win32";

describe("planUpdateCommand and planPrograms.update", () => {
  it("picks the update command matching how Codex or Claude Code was installed", () => {
    expect(
      planUpdateCommand(
        "chatgpt",
        "/opt/homebrew/lib/node_modules/@openai/codex/bin/codex",
        "darwin",
      ),
    ).toEqual({ command: "npm", args: ["install", "-g", "@openai/codex@latest"] });
    expect(
      planUpdateCommand("chatgpt", "/opt/homebrew/Cellar/codex/0.174.0/bin/codex", "darwin"),
    ).toEqual({ command: "brew", args: ["upgrade", "codex"] });
    expect(
      planUpdateCommand(
        "chatgpt",
        "/Users/dana/.codex/packages/standalone/current/bin/codex",
        "darwin",
      ).command,
    ).toBe("sh");
    expect(
      planUpdateCommand("claude", "/Users/dana/.local/share/claude/versions/2.1.332", "darwin"),
    ).toEqual({
      command: "/Users/dana/.local/share/claude/versions/2.1.332",
      args: ["update"],
    });
    expect(
      planUpdateCommand(
        "claude",
        "/usr/local/lib/node_modules/@anthropic-ai/claude-code/cli.js",
        "linux",
      ),
    ).toEqual({ command: "npm", args: ["install", "-g", "@anthropic-ai/claude-code@latest"] });
  });

  it("runs the detected update command and reports done or failed", async () => {
    const dir = mkdtempSync(join(tmpdir(), "atlas-plan-update-"));
    try {
      const bin = join(dir, ".local", "bin");
      mkdirSync(bin, { recursive: true });
      const claude = join(bin, WINDOWS ? "claude.exe" : "claude");
      writeFileSync(claude, "#!/bin/sh\nexit 0\n");
      chmodSync(claude, 0o755);

      const ran: { command: string; args: readonly string[] }[] = [];
      let exitCode = 0;
      const plans = planPrograms({
        home: dir,
        atlasHome: join(dir, ".atlas"),
        root: join(dir, "root"),
        environment: async () => ({ PATH: bin }),
        install: async () => {},
        runUpdate: async (command, args) => {
          ran.push({ command, args });
          return exitCode;
        },
        open: async () => {},
        log: () => {},
      });

      expect(await plans.update("claude")).toBe("done");
      expect(ran).toHaveLength(1);
      expect(ran[0]?.args).toEqual(["update"]);

      exitCode = 1;
      expect(await plans.update("claude")).toBe("failed");
      expect(await plans.update("chatgpt")).toBe("failed");
    } finally {
      rmSync(dir, { recursive: true, force: true });
    }
  });
});
