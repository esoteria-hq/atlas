// Workspace-scoped file and git context handlers (`code.read`, `code.edit`, `code.write`,
// `code.git_context`) for Atlas Code.
import { execFile } from "node:child_process";
import { randomBytes } from "node:crypto";
import {
  existsSync,
  mkdirSync,
  readFileSync,
  realpathSync,
  renameSync,
  statSync,
  unlinkSync,
  writeFileSync,
} from "node:fs";
import { dirname, extname, join } from "node:path";
import {
  CODE_READ_DEFAULT_LINES,
  type CodeEditResult,
  type CodeGitContextResult,
  type CodeReadResult,
  type CodeWriteResult,
} from "../../contract/generated";
import { type DeviceHandlers, DeviceRefused } from "../device/asks";
import {
  applyExactEdit,
  applyHashlineEdits,
  formatHashlines,
  splitFileLines,
  unifiedDiff,
} from "./hashline";
import {
  isWithinDirectory,
  resolveWorkspacePath,
  resolveWorkspaceRoot,
  spillOutput,
} from "./workspace";

const BINARY_PROBE_BYTES = 8_192;
const MAX_MEDIA_READ_BYTES = 20 * 1024 * 1024;
const MAX_INSTRUCTION_FILE_CHARS = 32_768;
const MAX_STATUS_SUMMARY_CHARS = 8_000;
const GIT_TIMEOUT_MS = 10_000;
const INSTRUCTION_CANDIDATES = ["AGENTS.md", "CLAUDE.md", ".claude/CLAUDE.md"] as const;
const MEDIA_MIME_BY_EXT: Readonly<Record<string, string>> = {
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".webp": "image/webp",
  ".gif": "image/gif",
  ".pdf": "application/pdf",
};

type CodeFileHandlers = Pick<
  DeviceHandlers,
  "code.read" | "code.edit" | "code.write" | "code.git_context"
>;

interface FileOpsConfig {
  env: Record<string, string | undefined>;
  offLimits?: ((real: string) => boolean) | undefined;
  maxInlineChars: number;
  maxMediaBytes?: number | undefined;
}

function hasValidMediaHeader(mime: string, raw: Buffer): boolean {
  if (mime === "image/png") {
    return (
      raw.length >= 8 && raw[0] === 0x89 && raw[1] === 0x50 && raw[2] === 0x4e && raw[3] === 0x47
    );
  }
  if (mime === "image/jpeg") {
    return raw.length >= 3 && raw[0] === 0xff && raw[1] === 0xd8 && raw[2] === 0xff;
  }
  if (mime === "image/gif") {
    const sig = raw.subarray(0, 6).toString("ascii");
    return sig === "GIF87a" || sig === "GIF89a";
  }
  if (mime === "image/webp") {
    return (
      raw.length >= 12 &&
      raw.subarray(0, 4).toString("ascii") === "RIFF" &&
      raw.subarray(8, 12).toString("ascii") === "WEBP"
    );
  }
  if (mime === "application/pdf") {
    return raw.length >= 5 && raw.subarray(0, 5).toString("ascii") === "%PDF-";
  }
  return false;
}

/** True when the first 8 KiB of `buf` contains a NUL byte. */
export function isBinaryBuffer(buf: Buffer): boolean {
  const limit = Math.min(buf.length, BINARY_PROBE_BYTES);
  for (let i = 0; i < limit; i += 1) {
    if (buf[i] === 0) return true;
  }
  return false;
}

/** Creates the file read/edit/write and git-context handlers for Atlas Code. */
export function createFileOps(config: FileOpsConfig): CodeFileHandlers {
  return {
    "code.read": async (params): Promise<CodeReadResult> => {
      const root = resolveWorkspaceRoot(params.workspace, config.offLimits);
      const target = resolveWorkspacePath(root, params.path, {
        mustExist: true,
        offLimits: config.offLimits,
      });
      const stats = statSync(target.real);
      if (!stats.isFile()) {
        throw new DeviceRefused("bad_request", `Path is not a file: ${params.path}`);
      }
      const mediaMime = MEDIA_MIME_BY_EXT[extname(target.relative).toLowerCase()];
      if (mediaMime !== undefined) {
        const maxBytes = config.maxMediaBytes ?? MAX_MEDIA_READ_BYTES;
        if (stats.size > maxBytes) {
          throw new DeviceRefused(
            "bad_request",
            `File exceeds the safe read limit (${stats.size} bytes > ${maxBytes} bytes): ${params.path}`,
          );
        }
        const rawMedia = readFileSync(target.real);
        if (!hasValidMediaHeader(mediaMime, rawMedia)) {
          throw new DeviceRefused(
            "bad_request",
            `File bytes do not match ${mediaMime}: ${params.path}`,
          );
        }
        return {
          path: target.relative,
          content: `data:${mediaMime};base64,${rawMedia.toString("base64")}`,
          total_lines: 0,
          start_line: 1,
          end_line: 0,
          truncated: false,
          binary: true,
          spilled_path: null,
        };
      }
      const raw = readFileSync(target.real);
      if (isBinaryBuffer(raw)) {
        return {
          path: target.relative,
          content: "",
          total_lines: 0,
          start_line: 1,
          end_line: 0,
          truncated: false,
          binary: true,
          spilled_path: null,
        };
      }
      const { lines } = splitFileLines(raw.toString("utf8"));
      const totalLines = lines.length;
      const startLine = Math.max(1, params.start_line ?? 1);
      const limit = Math.max(1, Math.min(2000, params.limit ?? CODE_READ_DEFAULT_LINES));
      const startIdx = Math.min(startLine - 1, totalLines);
      const endIdx = Math.min(startIdx + limit, totalLines);
      const slice = lines.slice(startIdx, endIdx);
      const formatted = formatHashlines(slice, startLine);
      const spilled = spillOutput(root, "read", formatted, config.maxInlineChars);
      const endLine = slice.length > 0 ? startLine + slice.length - 1 : 0;

      return {
        path: target.relative,
        content: spilled.text,
        total_lines: totalLines,
        start_line: startLine,
        end_line: endLine,
        truncated: endIdx < totalLines || spilled.truncated,
        binary: false,
        spilled_path: spilled.spilledPath,
      };
    },

    "code.edit": async (params): Promise<CodeEditResult> => {
      const root = resolveWorkspaceRoot(params.workspace, config.offLimits);
      const target = resolveWorkspacePath(root, params.path, {
        mustExist: true,
        offLimits: config.offLimits,
      });
      const stats = statSync(target.real);
      if (!stats.isFile()) {
        throw new DeviceRefused("bad_request", `Path is not a file: ${params.path}`);
      }
      const raw = readFileSync(target.real);
      if (isBinaryBuffer(raw)) {
        throw new DeviceRefused("bad_request", `Cannot edit binary file: ${params.path}`);
      }
      const before = raw.toString("utf8");

      let after: string;
      let strategy: "hashline" | "exact";
      try {
        if (params.edits && params.edits.length > 0) {
          strategy = "hashline";
          after = applyHashlineEdits(before, params.edits);
        } else if (typeof params.old_string === "string" && typeof params.new_string === "string") {
          strategy = "exact";
          after = applyExactEdit(
            before,
            params.old_string,
            params.new_string,
            params.replace_all ?? false,
          );
        } else {
          throw new DeviceRefused(
            "bad_request",
            "code.edit requires non-empty edits or both old_string and new_string.",
          );
        }
      } catch (error) {
        if (error instanceof DeviceRefused) throw error;
        throw new DeviceRefused(
          "bad_request",
          error instanceof Error ? error.message : String(error),
        );
      }

      atomicWriteFile(target.real, after, stats.mode & 0o777);
      const { diff, added, removed } = unifiedDiff(target.relative, before, after);
      return { path: target.relative, diff, added, removed, strategy };
    },

    "code.write": async (params): Promise<CodeWriteResult> => {
      const root = resolveWorkspaceRoot(params.workspace, config.offLimits);
      const target = resolveWorkspacePath(root, params.path, {
        mustExist: false,
        offLimits: config.offLimits,
      });
      const existed = existsSync(target.real);
      let before = "";
      let mode: number | undefined;
      if (existed) {
        const stats = statSync(target.real);
        if (!stats.isFile()) {
          throw new DeviceRefused("bad_request", `Cannot overwrite non-file path: ${params.path}`);
        }
        before = readFileSync(target.real, "utf8");
        mode = stats.mode & 0o777;
      }

      const parentDir = dirname(target.real);
      mkdirSync(parentDir, { recursive: true });
      const realParent = realpathSync(parentDir);
      if (!isWithinDirectory(root, realParent)) {
        throw new DeviceRefused("off_limits", `Parent directory escapes workspace: ${params.path}`);
      }

      atomicWriteFile(target.real, params.content, mode);
      const { diff, added, removed } = unifiedDiff(target.relative, before, params.content);
      return {
        path: target.relative,
        diff,
        added,
        removed,
        created: !existed,
      };
    },

    "code.git_context": async (params): Promise<CodeGitContextResult> => {
      const root = resolveWorkspaceRoot(params.workspace, config.offLimits);
      const gitEnv = { ...config.env, GIT_TERMINAL_PROMPT: "0" };

      const [branchOut, headOut, statusOut] = await Promise.all([
        runGit(root, ["rev-parse", "--abbrev-ref", "HEAD"], gitEnv),
        runGit(root, ["rev-parse", "--short", "HEAD"], gitEnv),
        runGit(root, ["status", "--short"], gitEnv),
      ]);

      const branch = branchOut.ok ? branchOut.stdout.trim() || null : null;
      const head = headOut.ok ? headOut.stdout.trim() || null : null;
      const rawStatus = statusOut.ok ? statusOut.stdout.trimEnd() : "";
      const dirty = rawStatus.trim().length > 0;
      const statusSummary =
        rawStatus.length > MAX_STATUS_SUMMARY_CHARS
          ? `${rawStatus.slice(0, MAX_STATUS_SUMMARY_CHARS)}\n[truncated]`
          : rawStatus;

      const instructionFiles: Record<string, string> = {};
      for (const candidate of INSTRUCTION_CANDIDATES) {
        try {
          const resolved = resolveWorkspacePath(root, candidate, {
            mustExist: false,
            offLimits: config.offLimits,
          });
          if (!existsSync(resolved.real) || !statSync(resolved.real).isFile()) continue;
          const raw = readFileSync(resolved.real);
          if (isBinaryBuffer(raw)) continue;
          const text = raw.toString("utf8");
          instructionFiles[candidate] =
            text.length > MAX_INSTRUCTION_FILE_CHARS
              ? `${text.slice(0, MAX_INSTRUCTION_FILE_CHARS)}\n[truncated]`
              : text;
        } catch {
          // Ignore instruction files that escape the workspace or are off-limits.
        }
      }

      return {
        root,
        branch,
        head,
        dirty,
        status_summary: statusSummary,
        instruction_files: instructionFiles,
      };
    },
  };
}

function atomicWriteFile(filePath: string, content: string, mode?: number): void {
  const tmpPath = join(
    dirname(filePath),
    `.atlas-code-${process.pid}-${randomBytes(6).toString("hex")}.tmp`,
  );
  try {
    writeFileSync(tmpPath, content, mode !== undefined ? { encoding: "utf8", mode } : "utf8");
    renameSync(tmpPath, filePath);
  } catch (error) {
    try {
      unlinkSync(tmpPath);
    } catch {
      // Ignore cleanup errors if temp file was never created.
    }
    throw error;
  }
}

function runGit(
  cwd: string,
  args: readonly string[],
  env: Record<string, string | undefined>,
): Promise<{ ok: boolean; stdout: string }> {
  return new Promise((resolve) => {
    execFile(
      "git",
      [...args],
      { cwd, env, timeout: GIT_TIMEOUT_MS, maxBuffer: 2 * 1024 * 1024, windowsHide: true },
      (error, stdout) => {
        if (error) {
          resolve({ ok: false, stdout: "" });
          return;
        }
        resolve({ ok: true, stdout: String(stdout) });
      },
    );
  });
}
