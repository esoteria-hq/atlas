// Atlas's coding skills on this computer: discovered from bundled skills plus the user's personal
// skill folders (`~/.atlas/skills` and `~/.agents/skills`), packaged into the job's plugin folder
// and projected into the repository's `.agents/skills/` (never overwriting repo-local skills) with
// exclusions written to the job's `EXCLUDES` file so `git status` stays clean.
import {
  copyFileSync,
  existsSync,
  lstatSync,
  mkdirSync,
  readdirSync,
  realpathSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { join } from "node:path";
import type { MacCodingAgent } from "../../contract/generated";
import { EXCLUDES, REPOSITORY } from "./box";
import { leaveOut, ownFolder } from "./uploads";

const PLUGIN = "coding-skills";
const SKILL_NAME = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/;
const MAX_SKILLS = 64;
const MAX_FILES_PER_SKILL = 100;
const MAX_BYTES_PER_SKILL = 2 * 1024 * 1024;
const MAX_DEPTH = 6;

interface GiveSkillsOptions {
  /** User home folder to scan for personal `~/.atlas/skills` and `~/.agents/skills`. */
  home?: string | undefined;
  /** Target repository folder for `.agents/skills/` projection (defaults to `<folder>/repo`). */
  repository?: string | undefined;
}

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

/** Discovers valid, non-symlink-escaping skill directories across bundled and personal folders.
 * Personal skills (`~/.atlas/skills`, then `~/.agents/skills`) override bundled skills of the same
 * name, while repo-local `.agents/skills/` always wins during projection. */
function discoverSkills(bundled: string | undefined, home?: string): Map<string, string> {
  const roots = [
    ...(home ? [join(home, ".atlas", "skills"), join(home, ".agents", "skills")] : []),
    ...(bundled ? [bundled] : []),
  ];
  const found = new Map<string, string>();
  for (const root of roots) {
    if (found.size >= MAX_SKILLS) break;
    const realRoot = safeRealDir(root);
    if (!realRoot) continue;
    let names: string[];
    try {
      names = readdirSync(realRoot).sort();
    } catch {
      continue;
    }
    for (const name of names) {
      if (found.size >= MAX_SKILLS) break;
      if (found.has(name) || !SKILL_NAME.test(name)) continue;
      const entry = join(realRoot, name);
      const realEntry = safeRealDirWithin(entry, realRoot);
      if (!realEntry) continue;
      const skillFile = join(realEntry, "SKILL.md");
      if (!isSafeRegularFileWithin(skillFile, realEntry)) continue;
      found.set(name, realEntry);
    }
  }
  return found;
}

/** Gives the job's coding agent discovered skills (bundled + user personal) before a turn: put
 * afresh in the job's `coding-skills/skills/` plugin, and projected into the repository's
 * `.agents/skills/` beside any repo-local skills (never overwriting them) with projected paths
 * listed in `EXCLUDES`. Returns the plugin's folder, or null when no skills were discovered. */
export function giveSkills(
  from: string | undefined,
  folder: string,
  _agent: MacCodingAgent,
  options?: GiveSkillsOptions,
): string | null {
  const discovered = discoverSkills(from, options?.home);
  if (discovered.size === 0) return null;
  const plugin = join(folder, PLUGIN);
  rmSync(plugin, { recursive: true, force: true });
  for (const [name, source] of discovered) {
    copySkillSafely(source, join(plugin, "skills", name), source);
  }
  mkdirSync(join(plugin, ".claude-plugin"), { recursive: true });
  writeFileSync(
    join(plugin, ".claude-plugin", "plugin.json"),
    JSON.stringify({
      name: "atlas",
      description: "Atlas's coding skills for this coding job.",
    }),
  );
  const repository = options?.repository ?? join(folder, REPOSITORY);
  if (existsSync(repository)) {
    const skillsDir = ownFolder(repository, [".agents", "skills"]);
    const placed: string[] = [];
    for (const [name, source] of discovered) {
      if (existsSync(join(skillsDir, name))) continue;
      copySkillSafely(source, join(skillsDir, name), source);
      placed.push(name);
    }
    if (placed.length > 0) {
      leaveOut(
        join(folder, EXCLUDES),
        placed.map((name) => `/.agents/skills/${name}/`),
      );
    }
  }
  return plugin;
}

function isWithin(root: string, target: string): boolean {
  return target === root || target.startsWith(`${root}/`);
}

function safeRealDir(path: string): string | null {
  try {
    const real = realpathSync(path);
    return lstatSync(real).isDirectory() ? real : null;
  } catch {
    return null;
  }
}

function safeRealDirWithin(path: string, root: string): string | null {
  try {
    const stat = lstatSync(path);
    if (stat.isSymbolicLink()) return null;
    if (!stat.isDirectory()) return null;
    const real = realpathSync(path);
    return isWithin(root, real) ? real : null;
  } catch {
    return null;
  }
}

function isSafeRegularFileWithin(path: string, root: string): boolean {
  try {
    const stat = lstatSync(path);
    if (stat.isSymbolicLink() || !stat.isFile()) return false;
    const real = realpathSync(path);
    return isWithin(root, real);
  } catch {
    return false;
  }
}

function copySkillSafely(
  src: string,
  dst: string,
  skillRoot: string,
  budget = { files: 0, bytes: 0 },
  depth = 0,
): void {
  if (depth > MAX_DEPTH) return;
  mkdirSync(dst, { recursive: true, mode: 0o700 });
  let entries: string[];
  try {
    entries = readdirSync(src);
  } catch {
    return;
  }
  for (const name of entries) {
    if (budget.files >= MAX_FILES_PER_SKILL || budget.bytes >= MAX_BYTES_PER_SKILL) break;
    const from = join(src, name);
    let stat;
    try {
      stat = lstatSync(from);
    } catch {
      continue;
    }
    if (stat.isSymbolicLink()) continue;
    let real: string;
    try {
      real = realpathSync(from);
    } catch {
      continue;
    }
    if (!isWithin(skillRoot, real)) continue;
    const to = join(dst, name);
    if (stat.isDirectory()) {
      copySkillSafely(from, to, skillRoot, budget, depth + 1);
    } else if (stat.isFile()) {
      if (budget.bytes + stat.size > MAX_BYTES_PER_SKILL) continue;
      budget.files += 1;
      budget.bytes += stat.size;
      copyFileSync(from, to);
    }
  }
}
