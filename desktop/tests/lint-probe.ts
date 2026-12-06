// Lints a probe as `bun run lint` would the desktop file at its path (desktop/.oxlintrc.json), with
// no types: the shape rules read none, and a typed lint takes seconds to start.
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const DESKTOP = fileURLToPath(new URL("..", import.meta.url));
/** The import rules that read a file's module from disk, which `--stdin` has none of: with one
 * on, a probe at a path no file holds fails to lint. None of them is a shape rule. */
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
  /** What the user reads: the message, then the help that names the fix when there is one. */
  text: string;
}

interface Diagnostic {
  code: string;
  message: string;
  help?: string;
  labels?: { span: { line: number } }[];
}

/** What `bun lint` says of `code` were it the file at `path` (under desktop/); `rules` sets rules
 * as `--rule` does, as in `page-effects/no-new-effect: [error, {counts: "x.json"}]`. */
export function lintProbe(path: string, code: string, rules: string[] = []): Finding[] {
  const run = spawnSync(
    "bun",
    [
      "lint",
      // The lint script runs more than the linter; this asks for the linter alone.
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

/** The shape rules: the config's own plugins, and the built-in restricted ones it sets. */
const OURS =
  /^((set-aside|effect-reads|page-effects|memos|ui-looks|edges|locales|hidden-consoles|tests|query-reads|react-you-might-not-need-an-effect)\/|no-restricted-(globals|properties|imports|syntax)$)/;

/** What the shape rules say of `code` were it the renderer's file at `path`. */
export function said(path: string, code: string): string[] {
  return lintProbe(path, code)
    .filter((finding) => OURS.test(finding.rule))
    .map((finding) => `${finding.rule}: ${finding.text}`);
}
