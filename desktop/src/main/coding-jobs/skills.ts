// Atlas's coding agent's coding skills on this Mac: the skills of cloud_computer/coding_agent/skills/,
// carried in the app's resources (`coding-skills`, scripts/package-desktop.mjs), given to each coding
// job's coding agent inside the job's folder only, never in the user's own ~/.claude, ~/.codex or
// ~/.config/opencode, as the cloud computer gives them (cloud_computer/cloud_computer/opencode.py,
// claude_code.py, codex.py): Atlas's coding agent through its configuration's skills path, the
// user's Claude Code as a plugin for the turn (`--plugin-dir`), and the user's Codex as skills of
// the job's repository (`.agents/skills/`, which its git leaves out), since Codex's own skills
// folder is in its home, beside the user's sign-in and settings.
import { cpSync, existsSync, mkdirSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import type { MacCodingAgent } from "../../contract/generated";
import { EXCLUDES, REPOSITORY } from "./box";
import { leaveOut, ownFolder } from "./uploads";

/** The job's folder the skills are put in, as a Claude Code plugin. */
const PLUGIN = "coding-skills";

/** Where the app carries the skills: its resources once packaged, the repository's folder in
 * development. */
export function codingSkillsFolder(place: {
  packaged: boolean;
  resources: string;
  app: string;
}): string {
  return place.packaged
    ? join(place.resources, PLUGIN)
    : join(place.app, "..", "cloud_computer", "coding_agent", "skills");
}

/** Gives the job's coding agent the skills in `from` (a folder each, holding its SKILL.md) before
 * a turn: put afresh in the job's `coding-skills/skills/`, a plugin of its own, and for Codex also
 * into its repository's `.agents/skills/` beside the repository's own, never over one. The plugin's
 * folder; null when the app carries none. */
export function giveSkills(
  from: string | undefined,
  folder: string,
  agent: MacCodingAgent,
): string | null {
  const names =
    from && existsSync(from)
      ? readdirSync(from).filter((name) => existsSync(join(from, name, "SKILL.md")))
      : [];
  if (!from || names.length === 0) return null;
  const plugin = join(folder, PLUGIN);
  rmSync(plugin, { recursive: true, force: true });
  for (const name of names)
    cpSync(join(from, name), join(plugin, "skills", name), { recursive: true });
  mkdirSync(join(plugin, ".claude-plugin"));
  writeFileSync(
    join(plugin, ".claude-plugin", "plugin.json"),
    JSON.stringify({
      name: "atlas",
      description: "Atlas's coding skills for this coding job.",
    }),
  );
  if (agent === "codex") {
    const repository = join(folder, REPOSITORY);
    const skills = ownFolder(repository, [".agents", "skills"]);
    const placed = names.filter((name) => !existsSync(join(skills, name)));
    for (const name of placed) cpSync(join(from, name), join(skills, name), { recursive: true });
    leaveOut(
      join(folder, EXCLUDES),
      placed.map((name) => `/.agents/skills/${name}/`),
    );
  }
  return plugin;
}
