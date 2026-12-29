// Atlas's coding skills on this Mac, given to each coding job's coding agent inside the job's
// folder
// only, never in the user's own ~/.claude, ~/.codex or ~/.config/opencode.
import {
  cpSync,
  existsSync,
  lstatSync,
  mkdirSync,
  readdirSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { join } from "node:path";
import type { MacCodingAgent } from "../../contract/generated";
import { errorCode } from "../../shared/narrow";
import { EXCLUDES, REPOSITORY } from "./box";
import { leaveOut, NotHanded, ownFolder } from "./uploads";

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
  // Codex, Pi, and ACP harnesses read repository skills from `.agents/skills/` without touching
  // home.
  if (agent === "codex" || agent === "pi" || agent === "acp") {
    const repository = join(folder, REPOSITORY);
    const skills = ownFolder(repository, [".agents", "skills"]);
    const placed: string[] = [];
    for (const name of names) {
      const dest = join(skills, name);
      let stat: ReturnType<typeof lstatSync> | null = null;
      try {
        stat = lstatSync(dest);
      } catch (error) {
        if (errorCode(error) !== "ENOENT") {
          throw new NotHanded(`.agents/skills/${name} isn't a folder of the job's own.`);
        }
      }
      if (stat !== null) {
        if (stat.isSymbolicLink()) {
          throw new NotHanded(`.agents/skills/${name} isn't a folder of the job's own.`);
        }
        continue;
      }
      placed.push(name);
    }
    for (const name of placed) cpSync(join(from, name), join(skills, name), { recursive: true });
    leaveOut(
      join(folder, EXCLUDES),
      placed.map((name) => `/.agents/skills/${name}/`),
    );
  }
  return plugin;
}
