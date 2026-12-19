// Tree-sitter-bash WASM AST loader and walker for Atlas Code shell safety classification.
import { createRequire } from "node:module";
import { Language, type Node, Parser } from "web-tree-sitter";

export interface ShellAstAnalysis {
  segments: string[][];
  hasSyntaxError: boolean;
  hasForkBomb: boolean;
  hasSubshell: boolean;
  hasOutputRedirect: boolean;
  hasBackground: boolean;
  hasAssignmentOrDecl: boolean;
  hasFunctionDef: boolean;
  hasCompoundControl: boolean;
}

const SUBSHELL_NODE_TYPES = new Set(["subshell", "command_substitution", "process_substitution"]);
const CONTROL_NODE_TYPES = new Set([
  "for_statement",
  "c_style_for_statement",
  "while_statement",
  "until_statement",
  "if_statement",
  "case_statement",
  "select_statement",
]);
const SKIP_COMMAND_CHILDREN = new Set([
  "variable_assignment",
  "file_redirect",
  "heredoc_redirect",
  "herestring_redirect",
  "comment",
]);
const EXPANSION_MUTATE_OPS = new Set([":=", "="]);

let cachedParser: Parser | null = null;
let preloadPromise: Promise<boolean> | null = null;

/** Preloads the `web-tree-sitter` runtime and `tree-sitter-bash` WASM grammar once. */
export function preloadShellAstParser(): Promise<boolean> {
  if (cachedParser !== null) return Promise.resolve(true);
  if (preloadPromise !== null) return preloadPromise;
  preloadPromise = (async () => {
    try {
      const require = createRequire(import.meta.url);
      const wasmPath = require.resolve("tree-sitter-bash/tree-sitter-bash.wasm");
      await Parser.init();
      const language = await Language.load(wasmPath);
      const parser = new Parser();
      parser.setLanguage(language);
      cachedParser = parser;
      return true;
    } catch {
      preloadPromise = null;
      return false;
    }
  })();
  return preloadPromise;
}

/** Returns true once the `tree-sitter-bash` WASM parser has finished loading. */
export function isShellAstParserReady(): boolean {
  return cachedParser !== null;
}

/** Returns a mutating reason for AST-level constructs that cannot be verified as read-only. */
export function astMutatingReason(ast: ShellAstAnalysis, hasCommands: boolean): string | null {
  if (ast.hasSyntaxError) {
    return "Command has a syntax error or unclosed quote and cannot be verified as read-only.";
  }
  if (ast.hasSubshell) return "Command uses a subshell, command, or process substitution.";
  if (ast.hasOutputRedirect) return "Command uses output redirection (> or >>).";
  if (ast.hasBackground) return "Background shell operator (&) is treated as mutating.";
  if (ast.hasFunctionDef) return "Command defines a shell function.";
  if (ast.hasAssignmentOrDecl) return "Command mutates shell variables or environment state.";
  if (ast.hasCompoundControl) return "Command uses a shell control-flow statement.";
  if (!hasCommands) return "Standalone environment assignment is treated as mutating.";
  return null;
}

/** Parses and analyzes a shell command with `tree-sitter-bash`, or returns null before preload. */
export function analyzeShellAst(command: string): ShellAstAnalysis | null {
  if (cachedParser === null) return null;
  const tree = cachedParser.parse(command);
  if (tree === null) return null;
  try {
    const analysis: ShellAstAnalysis = {
      segments: [],
      hasSyntaxError: tree.rootNode.hasError,
      hasForkBomb: false,
      hasSubshell: false,
      hasOutputRedirect: false,
      hasBackground: false,
      hasAssignmentOrDecl: false,
      hasFunctionDef: false,
      hasCompoundControl: false,
    };
    inspectAstNode(tree.rootNode, analysis, false);
    return analysis;
  } finally {
    tree.delete();
  }
}

function unescapeWord(text: string): string {
  let out = "";
  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i] ?? "";
    if (ch === "\\" && i + 1 < text.length) {
      const next = text[i + 1] ?? "";
      if (next !== "\n") out += next;
      i += 1;
    } else {
      out += ch;
    }
  }
  return out;
}

function unescapeDoubleQuoted(text: string): string {
  let out = "";
  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i] ?? "";
    const next = text[i + 1] ?? "";
    if (
      ch === "\\" &&
      i + 1 < text.length &&
      (next === '"' || next === "\\" || next === "$" || next === "`" || next === "\n")
    ) {
      if (next !== "\n") out += next;
      i += 1;
    } else {
      out += ch;
    }
  }
  return out;
}

function unquoteNode(node: Node): string {
  const kind = node.type;
  if (kind === "command_name" || kind === "concatenation") {
    return node.children.map((c) => unquoteNode(c)).join("");
  }
  if (kind === "word") {
    return unescapeWord(node.text);
  }
  if (kind === "raw_string") {
    const txt = node.text;
    return txt.length >= 2 && txt.startsWith("'") && txt.endsWith("'") ? txt.slice(1, -1) : txt;
  }
  if (kind === "string") {
    return node.children
      .filter((c) => c.isNamed)
      .map((c) => (c.type === "string_content" ? unescapeDoubleQuoted(c.text) : c.text))
      .join("");
  }
  if (kind === "ansi_c_string") {
    const txt = node.text;
    return txt.length >= 3 && txt.startsWith("$'") && txt.endsWith("'") ? txt.slice(2, -1) : txt;
  }
  if (kind === "translated_string") {
    const txt = node.text;
    return txt.length >= 3 && txt.startsWith('$"') && txt.endsWith('"') ? txt.slice(2, -1) : txt;
  }
  return node.text;
}

function isSafeFileRedirect(node: Node): boolean {
  if (node.children.some((c) => c.type === "ERROR" || c.isMissing)) return false;
  const ops = node.children.filter((c) => !c.isNamed).map((c) => c.type);
  const dest = node.childForFieldName("destination");
  if (ops.length === 1 && ops[0] === "<") return true;
  if (ops.length === 1 && (ops[0] === ">&" || ops[0] === "<&")) {
    if (dest === null) return node.text.includes("&-");
    return dest.type === "number" || dest.text === "-";
  }
  return false;
}

function bodyCallsFunction(node: Node, funcName: string): boolean {
  if (node.type === "command") {
    const nameNode = node.childForFieldName("name");
    if (nameNode !== null && unquoteNode(nameNode) === funcName) return true;
  }
  return node.children.some((child) => bodyCallsFunction(child, funcName));
}

function extractCommandWords(node: Node): string[] {
  const words: string[] = [];
  for (const child of node.children) {
    if (!child.isNamed || SKIP_COMMAND_CHILDREN.has(child.type)) continue;
    words.push(unquoteNode(child));
  }
  return words;
}

function isMutatingStateNode(node: Node, insideCommand: boolean): boolean {
  const kind = node.type;
  if (kind === "declaration_command" || kind === "unset_command") return true;
  if (kind === "variable_assignment" && !insideCommand) return true;
  return (
    kind === "expansion" &&
    node.children.some((c) => !c.isNamed && EXPANSION_MUTATE_OPS.has(c.type))
  );
}

function inspectAstNode(node: Node, analysis: ShellAstAnalysis, insideCommand: boolean): void {
  const kind = node.type;
  if (kind === "ERROR" || node.isMissing) {
    analysis.hasSyntaxError = true;
  } else if (!node.isNamed) {
    if (kind === "&") analysis.hasBackground = true;
    return;
  }

  if (kind === "command") {
    const words = extractCommandWords(node);
    if (words.length > 0) analysis.segments.push(words);
  } else if (SUBSHELL_NODE_TYPES.has(kind)) {
    analysis.hasSubshell = true;
  } else if (kind === "file_redirect") {
    if (!isSafeFileRedirect(node)) analysis.hasOutputRedirect = true;
  } else if (kind === "function_definition") {
    analysis.hasFunctionDef = true;
    const nameNode = node.childForFieldName("name");
    const bodyNode = node.childForFieldName("body");
    if (nameNode !== null && bodyNode !== null) {
      const funcName = unquoteNode(nameNode);
      if (funcName.length > 0 && bodyCallsFunction(bodyNode, funcName)) {
        analysis.hasForkBomb = true;
      }
    }
  } else if (CONTROL_NODE_TYPES.has(kind)) {
    analysis.hasCompoundControl = true;
  } else if (isMutatingStateNode(node, insideCommand)) {
    analysis.hasAssignmentOrDecl = true;
  }

  const nextInsideCmd = insideCommand || kind === "command";
  for (const child of node.children) {
    inspectAstNode(child, analysis, nextInsideCmd && child.type === "variable_assignment");
  }
}
