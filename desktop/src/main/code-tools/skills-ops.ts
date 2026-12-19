// Workspace-bounded hierarchical coding skill discovery and reader (`code.skills`) for Atlas Code.
import { readdirSync, readFileSync, realpathSync, statSync } from "node:fs";
import { isAbsolute, join, relative, resolve, sep } from "node:path";
import type {
  CodeSkillsCategory,
  CodeSkillsItem,
  CodeSkillsParams,
  CodeSkillsResult,
} from "../../contract/generated";
import { DeviceRefused, type DeviceHandlers } from "../device/asks";
import { isWithinDirectory, resolveWorkspaceRoot } from "./workspace";

const SKILL_ROOTS = [".claude/skills", ".atlas/skills", ".agents/skills"] as const;
const MAX_SKILL_BYTES = 32 * 1024;
const HEAD_READ_BYTES = 8192;
const SUMMARY_SAMPLE_COUNT = 3;
const SAFE_CATEGORY_RE = /[^a-z0-9_-]+/g;
const FRONTMATTER_KEY_RE = /^([A-Za-z0-9_-]+)\s*:\s*(.*)$/;

const CATEGORY_PREFIX_RULES: ReadonlyArray<readonly [readonly string[], string]> = [
  [["formal-"], "formal"],
  [["verify-", "benchmark", "test"], "verification"],
  [["create-", "write-"], "authoring"],
  [["architect", "grill", "plan", "design", "domain-", "codebase-"], "planning"],
  [["diagnos", "debug", "blast-", "fix"], "debugging"],
  [["implement", "poteto", "refactor", "gardener", "improve"], "engineering"],
];

interface DiscoveredSkill {
  name: string;
  category: string;
  description: string;
  relPath: string;
  folderRel: string;
}

interface SkillsOpsDeps {
  offLimits?: ((real: string) => boolean) | undefined;
}

function stripYamlQuotes(value: string): string {
  const trimmed = value.trim();
  if (
    trimmed.length >= 2 &&
    trimmed[0] === trimmed[trimmed.length - 1] &&
    (trimmed[0] === "'" || trimmed[0] === '"')
  ) {
    return trimmed.slice(1, -1).trim();
  }
  return trimmed;
}

function frontmatterBlockLines(text: string): string[] {
  const lines = text.split(/\r?\n/);
  if (lines.length === 0 || (lines[0] ?? "").trim() !== "---") {
    return [];
  }
  for (let idx = 1; idx < lines.length; idx += 1) {
    if ((lines[idx] ?? "").trim() === "---") {
      return lines.slice(1, idx);
    }
  }
  return [];
}

function consumeYamlValue(blockLines: string[], start: number, rest: string): [string, number] {
  const isScalarBlock = rest === ">" || rest === "|" || rest === ">-" || rest === "|-";
  const collected: string[] = isScalarBlock || !rest ? [] : [stripYamlQuotes(rest)];
  let idx = start;
  while (idx < blockLines.length) {
    const nxt = blockLines[idx] ?? "";
    const startsWithSpace = nxt.length > 0 && /\s/.test(nxt[0] ?? "");
    if (isScalarBlock) {
      if (nxt && !startsWithSpace) {
        break;
      }
    } else if (!nxt || !startsWithSpace || FRONTMATTER_KEY_RE.test(nxt.trimStart())) {
      break;
    }
    collected.push(nxt.trim());
    idx += 1;
  }
  return [collected.filter(Boolean).join(" ").trim(), idx];
}

function parseFrontmatter(text: string): Record<string, string> {
  const blockLines = frontmatterBlockLines(text);
  if (blockLines.length === 0) {
    return {};
  }
  const fields: Record<string, string> = {};
  let idx = 0;
  while (idx < blockLines.length) {
    const raw = blockLines[idx] ?? "";
    idx += 1;
    const trimmed = raw.trim();
    if (!trimmed || trimmed.startsWith("#")) {
      continue;
    }
    const match = FRONTMATTER_KEY_RE.exec(raw);
    if (!match) {
      continue;
    }
    const key = (match[1] ?? "").trim().toLowerCase();
    const rest = (match[2] ?? "").trim();
    const [val, nextIdx] = consumeYamlValue(blockLines, idx, rest);
    fields[key] = val;
    idx = nextIdx;
  }
  return fields;
}

function classifySkillCategory(name: string, explicit?: string): string {
  if (explicit) {
    const cleaned = explicit
      .trim()
      .toLowerCase()
      .replace(SAFE_CATEGORY_RE, "-")
      .replace(/^-+|-+$/g, "");
    if (cleaned) {
      return cleaned;
    }
  }
  const lowered = name.trim().toLowerCase();
  if (lowered === "formal") {
    return "formal";
  }
  for (const [prefixes, category] of CATEGORY_PREFIX_RULES) {
    if (prefixes.some((prefix) => lowered.startsWith(prefix))) {
      return category;
    }
  }
  return "general";
}

function safeResolveWithin(
  root: string,
  candidate: string,
  offLimits?: (real: string) => boolean,
): string | null {
  let resolved: string;
  try {
    resolved = realpathSync(candidate);
  } catch {
    return null;
  }
  if (!isWithinDirectory(root, resolved) || offLimits?.(resolved)) {
    return null;
  }
  return resolved;
}

function toPosixRel(root: string, target: string): string {
  return relative(root, target).split(sep).join("/");
}

function loadSkillEntry(
  root: string,
  entryPath: string,
  entryName: string,
  offLimits?: (real: string) => boolean,
): DiscoveredSkill | null {
  const skillDir = safeResolveWithin(root, entryPath, offLimits);
  if (!skillDir) {
    return null;
  }
  try {
    if (!statSync(skillDir).isDirectory()) {
      return null;
    }
  } catch {
    return null;
  }
  const skillFile = safeResolveWithin(root, join(skillDir, "SKILL.md"), offLimits);
  if (!skillFile || !isWithinDirectory(skillDir, skillFile)) {
    return null;
  }
  let head: string;
  try {
    if (!statSync(skillFile).isFile()) {
      return null;
    }
    const buf = readFileSync(skillFile);
    head = buf.subarray(0, HEAD_READ_BYTES).toString("utf8");
  } catch {
    return null;
  }
  const meta = parseFrontmatter(head);
  const name = (meta["name"] || entryName).trim() || entryName;
  const description = (meta["description"] || "").split(/\s+/).filter(Boolean).join(" ");
  return {
    name,
    category: classifySkillCategory(name, meta["category"]),
    description,
    relPath: toPosixRel(root, skillFile),
    folderRel: toPosixRel(root, skillDir),
  };
}

function discoverSkills(root: string, offLimits?: (real: string) => boolean): DiscoveredSkill[] {
  const discovered: DiscoveredSkill[] = [];
  const seenNames = new Set<string>();

  for (const relRoot of SKILL_ROOTS) {
    const skillsDir = safeResolveWithin(root, join(root, relRoot), offLimits);
    if (!skillsDir) {
      continue;
    }
    let names: string[];
    try {
      if (!statSync(skillsDir).isDirectory()) {
        continue;
      }
      names = readdirSync(skillsDir).sort();
    } catch {
      continue;
    }
    for (const entryName of names) {
      const info = loadSkillEntry(root, join(skillsDir, entryName), entryName, offLimits);
      if (!info || seenNames.has(info.name)) {
        continue;
      }
      seenNames.add(info.name);
      discovered.push(info);
    }
  }

  discovered.sort((a, b) =>
    a.category === b.category ? a.name.localeCompare(b.name) : a.category.localeCompare(b.category),
  );
  return discovered;
}

function buildSkillTree(skills: readonly DiscoveredSkill[]): CodeSkillsCategory[] {
  const grouped = new Map<string, DiscoveredSkill[]>();
  for (const skill of skills) {
    const bucket = grouped.get(skill.category);
    if (bucket) {
      bucket.push(skill);
    } else {
      grouped.set(skill.category, [skill]);
    }
  }

  const categories: CodeSkillsCategory[] = [];
  for (const catName of Array.from(grouped.keys()).sort()) {
    const members = (grouped.get(catName) ?? [])
      .slice()
      .sort((a, b) => a.name.localeCompare(b.name));
    const sample = members.slice(0, SUMMARY_SAMPLE_COUNT).map((item) => item.name);
    let summary = sample.join(", ");
    if (members.length > SUMMARY_SAMPLE_COUNT) {
      summary = `${summary}, ...`;
    }
    categories.push({
      name: catName,
      count: members.length,
      summary,
    });
  }
  return categories;
}

function listSiblingMarkdownFiles(
  root: string,
  skillDir: string,
  offLimits?: (real: string) => boolean,
): string[] {
  const siblings = new Set<string>();
  const visitedDirs = new Set<string>([skillDir]);
  const stack: string[] = [skillDir];

  while (stack.length > 0) {
    const current = stack.pop();
    if (!current) {
      continue;
    }
    let entries: string[];
    try {
      entries = readdirSync(current).sort();
    } catch {
      continue;
    }
    for (const entry of entries) {
      const resolved = safeResolveWithin(root, join(current, entry), offLimits);
      if (!resolved || !isWithinDirectory(skillDir, resolved)) {
        continue;
      }
      let stat: ReturnType<typeof statSync>;
      try {
        stat = statSync(resolved);
      } catch {
        continue;
      }
      if (stat.isDirectory()) {
        if (!visitedDirs.has(resolved)) {
          visitedDirs.add(resolved);
          stack.push(resolved);
        }
        continue;
      }
      if (stat.isFile() && resolved.toLowerCase().endsWith(".md")) {
        const rel = toPosixRel(skillDir, resolved);
        if (rel !== "SKILL.md") {
          siblings.add(rel);
        }
      }
    }
  }

  return Array.from(siblings).sort();
}

function findSkill(
  skills: readonly DiscoveredSkill[],
  rawName: string,
): DiscoveredSkill | undefined {
  const cleaned = rawName.trim().replace(/^\/+|\/+$/g, "");
  if (!cleaned) {
    return undefined;
  }
  const slashIdx = cleaned.indexOf("/");
  if (slashIdx >= 0) {
    const catKey = cleaned.slice(0, slashIdx).trim().toLowerCase();
    const skillPart = cleaned.slice(slashIdx + 1);
    return (
      skills.find((item) => item.name === skillPart && item.category === catKey) ??
      skills.find((item) => item.name === skillPart)
    );
  }
  return skills.find((item) => item.name === cleaned);
}

function handleListSkills(
  root: string,
  params: CodeSkillsParams,
  offLimits?: (real: string) => boolean,
): CodeSkillsResult {
  const discovered = discoverSkills(root, offLimits);
  const categories = buildSkillTree(discovered);
  const rawCategory = params.category
    ?.trim()
    .replace(/^\/+|\/+$/g, "")
    .toLowerCase();
  const filtered = rawCategory
    ? discovered.filter((item) => item.category === rawCategory)
    : discovered;
  const skills: CodeSkillsItem[] = filtered.map((item) => ({
    name: item.name,
    category: item.category,
    description: item.description,
    path: item.relPath,
  }));
  return {
    categories,
    skills,
    total_skills: discovered.length,
  };
}

function handleReadSkill(
  root: string,
  params: CodeSkillsParams,
  offLimits?: (real: string) => boolean,
): CodeSkillsResult {
  const rawName = params.name?.trim();
  if (!rawName) {
    throw new DeviceRefused("bad_request", "name is required when action is 'read'.");
  }
  const discovered = discoverSkills(root, offLimits);
  const skill = findSkill(discovered, rawName);
  if (!skill) {
    throw new DeviceRefused("not_found", `Coding skill not found in workspace: ${rawName}`);
  }
  const skillDir = safeResolveWithin(root, join(root, skill.folderRel), offLimits);
  if (!skillDir) {
    throw new DeviceRefused(
      "off_limits",
      `Skill directory escapes workspace root: ${skill.folderRel}`,
    );
  }
  const requested = (params.file ?? "SKILL.md").trim() || "SKILL.md";
  if (requested.includes("\0") || isAbsolute(requested)) {
    throw new DeviceRefused(
      "off_limits",
      `Skill file path must be relative to the skill folder: ${requested}`,
    );
  }
  const candidate = resolve(skillDir, requested);
  if (!isWithinDirectory(skillDir, candidate)) {
    throw new DeviceRefused("off_limits", `Skill file escapes skill folder: ${requested}`);
  }
  let realTarget: string;
  try {
    realTarget = realpathSync(candidate);
  } catch {
    throw new DeviceRefused(
      "not_found",
      `File not found inside skill '${skill.name}': ${requested}`,
    );
  }
  if (
    !isWithinDirectory(skillDir, realTarget) ||
    !isWithinDirectory(root, realTarget) ||
    offLimits?.(realTarget)
  ) {
    throw new DeviceRefused("off_limits", `Skill file escapes skill folder: ${requested}`);
  }
  if (!statSync(realTarget).isFile()) {
    throw new DeviceRefused(
      "not_found",
      `File not found inside skill '${skill.name}': ${requested}`,
    );
  }

  const rawBytes = readFileSync(realTarget);
  const truncated = rawBytes.length > MAX_SKILL_BYTES;
  let content = rawBytes.subarray(0, MAX_SKILL_BYTES).toString("utf8");
  if (truncated) {
    content += "\n\n[truncated at 32 KiB]";
  }
  return {
    name: skill.name,
    path: toPosixRel(root, realTarget),
    content,
    sibling_files: listSiblingMarkdownFiles(root, skillDir, offLimits),
    truncated,
  };
}

/** Creates the `code.skills` device handler for workspace skill discovery and reads. */
export function createSkillsOps(deps: SkillsOpsDeps): Pick<DeviceHandlers, "code.skills"> {
  return {
    "code.skills": async (params) => {
      const root = resolveWorkspaceRoot(params.workspace, deps.offLimits);
      if (params.action === "read") {
        return handleReadSkill(root, params, deps.offLimits);
      }
      return handleListSkills(root, params, deps.offLimits);
    },
  };
}
