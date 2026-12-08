// Red-first test for P1.2: planPrograms.signIn("claude", "atlas") clears plans/claude.sign-out-due
// when sign-in finishes so model_key.programs does not stay deadlocked on atlas_folder_gone.
import { chmodSync, existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import { planPrograms } from "../../src/main/self-hosting/plan-programs";

const temps: string[] = [];
const makeTemp = () => {
  const dir = mkdtempSync(join(tmpdir(), "atlas-plan-sign-out-due-"));
  temps.push(dir);
  return dir;
};

afterEach(() => {
  for (const dir of temps.splice(0)) rmSync(dir, { recursive: true, force: true });
});

describe("P1.2: planPrograms.signIn clears claude.sign-out-due on successful atlas-folder sign-in", () => {
  it.skipIf(process.platform === "win32")(
    "removes plans/claude.sign-out-due when claude auth login exits 0",
    async () => {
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

      const outcome = await programs.signIn("claude", "atlas");
      expect(outcome).toBe("done");
      expect(existsSync(marker)).toBe(false);
    },
  );
});
