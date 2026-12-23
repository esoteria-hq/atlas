// Sandboxed JavaScript Code Mode handler (`code.script`) for Atlas Code on Desktop.
// Runs user/model JS inside a locked-down `node:vm` context with `codeGeneration` disabled and
// null-prototype host bridges. Intermediate workspace calls use a 2 MiB internal ceiling so
// scripts never see premature truncation; output spilling runs once at the final return boundary.
import { createContext, Script } from "node:vm";
import {
  CODE_SHELL_MAX_SECONDS,
  type CodeEditParams,
  type CodeScriptResult,
} from "../../contract/generated";
import { isRecord } from "../../shared/narrow";
import type { JobBox } from "../coding-jobs/job-box";
import { type DeviceHandlers, DeviceRefused } from "../device/asks";
import { createFileOps } from "./file-ops";
import { createSearchOps } from "./search-ops";
import { createShellOps } from "./shell-ops";
import { classifyShellCommand } from "./shell-policy";
import { resolveWorkspaceRoot, spillOutput } from "./workspace";

const INTERNAL_MAX_INLINE_CHARS = 2_000_000;
const DEFAULT_SCRIPT_SECONDS = 60;

type CodeScriptHandlers = Pick<DeviceHandlers, "code.script">;

interface ScriptOpsConfig {
  env: Record<string, string | undefined>;
  shell: (command: string) => { program: string; args: string[] };
  boxShell: (command: string) => { program: string; args: string[] };
  box?: JobBox | undefined;
  offLimits?: ((real: string) => boolean) | undefined;
  stop?: ((pid: number) => Promise<void>) | undefined;
  killNow?: ((pid: number) => void) | undefined;
  rgBinary?: string | null | undefined;
  tempsDir?: string | undefined;
  maxInlineChars: number;
  onOutput?: ((chunk: string, meta: { workspace: string }) => void) | undefined;
}

interface CodeScriptOps {
  handlers: CodeScriptHandlers;
  busy(): boolean;
  stopAll(): void;
}

const BOOTSTRAP_SOURCE = `
(function(rpc, log) {
  "use strict";
  function formatArg(val) {
    if (typeof val === "string") return val;
    if (val === undefined) return "undefined";
    if (val === null) return "null";
    if (typeof val === "object") {
      try { return JSON.stringify(val); } catch { return String(val); }
    }
    return String(val);
  }
  function emitLog(...args) {
    log(args.map(formatArg).join(" "));
  }
  function call(method, args) {
    return new Promise((resolve, reject) => {
      rpc(
        method,
        JSON.stringify(args),
        (resultJson) => {
          try {
            resolve(JSON.parse(resultJson));
          } catch (err) {
            reject(new Error("Failed to parse RPC response: " + String(err)));
          }
        },
        (errorMsg) => {
          reject(new Error(String(errorMsg)));
        }
      );
    });
  }
  const tools = Object.freeze({
    read: (path, opts) => call("read", [path, opts ?? null]),
    grep: (pattern, opts) => call("grep", [pattern, opts ?? null]),
    glob: (pattern, opts) => call("glob", [pattern ?? null, opts ?? null]),
    edit: (path, opts) => call("edit", [path, opts ?? null]),
    write: (path, content) => call("write", [path, content]),
    shell: (command, opts) => call("shell", [command, opts ?? null]),
    gitContext: () => call("gitContext", []),
  });
  return Object.freeze({
    ...tools,
    tools,
    console: Object.freeze({
      log: emitLog,
      info: emitLog,
      warn: emitLog,
      error: emitLog,
    }),
  });
})
`;

const BOOTSTRAP_SCRIPT = new Script(BOOTSTRAP_SOURCE, { filename: "bootstrap.js" });

interface ScriptApi {
  read: unknown;
  grep: unknown;
  glob: unknown;
  edit: unknown;
  write: unknown;
  shell: unknown;
  gitContext: unknown;
  tools: unknown;
  console: unknown;
}

type HostRpcFn = (
  method: string,
  argsJson: string,
  onResolve: (resultJson: string) => void,
  onReject: (errorMsg: string) => void,
) => void;
type HostLogFn = (line: string) => void;
type BootstrapFn = (rpc: HostRpcFn, log: HostLogFn) => ScriptApi;
type UserScriptFn = (...args: unknown[]) => Promise<unknown>;

function isBootstrapFn(value: unknown): value is BootstrapFn {
  return typeof value === "function";
}

function isUserScriptFn(value: unknown): value is UserScriptFn {
  return typeof value === "function";
}

function parseHashlineEdits(raw: unknown): NonNullable<CodeEditParams["edits"]> {
  if (!Array.isArray(raw)) return [];
  const edits: NonNullable<CodeEditParams["edits"]> = [];
  for (const item of raw) {
    if (
      !isRecord(item) ||
      typeof item["op"] !== "string" ||
      typeof item["start_ref"] !== "string"
    ) {
      throw new Error("Each hashline edit requires string op and start_ref.");
    }
    const op = item["op"];
    if (op !== "replace" && op !== "insert_after" && op !== "delete") {
      throw new Error(`Unsupported hashline op: ${op}`);
    }
    edits.push({
      op,
      start_ref: item["start_ref"],
      end_ref: typeof item["end_ref"] === "string" ? item["end_ref"] : null,
      content: typeof item["content"] === "string" ? item["content"] : "",
    });
  }
  return edits;
}

function formatShortArg(value: unknown, limit = 80): string {
  if (typeof value !== "string") return "";
  const compact = value.replace(/\s+/g, " ").trim();
  return compact.length <= limit ? compact : `${compact.slice(0, limit - 3)}...`;
}

function describeRpcCall(method: string, args: unknown[]): string {
  const first = formatShortArg(args[0]);
  return first ? `${method}(${first})` : `${method}()`;
}

function describeRpcResult(method: string, result: unknown): string {
  if (!isRecord(result)) return "done";
  if (method === "read") {
    if (result["binary"]) return "binary";
    return `${Number(result["total_lines"] ?? 0)} lines`;
  }
  if (method === "grep") return `${Number(result["total_matches"] ?? 0)} matches`;
  if (method === "glob") return `${Number(result["total_files"] ?? 0)} files`;
  if (method === "edit" || method === "write") {
    return `+${Number(result["added"] ?? 0)}/-${Number(result["removed"] ?? 0)}`;
  }
  if (method === "shell") {
    return result["timed_out"] ? "timed out" : `exit ${String(result["exit_code"] ?? "null")}`;
  }
  return "done";
}

/** Creates the sandboxed `code.script` handler and its internal shell lifecycle hooks. */
export function createScriptOps(config: ScriptOpsConfig): CodeScriptOps {
  const internalFileOps = createFileOps({
    env: config.env,
    offLimits: config.offLimits,
    maxInlineChars: INTERNAL_MAX_INLINE_CHARS,
  });
  const internalSearchOps = createSearchOps({
    offLimits: config.offLimits,
    maxInlineChars: INTERNAL_MAX_INLINE_CHARS,
    rgBinary: config.rgBinary,
  });
  const internalShellOps = createShellOps({
    env: config.env,
    shell: config.shell,
    boxShell: config.boxShell,
    box: config.box,
    offLimits: config.offLimits,
    stop: config.stop,
    killNow: config.killNow,
    maxInlineChars: INTERNAL_MAX_INLINE_CHARS,
    tempsDir: config.tempsDir,
    onOutput: config.onOutput
      ? (chunk, meta) => {
          config.onOutput?.(chunk, { workspace: meta.workspace });
        }
      : undefined,
  });

  const handlers: CodeScriptHandlers = {
    "code.script": async (params, signal): Promise<CodeScriptResult> => {
      if (!params.code || !params.code.trim()) {
        throw new DeviceRefused("bad_request", "code is required.");
      }
      const root = resolveWorkspaceRoot(params.workspace, config.offLimits);
      const allowMutations = Boolean(params.allow_mutations);
      const seconds = Math.max(
        1,
        Math.min(CODE_SHELL_MAX_SECONDS, Math.floor(params.seconds ?? DEFAULT_SCRIPT_SECONDS)),
      );
      const timeoutMs = seconds * 1000;

      const controller = new AbortController();
      const onExternalAbort = () => controller.abort();
      if (signal) {
        if (signal.aborted) {
          controller.abort();
        } else {
          signal.addEventListener("abort", onExternalAbort, { once: true });
        }
      }

      const emit = (chunk: string) => {
        if (!config.onOutput || !chunk) return;
        try {
          config.onOutput(chunk, { workspace: root });
        } catch {
          // Best-effort live progress streaming; never abort script execution.
        }
      };

      const logs: string[] = [];
      let toolCalls = 0;
      let mutated = false;
      let timedOut = false;
      let settled = false;

      const dispatch = async (method: string, args: unknown[]): Promise<unknown> => {
        if (controller.signal.aborted) {
          throw new Error("Script execution was aborted.");
        }
        toolCalls += 1;

        if (method === "read") {
          const path = args[0];
          if (typeof path !== "string" || !path) {
            throw new Error("read(path, opts?) requires a string path.");
          }
          const opts = isRecord(args[1]) ? args[1] : {};
          const startLine =
            typeof opts["start_line"] === "number" && Number.isInteger(opts["start_line"])
              ? opts["start_line"]
              : 1;
          const limit =
            typeof opts["limit"] === "number" && Number.isInteger(opts["limit"])
              ? opts["limit"]
              : 2000;
          return internalFileOps["code.read"]({
            workspace: root,
            path,
            start_line: startLine,
            limit,
          });
        }

        if (method === "grep") {
          const pattern = args[0];
          if (typeof pattern !== "string" || !pattern) {
            throw new Error("grep(pattern, opts?) requires a string pattern.");
          }
          const opts = isRecord(args[1]) ? args[1] : {};
          return internalSearchOps["code.grep"](
            {
              workspace: root,
              pattern,
              path: typeof opts["path"] === "string" ? opts["path"] : null,
              glob: typeof opts["glob"] === "string" ? opts["glob"] : null,
              fixed_strings: Boolean(opts["fixed_strings"]),
              case_sensitive: opts["case_sensitive"] !== false,
              max_matches:
                typeof opts["max_matches"] === "number" && Number.isInteger(opts["max_matches"])
                  ? opts["max_matches"]
                  : 500,
            },
            controller.signal,
          );
        }

        if (method === "glob") {
          let pattern: string | null = null;
          let opts: Record<string, unknown> = {};
          if (isRecord(args[0])) {
            opts = args[0];
            if (typeof opts["pattern"] === "string" && opts["pattern"]) {
              pattern = opts["pattern"];
            }
          } else {
            if (typeof args[0] === "string" && args[0]) {
              pattern = args[0];
            }
            if (isRecord(args[1])) {
              opts = args[1];
            }
          }
          return internalSearchOps["code.glob"](
            {
              workspace: root,
              pattern,
              path: typeof opts["path"] === "string" ? opts["path"] : null,
              limit:
                typeof opts["limit"] === "number" && Number.isInteger(opts["limit"])
                  ? opts["limit"]
                  : 1000,
            },
            controller.signal,
          );
        }

        if (method === "edit") {
          if (!allowMutations) {
            throw new Error("Mutations are disabled (allow_mutations=false): edit refused.");
          }
          const path = args[0];
          const opts = args[1];
          if (typeof path !== "string" || !path || !isRecord(opts)) {
            throw new Error("edit(path, opts) requires a path string and an options object.");
          }
          const editParams: CodeEditParams = {
            workspace: root,
            path,
            edits: parseHashlineEdits(opts["edits"]),
            old_string: typeof opts["old_string"] === "string" ? opts["old_string"] : null,
            new_string: typeof opts["new_string"] === "string" ? opts["new_string"] : null,
            replace_all: Boolean(opts["replace_all"]),
          };
          const result = await internalFileOps["code.edit"](editParams);
          mutated = true;
          return result;
        }

        if (method === "write") {
          if (!allowMutations) {
            throw new Error("Mutations are disabled (allow_mutations=false): write refused.");
          }
          const path = args[0];
          const content = args[1];
          if (typeof path !== "string" || !path || typeof content !== "string") {
            throw new Error("write(path, content) requires string path and content.");
          }
          const result = await internalFileOps["code.write"]({
            workspace: root,
            path,
            content,
          });
          mutated = true;
          return result;
        }

        if (method === "shell") {
          const command = args[0];
          if (typeof command !== "string" || !command.trim()) {
            throw new Error("shell(command, opts?) requires a command string.");
          }
          const classification = classifyShellCommand(command);
          if (classification.safety === "forbidden") {
            throw new Error(`Command refused: ${classification.reason}`);
          }
          if (classification.safety !== "read_only" && !allowMutations) {
            throw new Error(
              `Mutations are disabled (allow_mutations=false): shell command is not read-only (${classification.reason}).`,
            );
          }
          if (classification.safety !== "read_only") {
            mutated = true;
          }
          const opts = isRecord(args[1]) ? args[1] : {};
          const requestedSec =
            typeof opts["seconds"] === "number" && Number.isInteger(opts["seconds"])
              ? Math.max(1, Math.min(opts["seconds"], seconds))
              : seconds;
          return internalShellOps.handlers["code.shell"](
            {
              workspace: root,
              command,
              seconds: requestedSec,
              background: false,
              unsandboxed: false,
              cwd: typeof opts["cwd"] === "string" ? opts["cwd"] : null,
            },
            controller.signal,
          );
        }

        if (method === "gitContext") {
          return internalFileOps["code.git_context"]({ workspace: root });
        }

        throw new Error(`Unknown CodeScript workspace binding: ${method}`);
      };

      const hostRpc = (
        method: string,
        argsJson: string,
        onResolve: (resultJson: string) => void,
        onReject: (errorMsg: string) => void,
      ) => {
        let parsedArgs: unknown[] = [];
        try {
          const parsed: unknown = JSON.parse(argsJson);
          if (Array.isArray(parsed)) parsedArgs = parsed;
        } catch {
          parsedArgs = [];
        }
        const methodName = String(method);
        const label = describeRpcCall(methodName, parsedArgs);
        emit(`[script] ${label}...\n`);
        dispatch(methodName, parsedArgs).then(
          (res) => {
            if (settled) return;
            emit(`[script] ${label} -> ${describeRpcResult(methodName, res)}\n`);
            try {
              onResolve(JSON.stringify(res ?? null));
            } catch (err) {
              onReject(err instanceof Error ? err.message : String(err));
            }
          },
          (err) => {
            if (settled) return;
            const msg = err instanceof Error ? err.message : String(err);
            emit(`[script] ${label} -> error: ${msg}\n`);
            onReject(msg);
          },
        );
      };
      Object.setPrototypeOf(hostRpc, null);

      const hostLog = (line: string) => {
        const text = String(line);
        logs.push(text);
        emit(`${text}\n`);
      };
      Object.setPrototypeOf(hostLog, null);

      let timer: ReturnType<typeof setTimeout> | undefined;
      try {
        const sandbox: Record<string, unknown> = {};
        Object.setPrototypeOf(sandbox, null);
        const ctx = createContext(sandbox, {
          codeGeneration: { strings: false, wasm: false },
        });
        const rawMakeApi: unknown = BOOTSTRAP_SCRIPT.runInContext(ctx, { timeout: timeoutMs });
        if (!isBootstrapFn(rawMakeApi)) {
          throw new Error("Script bootstrap failed to initialize.");
        }
        const api = rawMakeApi(hostRpc, hostLog);

        const wrappedSource = `(async function(read, grep, glob, edit, write, shell, gitContext, tools, console) {\n"use strict";\n${params.code}\n})`;
        const userScript = new Script(wrappedSource, { filename: "code-script.js" });
        const rawFn: unknown = userScript.runInContext(ctx, { timeout: timeoutMs });
        if (!isUserScriptFn(rawFn)) {
          throw new Error("Script failed to compile into an async function.");
        }

        const execution = Promise.resolve().then(() =>
          rawFn(
            api.read,
            api.grep,
            api.glob,
            api.edit,
            api.write,
            api.shell,
            api.gitContext,
            api.tools,
            api.console,
          ),
        );

        const timeoutPromise = new Promise<never>((_resolve, reject) => {
          timer = setTimeout(() => {
            timedOut = true;
            controller.abort();
            reject(new Error(`Script timed out after ${seconds}s.`));
          }, timeoutMs);
        });

        const value = await Promise.race([execution, timeoutPromise]);
        const finalText = combineOutput(logs, value);
        const spilled = spillOutput(root, "script", finalText, config.maxInlineChars);
        return {
          ok: true,
          output: spilled.text,
          tool_calls: toolCalls,
          mutated,
          timed_out: false,
          truncated: spilled.truncated,
          spilled_path: spilled.spilledPath,
          error: null,
        };
      } catch (err) {
        const isVmTimeout =
          err instanceof Error && (err.message.includes("Script execution timed out") || timedOut);
        if (isVmTimeout) {
          timedOut = true;
          controller.abort();
        }
        const message = timedOut
          ? `Script timed out after ${seconds}s.`
          : err instanceof Error
            ? err.message
            : String(err);
        const finalText = logs.join("\n");
        const spilled = spillOutput(root, "script", finalText, config.maxInlineChars);
        return {
          ok: false,
          output: spilled.text,
          tool_calls: toolCalls,
          mutated,
          timed_out: timedOut,
          truncated: spilled.truncated,
          spilled_path: spilled.spilledPath,
          error: message,
        };
      } finally {
        settled = true;
        controller.abort();
        if (timer !== undefined) clearTimeout(timer);
        if (signal) signal.removeEventListener("abort", onExternalAbort);
      }
    },
  };

  return {
    handlers,
    busy: internalShellOps.busy,
    stopAll: internalShellOps.stopAll,
  };
}

function combineOutput(logs: string[], value: unknown): string {
  const parts = [...logs];
  if (value !== undefined) {
    if (typeof value === "string") {
      parts.push(value);
    } else {
      try {
        parts.push(JSON.stringify(value, null, 2));
      } catch {
        parts.push(String(value));
      }
    }
  }
  return parts.join("\n");
}
