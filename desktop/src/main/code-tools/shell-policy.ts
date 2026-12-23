// Deterministic tree-sitter-bash AST + POSIX lexer fallback shell safety classifier for Atlas Code.
import { basename } from "node:path/posix";
import type { CodeShellSafety } from "../../contract/generated";
import {
  analyzeShellAst,
  astMutatingReason,
  isShellAstParserReady,
  preloadShellAstParser,
  type ShellAstAnalysis,
} from "./shell-ast";

export { isShellAstParserReady, preloadShellAstParser };

export interface ShellClassification {
  safety: CodeShellSafety;
  reason: string;
  commands: string[];
}

interface ParsedSegment {
  words: string[];
  hasOutputRedirect: boolean;
  hasSubshell: boolean;
  subshellCommands: string[];
}

interface LexResult {
  segments: ParsedSegment[];
  hasBackground: boolean;
  hasSyntaxError: boolean;
}

const ENV_ASSIGNMENT = /^[A-Za-z_][A-Za-z0-9_]*=/;
const FD_PREFIX = /^\d+$/;
const FORK_BOMB_RE = /:\s*\(\s*\)\s*\{/;
const AWK_SYSTEM_RE = /\bsystem\s*\(/;

const PRIVILEGE_COMMANDS = new Set(["sudo", "su", "doas", "pkexec"]);
const HTTP_CLIENT_COMMANDS = new Set(["curl", "wget"]);
const SYSTEM_POWER_COMMANDS = new Set(["shutdown", "reboot", "halt", "poweroff"]);
const COMMAND_WRAPPERS = new Set(["env", "command", "builtin", "nohup", "nice", "time"]);
const DYNAMIC_EXEC_COMMANDS = new Set(
  "eval exec source . xargs tee sh bash zsh dash fish node bun perl ruby".split(" "),
);
const SIMPLE_READ_ONLY = new Set(
  "grep egrep fgrep ls cat head tail wc pwd echo which stat file cut tr basename dirname realpath readlink uname whoami id true false diff nl tree".split(
    " ",
  ),
);
const GIT_READ_ONLY_SUBCOMMANDS = new Set(
  "status diff log show rev-parse ls-files ls-tree blame describe shortlog".split(" "),
);
const GIT_GLOBAL_VALUE_FLAGS = new Set(["-C", "--git-dir", "--work-tree", "--namespace"]);
const GIT_GLOBAL_BOOL_FLAGS = new Set(["--no-pager", "-P", "--paginate", "-p", "--bare"]);
const GIT_BRANCH_MUTATING_FLAGS = new Set(
  "-d -D --delete -m -M --move -c -C --copy -f -F --force -u --set-upstream-to --unset-upstream --edit-description".split(
    " ",
  ),
);
const FIND_MUTATING_FLAGS = new Set(
  "-exec -execdir -ok -okdir -delete -fls -fprint -fprint0 -fprintf".split(" "),
);
const GH_READ_ONLY_ACTIONS: Record<string, ReadonlySet<string>> = {
  auth: new Set(["status"]),
  pr: new Set(["view", "list", "status", "diff", "checks"]),
  issue: new Set(["view", "list", "status"]),
  repo: new Set(["view", "list"]),
  run: new Set(["list", "view"]),
};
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
const DANGEROUS_RM_TARGETS = new Set(
  "/ /* ~ ~/ ~/* $HOME ${HOME} $HOME/ ${HOME}/ .. /etc /usr /bin /sbin /System".split(" "),
);
const PYTEST_READ_ONLY_FLAGS = new Set(["--collect-only", "--co", "--version", "--help"]);

/** Classifies a POSIX shell command string as `read_only`, `mutating`, or `forbidden`. */
export function classifyShellCommand(command: string): ShellClassification {
  const trimmed = command.trim();
  if (trimmed.length === 0) {
    return { safety: "mutating", reason: "Empty command.", commands: [] };
  }
  if (FORK_BOMB_RE.test(trimmed)) {
    return { safety: "forbidden", reason: "Shell fork bomb pattern is forbidden.", commands: [] };
  }

  const ast = analyzeShellAst(trimmed);
  if (ast !== null) {
    return classifyFromAst(ast);
  }

  const lexed = lexShell(trimmed);
  const commands: string[] = [];
  let hasNonReadOnly = lexed.hasBackground || lexed.hasSyntaxError;
  let mutatingReason = lexed.hasSyntaxError
    ? "Command contains unterminated quotes or subshells."
    : lexed.hasBackground
      ? "Background shell operator (&) is treated as mutating."
      : "";

  for (const segment of lexed.segments) {
    for (const sub of segment.subshellCommands) {
      const inner = classifyShellCommand(sub);
      if (inner.safety === "forbidden") {
        return {
          safety: "forbidden",
          reason: `Forbidden command inside subshell: ${inner.reason}`,
          commands: [...commands, ...inner.commands],
        };
      }
    }

    const stripped = stripEnvAndWrappers(segment.words);
    if (stripped.length === 0) {
      if (segment.words.length > 0) {
        hasNonReadOnly = true;
        mutatingReason ||= "Standalone environment assignment is treated as mutating.";
      }
      continue;
    }

    const rawCmd = stripped[0] ?? "";
    const cmd = normalizeCommandName(rawCmd);
    const args = stripped.slice(1);
    commands.push(cmd);

    const forbidden = checkForbidden(cmd, args);
    if (forbidden !== null) {
      return { safety: "forbidden", reason: forbidden, commands };
    }

    if (segment.hasSubshell) {
      hasNonReadOnly = true;
      mutatingReason ||= "Command uses shell substitution ($() or backticks).";
      continue;
    }

    if (segment.hasOutputRedirect) {
      hasNonReadOnly = true;
      mutatingReason ||= "Command uses output redirection (> or >>).";
      continue;
    }

    if (!isReadOnlyCommand(cmd, args)) {
      hasNonReadOnly = true;
      mutatingReason ||= `Command "${cmd}" is not in the read-only allowlist.`;
    }
  }

  if (commands.length === 0) {
    return {
      safety: "mutating",
      reason: mutatingReason || "No executable command found.",
      commands,
    };
  }

  if (hasNonReadOnly) {
    return { safety: "mutating", reason: mutatingReason, commands };
  }

  return {
    safety: "read_only",
    reason: `All commands (${commands.join(", ")}) are allowlisted read-only operations.`,
    commands,
  };
}

function classifyFromAst(ast: ShellAstAnalysis): ShellClassification {
  const cleanedSegments: string[][] = [];
  for (const raw of ast.segments) {
    const stripped = stripEnvAndWrappers(raw);
    if (stripped.length > 0) cleanedSegments.push(stripped);
  }
  const commands = cleanedSegments.map((seg) => normalizeCommandName(seg[0] ?? ""));

  if (ast.hasForkBomb) {
    return { safety: "forbidden", reason: "Shell fork bomb pattern is forbidden.", commands };
  }
  for (const seg of cleanedSegments) {
    const cmd = normalizeCommandName(seg[0] ?? "");
    const forbidden = checkForbidden(cmd, seg.slice(1));
    if (forbidden !== null) {
      return { safety: "forbidden", reason: forbidden, commands };
    }
  }

  const mutatingReason = astMutatingReason(ast, cleanedSegments.length > 0);
  if (mutatingReason !== null) {
    return { safety: "mutating", reason: mutatingReason, commands };
  }

  for (const seg of cleanedSegments) {
    const cmd = normalizeCommandName(seg[0] ?? "");
    if (!isReadOnlyCommand(cmd, seg.slice(1))) {
      return {
        safety: "mutating",
        reason: `Command "${cmd}" is not in the read-only allowlist.`,
        commands,
      };
    }
  }

  return {
    safety: "read_only",
    reason: `All commands (${commands.join(", ")}) are allowlisted read-only operations.`,
    commands,
  };
}

function normalizeCommandName(raw: string): string {
  const base = basename(raw.replaceAll("\\", "/"));
  return base;
}

function stripEnvAndWrappers(words: readonly string[]): string[] {
  let index = 0;
  while (index < words.length) {
    const word = words[index] ?? "";
    if (ENV_ASSIGNMENT.test(word)) {
      index += 1;
      continue;
    }
    const base = normalizeCommandName(word);
    if (COMMAND_WRAPPERS.has(base)) {
      index += 1;
      // Skip short flags on wrappers like `env -i` or `command -p`.
      while (index < words.length) {
        const next = words[index] ?? "";
        if (next === "--") {
          index += 1;
          break;
        }
        if (next.startsWith("-") && next.length > 1) {
          index += 1;
          continue;
        }
        break;
      }
      continue;
    }
    break;
  }
  return words.slice(index);
}

function checkForbidden(cmd: string, args: readonly string[]): string | null {
  if (PRIVILEGE_COMMANDS.has(cmd)) {
    return `Privilege escalation command "${cmd}" is forbidden.`;
  }
  if (HTTP_CLIENT_COMMANDS.has(cmd)) {
    return `Raw HTTP command "${cmd}" is forbidden; use WebFetch or WebSearch instead.`;
  }
  if (SYSTEM_POWER_COMMANDS.has(cmd) || cmd.startsWith("mkfs")) {
    return `System administration command "${cmd}" is forbidden.`;
  }
  if (cmd === "dd" && args.some((arg) => arg.startsWith("of=/dev/"))) {
    return "Writing directly to a block device with dd is forbidden.";
  }
  if (cmd === "rm" && isCatastrophicRm(args)) {
    return "Recursive rm targeting root or home directory is forbidden.";
  }
  if ((cmd === "chmod" || cmd === "chown") && isRecursiveRootPermChange(args)) {
    return `Recursive ${cmd} on root / is forbidden.`;
  }
  return null;
}

function isRecursiveRootPermChange(args: readonly string[]): boolean {
  const recursive = args.some(
    (a) =>
      a === "-R" ||
      a === "--recursive" ||
      (a.startsWith("-") && !a.startsWith("--") && a.includes("R")),
  );
  return recursive && args.some((a) => a === "/" || a === "/*");
}

function isCatastrophicRm(args: readonly string[]): boolean {
  let recursive = false;
  let force = false;
  let afterDoubleDash = false;
  const targets: string[] = [];

  for (const arg of args) {
    if (!afterDoubleDash && arg === "--") {
      afterDoubleDash = true;
      continue;
    }
    if (!afterDoubleDash && arg === "--no-preserve-root") {
      return true;
    }
    if (!afterDoubleDash && arg.startsWith("--")) {
      if (arg === "--recursive") recursive = true;
      if (arg === "--force") force = true;
      continue;
    }
    if (!afterDoubleDash && arg.startsWith("-") && arg.length > 1) {
      for (const flag of arg.slice(1)) {
        if (flag === "r" || flag === "R") recursive = true;
        if (flag === "f") force = true;
      }
      continue;
    }
    targets.push(arg);
  }

  if (!recursive || !force) return false;
  return targets.some((target) => {
    const cleaned = target.replace(/\/+/g, "/");
    return DANGEROUS_RM_TARGETS.has(cleaned);
  });
}

function isReadOnlyCommand(cmd: string, args: readonly string[]): boolean {
  if (DYNAMIC_EXEC_COMMANDS.has(cmd)) return false;
  if (SIMPLE_READ_ONLY.has(cmd)) return true;
  switch (cmd) {
    case "git":
      return isReadOnlyGit(args);
    case "gh":
      return isReadOnlyGh(args);
    case "rg":
      return !args.some((arg) => arg === "--pre" || arg.startsWith("--pre="));
    case "sort":
      return isReadOnlySort(args);
    case "sed":
      return isReadOnlySed(args);
    case "awk":
      return isReadOnlyAwk(args);
    case "uniq":
      return args.filter((arg) => !arg.startsWith("-")).length <= 1;
    case "find":
      return !args.some((arg) => FIND_MUTATING_FLAGS.has(arg));
    case "pytest":
      return args.some((arg) => PYTEST_READ_ONLY_FLAGS.has(arg));
    case "python":
    case "python3":
      return isReadOnlyPython(args);
    default:
      return false;
  }
}

function isReadOnlySort(args: readonly string[]): boolean {
  for (const arg of args) {
    if (arg === "--") break;
    if (arg === "-o" || arg === "--output" || arg.startsWith("--output=") || arg.startsWith("-o")) {
      return false;
    }
    if (arg.startsWith("-") && !arg.startsWith("--") && arg.slice(1).includes("o")) {
      return false;
    }
  }
  return true;
}

function isReadOnlySed(args: readonly string[]): boolean {
  for (const arg of args) {
    if (arg === "--") break;
    if (arg === "--in-place" || arg.startsWith("--in-place=")) {
      return false;
    }
    if (
      arg.startsWith("-") &&
      !arg.startsWith("--") &&
      arg.length > 1 &&
      arg.slice(1).includes("i")
    ) {
      return false;
    }
  }
  return true;
}

function isReadOnlyAwk(args: readonly string[]): boolean {
  for (const arg of args) {
    if (AWK_SYSTEM_RE.test(arg) || arg.includes(">") || arg.includes("|")) {
      return false;
    }
    if (
      arg === "-i" ||
      arg === "-l" ||
      arg.startsWith("-i") ||
      arg.startsWith("--include") ||
      arg.startsWith("--load")
    ) {
      return false;
    }
  }
  return true;
}

function isReadOnlyGit(args: readonly string[]): boolean {
  let index = 0;
  while (index < args.length) {
    const arg = args[index] ?? "";
    if (!arg.startsWith("-")) break;
    if (GIT_GLOBAL_BOOL_FLAGS.has(arg)) {
      index += 1;
      continue;
    }
    if (GIT_GLOBAL_VALUE_FLAGS.has(arg)) {
      index += 2;
      continue;
    }
    if (arg.startsWith("--git-dir=") || arg.startsWith("--work-tree=")) {
      index += 1;
      continue;
    }
    // Reject `-c` and unknown global flags because git config overrides can execute hooks/helpers.
    return false;
  }

  const sub = args[index];
  if (!sub) return false;
  const subArgs = args.slice(index + 1);

  if (GIT_READ_ONLY_SUBCOMMANDS.has(sub)) {
    return !subArgs.some(
      (arg) =>
        arg === "-o" || arg === "--output" || arg.startsWith("--output=") || arg === "--ext-diff",
    );
  }

  if (sub === "branch") {
    for (const arg of subArgs) {
      if (GIT_BRANCH_MUTATING_FLAGS.has(arg)) return false;
      if (arg.startsWith("--set-upstream-to=") || arg.startsWith("--delete=")) return false;
      // Positional branch name creates a branch unless `--list` is explicitly passed.
      if (!arg.startsWith("-") && !subArgs.includes("--list") && !subArgs.includes("-l")) {
        return false;
      }
    }
    return true;
  }

  if (sub === "remote") {
    return isReadOnlyGitRemote(subArgs);
  }

  return false;
}

function isReadOnlyGitRemote(args: readonly string[]): boolean {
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

function isReadOnlyGh(args: readonly string[]): boolean {
  const group = args[0];
  if (!group) return false;
  const rest = args.slice(1);
  if (group === "api") return isReadOnlyGhApi(rest);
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
  if (hasShortOrLongFlag(actionArgs, "w", "--web")) return false;
  return true;
}

function isReadOnlyPython(args: readonly string[]): boolean {
  if (args.length === 1 && (args[0] === "--version" || args[0] === "-V")) return true;
  if (args.length < 2 || args[0] !== "-m") return false;
  if (args[1] === "py_compile") return true;
  if (args[1] === "pytest") {
    const rest = args.slice(2);
    return (
      rest.includes("--collect-only") ||
      rest.includes("--co") ||
      rest.includes("--version") ||
      rest.includes("--help")
    );
  }
  return false;
}

function lexShell(input: string): LexResult {
  const segments: ParsedSegment[] = [];
  let current: ParsedSegment = emptySegment();
  let word = "";
  let inWord = false;
  let hasBackground = false;
  let hasSyntaxError = false;
  let skipNextWordAsRedirectTarget = false;

  const pushWord = () => {
    if (!inWord) return;
    if (skipNextWordAsRedirectTarget) {
      skipNextWordAsRedirectTarget = false;
    } else {
      current.words.push(word);
    }
    word = "";
    inWord = false;
  };

  const pushSegment = () => {
    pushWord();
    skipNextWordAsRedirectTarget = false;
    if (
      current.words.length > 0 ||
      current.hasOutputRedirect ||
      current.hasSubshell ||
      current.subshellCommands.length > 0
    ) {
      segments.push(current);
      current = emptySegment();
    }
  };

  let i = 0;
  while (i < input.length) {
    const ch = input[i] ?? "";

    // Whitespace ends current word.
    if (ch === " " || ch === "\t" || ch === "\r") {
      pushWord();
      i += 1;
      continue;
    }

    // Comment starts at unquoted word boundary.
    if (ch === "#" && !inWord) {
      while (i < input.length && input[i] !== "\n") i += 1;
      continue;
    }

    // Line break or semicolon separates commands.
    if (ch === "\n" || ch === ";") {
      pushSegment();
      i += 1;
      continue;
    }

    // Subshell grouping parens outside quotes.
    if (ch === "(" || ch === ")") {
      pushSegment();
      current.hasSubshell = true;
      i += 1;
      continue;
    }

    // Pipeline or logical OR.
    if (ch === "|") {
      pushSegment();
      if (input[i + 1] === "|" || input[i + 1] === "&") {
        i += 2;
      } else {
        i += 1;
      }
      continue;
    }

    // Logical AND, redirect &>, or background &.
    if (ch === "&") {
      if (input[i + 1] === "&") {
        pushSegment();
        i += 2;
        continue;
      }
      if (input[i + 1] === ">") {
        pushWord();
        current.hasOutputRedirect = true;
        i += input[i + 2] === ">" ? 3 : 2;
        skipNextWordAsRedirectTarget = true;
        continue;
      }
      pushSegment();
      hasBackground = true;
      i += 1;
      continue;
    }

    // Process substitution `<(...)` and `>(...)` outside quotes.
    if ((ch === "<" || ch === ">") && input[i + 1] === "(") {
      pushWord();
      const parsed = readDollarSubshell(input, i + 2);
      current.hasSubshell = true;
      current.subshellCommands.push(parsed.inner);
      if (!parsed.closed) hasSyntaxError = true;
      current.words.push(`${ch}(${parsed.inner})`);
      i = parsed.nextIndex;
      continue;
    }

    // Output redirections: `>`, `>>`, `>|`, `2>`, `1>>`, `2>&1`.
    if (ch === ">") {
      // Discard a leading numeric fd word (e.g. `2` in `2>err.txt` or `2>&1`).
      if (inWord && FD_PREFIX.test(word)) {
        word = "";
        inWord = false;
      } else {
        pushWord();
      }
      if (input[i + 1] === "&") {
        // File descriptor duplication like `2>&1` does not write a file.
        i += 2;
        while (i < input.length && /\d|-/.test(input[i] ?? "")) i += 1;
        continue;
      }
      current.hasOutputRedirect = true;
      if (input[i + 1] === ">" || input[i + 1] === "|") {
        i += 2;
      } else {
        i += 1;
      }
      skipNextWordAsRedirectTarget = true;
      continue;
    }

    // Input redirections: `<`, `<<`, `<<<`, `<>`.
    if (ch === "<") {
      if (inWord && FD_PREFIX.test(word)) {
        word = "";
        inWord = false;
      } else {
        pushWord();
      }
      if (input[i + 1] === ">") {
        current.hasOutputRedirect = true;
        i += 2;
        skipNextWordAsRedirectTarget = true;
        continue;
      }
      if (input[i + 1] === "<" && input[i + 2] === "<") {
        i += 3;
      } else if (input[i + 1] === "<") {
        i += 2;
      } else {
        i += 1;
      }
      skipNextWordAsRedirectTarget = true;
      continue;
    }

    // Single-quoted literal string.
    if (ch === "'") {
      inWord = true;
      i += 1;
      let closed = false;
      while (i < input.length) {
        if (input[i] === "'") {
          closed = true;
          i += 1;
          break;
        }
        word += input[i] ?? "";
        i += 1;
      }
      if (!closed) hasSyntaxError = true;
      continue;
    }

    // Double-quoted string (detects nested `$(...)` and backticks).
    if (ch === '"') {
      inWord = true;
      const dq = readDoubleQuoted(input, i + 1);
      word += dq.text;
      if (dq.subshells.length > 0) {
        current.hasSubshell = true;
        current.subshellCommands.push(...dq.subshells);
      }
      if (!dq.closed || dq.hasSyntaxError) hasSyntaxError = true;
      i = dq.nextIndex;
      continue;
    }

    // Command substitution `$(...)` outside quotes.
    if (ch === "$" && input[i + 1] === "(") {
      inWord = true;
      const parsed = readDollarSubshell(input, i + 2);
      current.hasSubshell = true;
      current.subshellCommands.push(parsed.inner);
      if (!parsed.closed) hasSyntaxError = true;
      word += `$(${parsed.inner})`;
      i = parsed.nextIndex;
      continue;
    }

    // Backtick substitution outside quotes.
    if (ch === "`") {
      inWord = true;
      const parsed = readBacktickSubshell(input, i + 1);
      current.hasSubshell = true;
      current.subshellCommands.push(parsed.inner);
      if (!parsed.closed) hasSyntaxError = true;
      word += `\`${parsed.inner}\``;
      i = parsed.nextIndex;
      continue;
    }

    // Backslash escape outside quotes.
    if (ch === "\\" && i + 1 < input.length) {
      inWord = true;
      word += input[i + 1] ?? "";
      i += 2;
      continue;
    }

    inWord = true;
    word += ch;
    i += 1;
  }

  pushSegment();
  return { segments, hasBackground, hasSyntaxError };
}

function emptySegment(): ParsedSegment {
  return { words: [], hasOutputRedirect: false, hasSubshell: false, subshellCommands: [] };
}

function readDoubleQuoted(
  input: string,
  start: number,
): {
  text: string;
  subshells: string[];
  nextIndex: number;
  closed: boolean;
  hasSyntaxError: boolean;
} {
  let i = start;
  let text = "";
  const subshells: string[] = [];
  let hasSyntaxError = false;
  while (i < input.length) {
    const inner = input[i] ?? "";
    if (inner === '"') {
      return { text, subshells, nextIndex: i + 1, closed: true, hasSyntaxError };
    }
    if (inner === "\\" && i + 1 < input.length) {
      text += input[i + 1] ?? "";
      i += 2;
      continue;
    }
    if (inner === "$" && input[i + 1] === "(") {
      const parsed = readDollarSubshell(input, i + 2);
      subshells.push(parsed.inner);
      if (!parsed.closed) hasSyntaxError = true;
      text += `$(${parsed.inner})`;
      i = parsed.nextIndex;
      continue;
    }
    if (inner === "`") {
      const parsed = readBacktickSubshell(input, i + 1);
      subshells.push(parsed.inner);
      if (!parsed.closed) hasSyntaxError = true;
      text += `\`${parsed.inner}\``;
      i = parsed.nextIndex;
      continue;
    }
    text += inner;
    i += 1;
  }
  return { text, subshells, nextIndex: input.length, closed: false, hasSyntaxError };
}

function readDollarSubshell(
  input: string,
  start: number,
): { inner: string; nextIndex: number; closed: boolean } {
  let depth = 1;
  let i = start;
  let inSingle = false;
  let inDouble = false;
  while (i < input.length && depth > 0) {
    const ch = input[i] ?? "";
    if (inSingle) {
      if (ch === "'") inSingle = false;
      i += 1;
      continue;
    }
    if (ch === "\\" && i + 1 < input.length) {
      i += 2;
      continue;
    }
    if (inDouble) {
      if (ch === '"') inDouble = false;
      i += 1;
      continue;
    }
    if (ch === "'") {
      inSingle = true;
    } else if (ch === '"') {
      inDouble = true;
    } else if (ch === "(") {
      depth += 1;
    } else if (ch === ")") {
      depth -= 1;
      if (depth === 0) {
        return { inner: input.slice(start, i), nextIndex: i + 1, closed: true };
      }
    }
    i += 1;
  }
  return { inner: input.slice(start), nextIndex: input.length, closed: false };
}

function readBacktickSubshell(
  input: string,
  start: number,
): { inner: string; nextIndex: number; closed: boolean } {
  let i = start;
  let inner = "";
  while (i < input.length) {
    const ch = input[i] ?? "";
    if (ch === "\\" && i + 1 < input.length) {
      inner += input[i + 1] ?? "";
      i += 2;
      continue;
    }
    if (ch === "`") {
      return { inner, nextIndex: i + 1, closed: true };
    }
    inner += ch;
    i += 1;
  }
  return { inner, nextIndex: input.length, closed: false };
}
