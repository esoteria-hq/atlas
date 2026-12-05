// Lints a probe as `bun run lint` would the desktop file at its path, with no types.
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const DESKTOP = fileURLToPath(new URL("..", import.meta.url));
/**
 * The import rules read a file's module from disk, which `--stdin` lacks: on, a probe at a path no
 * file holds fails.
 */
const MODULE_GRAPH = [
  "import/named",
  "import/namespace",
  "import/export",
  "import/no-named-as-default",
  "import/no-named-as-default-member",
  "import/no-self-import",
];

export interface Finding {
  /** `plugin/rule`, or a built-in rule's own name (`no-restricted-imports`). */
  rule: string;
  line: number;
  /** The message, then the help that names the fix when there is one. */
  text: string;
}

interface Diagnostic {
  code: string;
  message: string;
  help?: string;
  labels?: { span: { line: number } }[];
}

/**
 * What `bun lint` says of `code` were it the file at `path` (under desktop/); `rules` as `--rule`
 * takes them.
 */
export function lintProbe(path: string, code: string, rules: string[] = []): Finding[] {
  const run = spawnSync(
    "bun",
    [
      "lint",
      "--no-script",
      "--no-type-aware",
      "--stdin",
      "--stdin-filename",
      path,
      "--format",
      "json",
      ...[...MODULE_GRAPH.map((rule) => `${rule}: off`), ...rules].flatMap((rule) => [
        "--rule",
        rule,
      ]),
    ],
    { cwd: DESKTOP, input: code, encoding: "utf8" },
  );
  if (run.error) throw run.error;
  if (!run.stdout.startsWith("{")) throw new Error(`bun lint said: ${run.stdout}${run.stderr}`);
  const report: unknown = JSON.parse(run.stdout);
  if (!isReport(report)) throw new Error(`bun lint said: ${run.stdout}${run.stderr}`);
  return report.diagnostics.map(({ code: id, message, help, labels }) => {
    const [, plugin, rule] = /^(.+)\((.+)\)$/.exec(id) ?? ["", "", id];
    return {
      rule: plugin === "eslint" ? rule : `${plugin}/${rule}`,
      line: labels?.[0]?.span.line ?? 0,
      text: help ? `${message} ${help}` : message,
    };
  });
}

function isReport(value: unknown): value is { diagnostics: Diagnostic[] } {
  return (
    typeof value === "object" &&
    value !== null &&
    "diagnostics" in value &&
    Array.isArray(value.diagnostics)
  );
}
