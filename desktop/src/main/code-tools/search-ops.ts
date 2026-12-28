// Workspace-scoped search and file-listing handlers (`code.grep`, `code.glob`) with ripgrep and
// pure-Node fallbacks for Atlas Code.
import { spawn } from "node:child_process";
import { lstatSync, readdirSync, readFileSync, realpathSync, statSync } from "node:fs";
import { basename, isAbsolute, join, relative, sep } from "node:path";
import type { CodeGlobResult, CodeGrepMatch, CodeGrepResult } from "../../contract/generated";
import { isRecord } from "../../shared/narrow";
import { type DeviceHandlers, DeviceRefused } from "../device/asks";
import { isBinaryBuffer } from "./file-ops";
import { lineHash, splitFileLines } from "./hashline";
import {
  isWithinDirectory,
  resolveWorkspacePath,
  resolveWorkspaceRoot,
  spillOutput,
} from "./workspace";

const SEARCH_TIMEOUT_MS = 30_000;
const LONGEST_HOLD_MS = 8;

/** Lets the windows have the main process back whenever a search has held it for 8 ms. */
function breather(): () => Promise<void> | undefined {
  let since = performance.now();
  return () => {
    if (performance.now() - since < LONGEST_HOLD_MS) return undefined;
    return new Promise((resolve) =>
      setImmediate(() => {
        since = performance.now();
        resolve();
      }),
    );
  };
}

type CodeSearchHandlers = Pick<DeviceHandlers, "code.grep" | "code.glob">;

interface SearchOpsConfig {
  offLimits?: ((real: string) => boolean) | undefined;
  maxInlineChars: number;
  rgBinary?: string | null | undefined;
}

/** Creates the ripgrep-backed (with pure-Node fallback) `code.grep` and `code.glob` handlers. */
export function createSearchOps(config: SearchOpsConfig): CodeSearchHandlers {
  return {
    "code.grep": async (params, signal): Promise<CodeGrepResult> => {
      const root = resolveWorkspaceRoot(params.workspace, config.offLimits);
      const searchTarget = params.path
        ? resolveWorkspacePath(root, params.path, {
            mustExist: true,
            offLimits: config.offLimits,
          })
        : { real: root, relative: "." };
      const maxMatches = Math.max(1, Math.min(500, params.max_matches ?? 100));
      const fixedStrings = params.fixed_strings ?? false;
      const caseSensitive = params.case_sensitive ?? true;

      const allMatches = await runGrep({
        root,
        target: searchTarget.real,
        targetRelative: searchTarget.relative,
        pattern: params.pattern,
        glob: params.glob ?? null,
        fixedStrings,
        caseSensitive,
        offLimits: config.offLimits,
        rgBinary: config.rgBinary,
        signal,
      });

      const kept: CodeGrepMatch[] = [];
      let inlineChars = 0;
      for (const match of allMatches) {
        if (kept.length >= maxMatches) break;
        const entryCost = match.path.length + match.text.length + 16;
        if (kept.length > 0 && inlineChars + entryCost > config.maxInlineChars) break;
        kept.push(match);
        inlineChars += entryCost;
      }

      const truncated = kept.length < allMatches.length;
      let spilledPath: string | null = null;
      if (truncated) {
        const fullListing = allMatches
          .map((m) => `${m.path}:${m.line}:${m.hash}|${m.text}`)
          .join("\n");
        spilledPath = spillOutput(root, "grep", fullListing, 0).spilledPath;
      }

      return {
        matches: kept,
        total_matches: allMatches.length,
        truncated,
        spilled_path: spilledPath,
      };
    },

    "code.glob": async (params, signal): Promise<CodeGlobResult> => {
      const root = resolveWorkspaceRoot(params.workspace, config.offLimits);
      const searchTarget = params.path
        ? resolveWorkspacePath(root, params.path, {
            mustExist: true,
            offLimits: config.offLimits,
          })
        : { real: root, relative: "." };
      const limit = Math.max(1, Math.min(1000, params.limit ?? 200));

      const allFiles = await runGlob({
        root,
        target: searchTarget.real,
        targetRelative: searchTarget.relative,
        pattern: params.pattern ?? null,
        offLimits: config.offLimits,
        rgBinary: config.rgBinary,
        signal,
      });

      const totalFiles = allFiles.length;
      const truncated = totalFiles > limit;
      return {
        files: allFiles.slice(0, limit),
        total_files: totalFiles,
        truncated,
      };
    },
  };
}

interface ExecResult {
  code: number | null;
  stdout: string;
  stderr: string;
  missingBinary: boolean;
}

function runSubprocess(
  program: string,
  args: readonly string[],
  cwd: string,
  signal?: AbortSignal,
): Promise<ExecResult> {
  return new Promise((resolve) => {
    const child = spawn(program, [...args], {
      cwd,
      stdio: ["ignore", "pipe", "pipe"],
      windowsHide: true,
    });
    const outChunks: Buffer[] = [];
    const errChunks: Buffer[] = [];
    let settled = false;
    const finish = (result: ExecResult) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      signal?.removeEventListener("abort", onAbort);
      resolve(result);
    };
    const onAbort = () => {
      child.kill("SIGKILL");
      finish({ code: null, stdout: "", stderr: "Aborted", missingBinary: false });
    };
    signal?.addEventListener("abort", onAbort, { once: true });
    const timer = setTimeout(() => {
      child.kill("SIGKILL");
      finish({ code: null, stdout: "", stderr: "Search timed out", missingBinary: false });
    }, SEARCH_TIMEOUT_MS);

    child.stdout?.on("data", (chunk: Buffer) => outChunks.push(chunk));
    child.stderr?.on("data", (chunk: Buffer) => errChunks.push(chunk));
    child.on("error", (error: NodeJS.ErrnoException) => {
      if (error.code === "ENOENT") {
        finish({ code: null, stdout: "", stderr: "", missingBinary: true });
        return;
      }
      finish({ code: null, stdout: "", stderr: error.message, missingBinary: false });
    });
    child.on("close", (code) => {
      finish({
        code,
        stdout: Buffer.concat(outChunks).toString("utf8"),
        stderr: Buffer.concat(errChunks).toString("utf8"),
        missingBinary: false,
      });
    });
  });
}

async function runGrep(opts: {
  root: string;
  target: string;
  targetRelative: string;
  pattern: string;
  glob: string | null;
  fixedStrings: boolean;
  caseSensitive: boolean;
  offLimits?: ((real: string) => boolean) | undefined;
  rgBinary?: string | null | undefined;
  signal?: AbortSignal | undefined;
}): Promise<CodeGrepMatch[]> {
  if (opts.rgBinary !== null) {
    const rgProgram = opts.rgBinary ?? "rg";
    const args = ["--json", "--no-heading", "--color=never"];
    if (opts.fixedStrings) args.push("--fixed-strings");
    args.push(opts.caseSensitive ? "--case-sensitive" : "--ignore-case");
    if (opts.glob) args.push("--glob", opts.glob);
    pushDefaultExcludes(args, opts.targetRelative);
    args.push("--", opts.pattern, opts.target);

    const ran = await runSubprocess(rgProgram, args, opts.root, opts.signal);
    if (!ran.missingBinary) {
      if (ran.code === 2) {
        throw new DeviceRefused("bad_request", ran.stderr.trim() || "Invalid grep pattern.");
      }
      return parseRgJsonMatches(ran.stdout, opts.root, opts.offLimits);
    }
  }

  return nodeFallbackGrep(opts);
}

function pushDefaultExcludes(args: string[], targetRelative: string): void {
  if (!targetRelative.startsWith(".atlas-code")) {
    args.push("--glob", "!.atlas-code/**");
  }
  if (!targetRelative.startsWith("node_modules")) {
    args.push("--glob", "!node_modules/**");
  }
  if (!targetRelative.startsWith(".git")) {
    args.push("--glob", "!.git/**");
  }
}

function resolveSafePath(
  root: string,
  candidate: string,
  offLimits?: (real: string) => boolean,
): { real: string; relative: string } | null {
  let real: string;
  try {
    real = realpathSync(candidate);
  } catch {
    return null;
  }
  if (!isWithinDirectory(root, real) || offLimits?.(real)) return null;
  return { real, relative: relative(root, real).split(sep).join("/") };
}

async function parseRgJsonMatches(
  stdout: string,
  root: string,
  offLimits?: (real: string) => boolean,
): Promise<CodeGrepMatch[]> {
  const matches: CodeGrepMatch[] = [];
  const resolved = new Map<string, ReturnType<typeof resolveSafePath>>();
  const breathe = breather();
  for (const rawLine of stdout.split("\n")) {
    const pause = breathe();
    if (pause) await pause;
    const trimmed = rawLine.trim();
    if (!trimmed) continue;
    let parsed: unknown;
    try {
      parsed = JSON.parse(trimmed);
    } catch {
      continue;
    }
    if (!isRgMatchEvent(parsed)) continue;
    const rawPath = parsed.data.path.text;
    const candidate = isAbsolute(rawPath) ? rawPath : join(root, rawPath);
    let safe = resolved.get(candidate);
    if (safe === undefined) {
      safe = resolveSafePath(root, candidate, offLimits);
      resolved.set(candidate, safe);
    }
    if (!safe) continue;
    const text = (parsed.data.lines.text ?? "").replace(/\r?\n$/, "");
    matches.push({
      path: safe.relative,
      line: parsed.data.line_number,
      hash: lineHash(text),
      text,
    });
  }
  return matches;
}

interface RgMatchEvent {
  type: "match";
  data: {
    path: { text: string };
    line_number: number;
    lines: { text?: string };
  };
}

function isRgMatchEvent(value: unknown): value is RgMatchEvent {
  if (!isRecord(value) || value["type"] !== "match") return false;
  const data = value["data"];
  if (!isRecord(data)) return false;
  const pathObj = data["path"];
  const linesObj = data["lines"];
  return (
    isRecord(pathObj) &&
    typeof pathObj["text"] === "string" &&
    typeof data["line_number"] === "number" &&
    isRecord(linesObj)
  );
}

async function nodeFallbackGrep(opts: {
  root: string;
  target: string;
  targetRelative: string;
  pattern: string;
  glob: string | null;
  fixedStrings: boolean;
  caseSensitive: boolean;
  offLimits?: ((real: string) => boolean) | undefined;
}): Promise<CodeGrepMatch[]> {
  let matcher: (line: string) => boolean;
  if (opts.fixedStrings) {
    const needle = opts.caseSensitive ? opts.pattern : opts.pattern.toLowerCase();
    matcher = opts.caseSensitive
      ? (line) => line.includes(needle)
      : (line) => line.toLowerCase().includes(needle);
  } else {
    let regex: RegExp;
    try {
      regex = new RegExp(opts.pattern, opts.caseSensitive ? "" : "i");
    } catch {
      throw new DeviceRefused("bad_request", `Invalid regular expression: ${opts.pattern}`);
    }
    matcher = (line) => regex.test(line);
  }

  const globMatcher = opts.glob ? compileGlobMatcher(opts.glob) : null;
  const files = await walkWorkspaceFiles(
    opts.root,
    opts.target,
    opts.targetRelative.startsWith(".atlas-code"),
    opts.offLimits,
  );
  const matches: CodeGrepMatch[] = [];

  const breathe = breather();
  for (const file of files) {
    const pause = breathe();
    if (pause) await pause;
    if (globMatcher && !globMatcher(file.relative)) continue;
    let raw: Buffer;
    try {
      raw = readFileSync(file.real);
    } catch {
      continue;
    }
    if (isBinaryBuffer(raw)) continue;
    const { lines } = splitFileLines(raw.toString("utf8"));
    for (let i = 0; i < lines.length; i += 1) {
      const line = lines[i] ?? "";
      if (matcher(line)) {
        matches.push({
          path: file.relative,
          line: i + 1,
          hash: lineHash(line),
          text: line,
        });
      }
    }
  }
  return matches;
}

async function runGlob(opts: {
  root: string;
  target: string;
  targetRelative: string;
  pattern: string | null;
  offLimits?: ((real: string) => boolean) | undefined;
  rgBinary?: string | null | undefined;
  signal?: AbortSignal | undefined;
}): Promise<string[]> {
  const breathe = breather();
  let entries: Array<{ real: string; relative: string }> | null = null;

  if (opts.rgBinary !== null) {
    const rgProgram = opts.rgBinary ?? "rg";
    const args = ["--files", "--color=never"];
    if (opts.pattern) args.push("--glob", opts.pattern);
    pushDefaultExcludes(args, opts.targetRelative);
    args.push(opts.target);

    const ran = await runSubprocess(rgProgram, args, opts.root, opts.signal);
    if (!ran.missingBinary) {
      if (ran.code === 2) {
        throw new DeviceRefused("bad_request", ran.stderr.trim() || "Invalid glob pattern.");
      }
      entries = [];
      for (const rawLine of ran.stdout.split("\n")) {
        const pause = breathe();
        if (pause) await pause;
        const trimmed = rawLine.trim();
        if (!trimmed) continue;
        const candidate = isAbsolute(trimmed) ? trimmed : join(opts.root, trimmed);
        const safe = resolveSafePath(opts.root, candidate, opts.offLimits);
        if (safe) entries.push(safe);
      }
    }
  }

  if (entries === null) {
    const walked = await walkWorkspaceFiles(
      opts.root,
      opts.target,
      opts.targetRelative.startsWith(".atlas-code"),
      opts.offLimits,
    );
    const globMatcher = opts.pattern ? compileGlobMatcher(opts.pattern) : null;
    entries = globMatcher ? walked.filter((item) => globMatcher(item.relative)) : walked;
  }

  const withMtime: Array<{ relative: string; mtime: number }> = [];
  for (const entry of entries) {
    const pause = breathe();
    if (pause) await pause;
    let mtime = 0;
    try {
      mtime = statSync(entry.real).mtimeMs;
    } catch {
      // Unreadable stat falls back to 0.
    }
    withMtime.push({ relative: entry.relative, mtime });
  }

  withMtime.sort((a, b) => b.mtime - a.mtime || a.relative.localeCompare(b.relative));
  return withMtime.map((item) => item.relative);
}

async function walkWorkspaceFiles(
  root: string,
  start: string,
  includeAtlasCode: boolean,
  offLimits?: (real: string) => boolean,
): Promise<Array<{ real: string; relative: string }>> {
  const breathe = breather();
  const results: Array<{ real: string; relative: string }> = [];
  const visitedDirs = new Set<string>();

  const visit = async (current: string): Promise<void> => {
    const pause = breathe();
    if (pause) await pause;
    const safe = resolveSafePath(root, current, offLimits);
    if (!safe) return;
    let stats;
    try {
      stats = statSync(safe.real);
    } catch {
      return;
    }
    if (stats.isFile()) {
      results.push(safe);
      return;
    }
    if (!stats.isDirectory() || visitedDirs.has(safe.real)) return;
    visitedDirs.add(safe.real);

    let children;
    try {
      children = readdirSync(safe.real, { withFileTypes: true });
    } catch {
      return;
    }
    for (const child of children) {
      if (child.name === ".git" || child.name === "node_modules") continue;
      if (!includeAtlasCode && child.name === ".atlas-code") continue;
      const childPath = join(safe.real, child.name);
      try {
        if (lstatSync(childPath).isSymbolicLink() && !resolveSafePath(root, childPath, offLimits)) {
          continue;
        }
      } catch {
        continue;
      }
      await visit(childPath);
    }
  };

  await visit(start);
  return results;
}

function compileGlobMatcher(rawGlob: string): (relPath: string) => boolean {
  const negated = rawGlob.startsWith("!");
  const pattern = negated ? rawGlob.slice(1) : rawGlob;
  const matchBasenameOnly = !pattern.includes("/");
  const regex = globPatternToRegExp(pattern);
  return (relPath) => {
    const candidate = matchBasenameOnly ? basename(relPath) : relPath;
    const matched = regex.test(candidate) || regex.test(relPath);
    return negated ? !matched : matched;
  };
}

function globPatternToRegExp(pattern: string): RegExp {
  let out = "^";
  let i = 0;
  while (i < pattern.length) {
    const ch = pattern[i] ?? "";
    if (ch === "*") {
      if (pattern[i + 1] === "*") {
        if (pattern[i + 2] === "/") {
          out += "(?:.*/)?";
          i += 3;
          continue;
        }
        out += ".*";
        i += 2;
        continue;
      }
      out += "[^/]*";
      i += 1;
      continue;
    }
    if (ch === "?") {
      out += "[^/]";
      i += 1;
      continue;
    }
    if (ch === "{") {
      const close = pattern.indexOf("}", i + 1);
      if (close !== -1) {
        const alts = pattern
          .slice(i + 1, close)
          .split(",")
          .map((alt) => escapeRegexLiteral(alt));
        out += `(?:${alts.join("|")})`;
        i = close + 1;
        continue;
      }
    }
    out += escapeRegexLiteral(ch);
    i += 1;
  }
  out += "$";
  return new RegExp(out);
}

function escapeRegexLiteral(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}
