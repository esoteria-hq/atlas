// Tests for Desktop `code.skills` handler: discovery, category clustering, symlink-escape
// rejection, bounded reads, sibling files, and path-traversal rejection.
import { mkdirSync, mkdtempSync, realpathSync, rmSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import {
  localCodeTools,
  type CodeToolsPorts,
  type LocalCodeTools,
} from "../../src/main/code-tools";
import { DeviceRefused } from "../../src/main/device/asks";

const WINDOWS = process.platform === "win32";

function writeSkill(
  workspace: string,
  rootRel: string,
  folder: string,
  opts: {
    name?: string;
    description?: string;
    category?: string;
    body?: string;
  } = {},
): string {
  const skillDir = join(workspace, rootRel, folder);
  mkdirSync(skillDir, { recursive: true });
  const lines = [
    "---",
    `name: ${opts.name ?? folder}`,
    `description: ${opts.description ?? "Skill instructions."}`,
  ];
  if (opts.category) {
    lines.push(`category: ${opts.category}`);
  }
  lines.push("---", "", opts.body ?? "# Instructions\nFollow these steps.\n");
  writeFileSync(join(skillDir, "SKILL.md"), lines.join("\n"), "utf8");
  return skillDir;
}

describe("Desktop code.skills handler", () => {
  let sandboxRoot = "";
  let workspace = "";
  let outsideDir = "";
  const runners: LocalCodeTools[] = [];

  beforeEach(() => {
    sandboxRoot = realpathSync(mkdtempSync(join(tmpdir(), "atlas-code-skills-")));
    workspace = join(sandboxRoot, "workspace");
    outsideDir = join(sandboxRoot, "outside");
    mkdirSync(workspace, { recursive: true });
    mkdirSync(outsideDir, { recursive: true });
  });

  afterEach(() => {
    for (const runner of runners.splice(0)) {
      runner.stopAll();
    }
    rmSync(sandboxRoot, { recursive: true, force: true });
  });

  function makeRunner(): LocalCodeTools {
    const ports: CodeToolsPorts = {
      home: sandboxRoot,
      env: { PATH: process.env["PATH"] ?? "/usr/bin:/bin", HOME: sandboxRoot },
      shell: (command) => ({ program: "/bin/sh", args: ["-c", command] }),
      boxShell: (command) => ({ program: "/bin/sh", args: ["-c", command] }),
    };
    const made = localCodeTools(ports);
    runners.push(made);
    return made;
  }

  it("discovers skills across all roots, clusters categories, filters, and rejects symlink escapes", async () => {
    writeSkill(workspace, ".claude/skills", "formal-money", {
      description: "Verify ledger invariants.",
    });
    writeSkill(workspace, ".claude/skills", "formal-wake-ups", {
      description: "Verify wake-up scheduling.",
    });
    writeSkill(workspace, ".atlas/skills", "verify-desktop", {
      description: "Verify desktop flows.",
    });
    writeSkill(workspace, ".agents/skills", "poteto-mode", {
      description: "Build and prove changes.",
    });
    writeSkill(workspace, ".claude/skills", "release-cut", {
      description: "Cut a tagged release.",
      category: "release",
    });

    // Duplicate name in a lower-priority root must be deduplicated.
    writeSkill(workspace, ".agents/skills", "formal-money", {
      description: "Duplicate ignored.",
    });

    if (!WINDOWS) {
      const escapedDir = join(outsideDir, "escaped-skill");
      mkdirSync(escapedDir, { recursive: true });
      writeFileSync(
        join(escapedDir, "SKILL.md"),
        "---\nname: escaped-skill\n---\nsecret\n",
        "utf8",
      );
      symlinkSync(escapedDir, join(workspace, ".claude/skills/escaped-skill"));

      const sneakDir = join(workspace, ".claude/skills/sneaky-file");
      mkdirSync(sneakDir, { recursive: true });
      writeFileSync(join(outsideDir, "leak.md"), "---\nname: sneaky-file\n---\nleak\n", "utf8");
      symlinkSync(join(outsideDir, "leak.md"), join(sneakDir, "SKILL.md"));
    }

    const { handlers } = makeRunner();
    const listed = await handlers["code.skills"]({ workspace, action: "list" });

    expect(listed.total_skills).toBe(5);
    const categories = Object.fromEntries((listed.categories ?? []).map((cat) => [cat.name, cat]));
    expect(categories["formal"]).toEqual({
      name: "formal",
      count: 2,
      summary: "formal-money, formal-wake-ups",
    });
    expect(categories["verification"]).toEqual({
      name: "verification",
      count: 1,
      summary: "verify-desktop",
    });
    expect(categories["engineering"]).toEqual({
      name: "engineering",
      count: 1,
      summary: "poteto-mode",
    });
    expect(categories["release"]).toEqual({
      name: "release",
      count: 1,
      summary: "release-cut",
    });

    const names = (listed.skills ?? []).map((item) => item.name);
    expect(names).not.toContain("escaped-skill");
    expect(names).not.toContain("sneaky-file");

    const filtered = await handlers["code.skills"]({
      workspace,
      action: "list",
      category: "formal",
    });
    expect(filtered.total_skills).toBe(5);
    expect((filtered.skills ?? []).map((item) => item.name)).toEqual([
      "formal-money",
      "formal-wake-ups",
    ]);
  });

  it("reads SKILL.md and confined sibling files, caps at 32 KiB, and rejects traversal escapes", async () => {
    const skillDir = writeSkill(workspace, ".claude/skills", "poteto-mode", {
      description: "Build and prove changes.",
      body: "# Poteto Mode\nMain instructions.\n",
    });
    const playbooks = join(skillDir, "playbooks");
    mkdirSync(playbooks, { recursive: true });
    writeFileSync(join(playbooks, "feature.md"), "# Feature Playbook\nStep 1.\n", "utf8");
    writeFileSync(join(playbooks, "huge.md"), "A".repeat(40_000), "utf8");

    const outsideSecret = join(outsideDir, "SECRET.md");
    writeFileSync(outsideSecret, "TOP SECRET\n", "utf8");
    if (!WINDOWS) {
      symlinkSync(outsideSecret, join(skillDir, "leak.md"));
    }

    const { handlers } = makeRunner();
    const main = await handlers["code.skills"]({
      workspace,
      action: "read",
      name: "poteto-mode",
    });
    expect(main.name).toBe("poteto-mode");
    expect(main.path).toBe(".claude/skills/poteto-mode/SKILL.md");
    expect(main.content).toContain("# Poteto Mode");
    expect(main.truncated).toBe(false);
    expect(main.sibling_files).toEqual(["playbooks/feature.md", "playbooks/huge.md"]);

    const sibling = await handlers["code.skills"]({
      workspace,
      action: "read",
      name: "engineering/poteto-mode",
      file: "playbooks/feature.md",
    });
    expect(sibling.path).toBe(".claude/skills/poteto-mode/playbooks/feature.md");
    expect(sibling.content).toContain("# Feature Playbook");

    const capped = await handlers["code.skills"]({
      workspace,
      action: "read",
      name: "poteto-mode",
      file: "playbooks/huge.md",
    });
    expect(capped.truncated).toBe(true);
    expect(capped.content).toContain("[truncated at 32 KiB]");

    await expect(
      handlers["code.skills"]({
        workspace,
        action: "read",
        name: "poteto-mode",
        file: "../../../outside/SECRET.md",
      }),
    ).rejects.toMatchObject({ code: "off_limits" });

    await expect(
      handlers["code.skills"]({
        workspace,
        action: "read",
        name: "poteto-mode",
        file: outsideSecret,
      }),
    ).rejects.toBeInstanceOf(DeviceRefused);

    if (!WINDOWS) {
      await expect(
        handlers["code.skills"]({
          workspace,
          action: "read",
          name: "poteto-mode",
          file: "leak.md",
        }),
      ).rejects.toMatchObject({ code: "off_limits" });
    }

    await expect(
      handlers["code.skills"]({
        workspace,
        action: "read",
        name: "no-such-skill",
      }),
    ).rejects.toMatchObject({ code: "not_found" });
  });
});
