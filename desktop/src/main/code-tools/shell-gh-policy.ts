// Read-only allowlist helpers for `git remote` and GitHub CLI (`gh`) commands.

const GH_READ_ONLY_ACTIONS: Record<string, ReadonlySet<string>> = {
  auth: new Set(["status"]),
  pr: new Set(["view", "list", "status", "diff", "checks"]),
  issue: new Set(["view", "list", "status"]),
  repo: new Set(["view", "list"]),
  run: new Set(["list", "view"]),
};
const GH_VERSION_HELP_FLAGS = new Set(["--help", "-h"]);
const GH_API_VALUE_FLAGS = new Set([
  "-H",
  "--header",
  "-q",
  "--jq",
  "-t",
  "--template",
  "-p",
  "--preview",
  "--hostname",
  "--cache",
]);
const GH_API_SHORT_VALUE_CHARS = new Set(["H", "q", "t", "p"]);
const GH_API_MUTATING_LONG_FLAGS = new Set(["--raw-field", "--field", "--input"]);
const GH_API_MUTATING_LONG_PREFIXES = ["--raw-field=", "--field=", "--input="];

/** Whether a `git remote` invocation only reads remote configuration. */
export function isReadOnlyGitRemote(args: readonly string[]): boolean {
  let index = 0;
  while (index < args.length && (args[index] === "-v" || args[index] === "--verbose")) {
    index += 1;
  }
  if (index >= args.length) return true;
  const sub = args[index];
  return sub === "show" || sub === "get-url";
}

function hasShortOrLongFlag(args: readonly string[], shortChar: string, longFlag: string): boolean {
  for (const arg of args) {
    if (arg === "--") break;
    if (arg === longFlag || arg.startsWith(`${longFlag}=`)) return true;
    if (arg.startsWith("-") && !arg.startsWith("--") && arg.slice(1).includes(shortChar)) {
      return true;
    }
  }
  return false;
}

function checkGhApiShortFlags(
  arg: string,
  args: readonly string[],
  index: number,
): { ok: boolean; nextIndex: number } {
  const flags = arg.slice(1);
  for (let pos = 0; pos < flags.length; pos += 1) {
    const ch = flags[pos] ?? "";
    if (ch === "f" || ch === "F") return { ok: false, nextIndex: index };
    if (ch === "X") {
      const rest = flags.slice(pos + 1);
      const method = rest || args[index + 1] || "";
      const step = rest ? 1 : 2;
      if (method.toUpperCase() !== "GET") return { ok: false, nextIndex: index };
      return { ok: true, nextIndex: index + step };
    }
    if (GH_API_SHORT_VALUE_CHARS.has(ch)) {
      const step = pos + 1 < flags.length ? 1 : 2;
      return { ok: true, nextIndex: index + step };
    }
  }
  return { ok: true, nextIndex: index + 1 };
}

function isReadOnlyGhApi(args: readonly string[]): boolean {
  let index = 0;
  let hasEndpoint = false;
  while (index < args.length) {
    const arg = args[index] ?? "";
    if (arg === "--") {
      if (index + 1 < args.length) hasEndpoint = true;
      break;
    }
    if (arg.startsWith("--method=")) {
      if (arg.slice("--method=".length).toUpperCase() !== "GET") return false;
      index += 1;
    } else if (arg === "--method") {
      const method = args[index + 1] ?? "";
      if (method.toUpperCase() !== "GET") return false;
      index += 2;
    } else if (
      GH_API_MUTATING_LONG_FLAGS.has(arg) ||
      GH_API_MUTATING_LONG_PREFIXES.some((prefix) => arg.startsWith(prefix))
    ) {
      return false;
    } else if (GH_API_VALUE_FLAGS.has(arg)) {
      index += 2;
    } else if (arg.startsWith("--")) {
      index += 1;
    } else if (arg.startsWith("-") && arg.length > 1) {
      const checked = checkGhApiShortFlags(arg, args, index);
      if (!checked.ok) return false;
      index = checked.nextIndex;
    } else {
      hasEndpoint = true;
      index += 1;
    }
  }
  return hasEndpoint;
}

function isReadOnlyGhAction(group: string, rest: readonly string[]): boolean {
  const allowedActions = GH_READ_ONLY_ACTIONS[group];
  const action = rest[0];
  if (!allowedActions || !action || !allowedActions.has(action)) return false;
  const actionArgs = rest.slice(1);
  if (
    group === "auth" &&
    action === "status" &&
    hasShortOrLongFlag(actionArgs, "t", "--show-token")
  ) {
    return false;
  }
  return !hasShortOrLongFlag(actionArgs, "w", "--web");
}

/** Whether a `gh` CLI invocation is an allowlisted read-only query. */
export function isReadOnlyGh(args: readonly string[]): boolean {
  const group = args[0];
  if (!group) return false;
  const rest = args.slice(1);
  if (group === "--version") return rest.length === 0;
  if (group === "version") return rest.every((arg) => GH_VERSION_HELP_FLAGS.has(arg));
  if (group === "api") return isReadOnlyGhApi(rest);
  return isReadOnlyGhAction(group, rest);
}
