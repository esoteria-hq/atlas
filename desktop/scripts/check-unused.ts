#!/usr/bin/env bun
// Dead-code checks for desktop/src/: whole-tree orphan files (run by `desktop/scripts/checks.mjs`)
// and newly added unused exports on changed files (`--changed <base>`, called by
// `scripts/check_changes.py`).
import { execFileSync } from "node:child_process";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { dirname, join, relative, resolve } from "node:path";
import ts from "typescript";

const SKIP_DIRS = new Set(["node_modules", "out", "dist", ".vite", ".build", "native"]);
const ENTRYPOINTS = new Set([
  "src/main/index.ts",
  "src/preload/index.ts",
  "src/renderer/main.tsx",
  "src/canvas/main.tsx",
  "src/canvas/index.tsx",
]);
const PAGE_FILE = /^src\/renderer\/app\/[^/]+\/page\.ts$/;
const PRELOAD_EDGE = /^src\/preload\/edges\/.+\.ts$/;

function walkCode(dir: string, out: string[] = []): string[] {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    if (SKIP_DIRS.has(entry.name)) continue;
    const full = join(dir, entry.name);
    if (entry.isDirectory()) walkCode(full, out);
    else if (/\.(?:ts|tsx|mjs|js|cjs)$/.test(entry.name) && !entry.name.endsWith(".d.ts"))
      out.push(full);
  }
  return out;
}

function resolveImport(
  desktopRoot: string,
  fromFile: string,
  specifier: string,
  knownFiles: ReadonlySet<string>,
): string | null {
  let base: string;
  if (specifier.startsWith("@renderer/"))
    base = join(desktopRoot, "src/renderer", specifier.slice("@renderer/".length));
  else if (specifier.startsWith(".")) base = resolve(dirname(fromFile), specifier);
  else return null;
  const candidates = [
    base,
    `${base}.ts`,
    `${base}.tsx`,
    `${base}.mjs`,
    `${base}.js`,
    join(base, "index.ts"),
    join(base, "index.tsx"),
  ];
  for (const candidate of candidates) {
    if (knownFiles.has(candidate)) return candidate;
  }
  return null;
}

function scanSpecifiers(_file: string, source: string): string[] {
  if (!source.includes("import") && !source.includes("export")) return [];
  return ts.preProcessFile(source, true, true).importedFiles.map((entry) => entry.fileName);
}

function viteEntrypoints(desktopRoot: string): Set<string> {
  const entries = new Set<string>();
  const config = join(desktopRoot, "electron.vite.config.ts");
  if (!existsSync(config)) return entries;
  const text = readFileSync(config, "utf8");
  for (const match of text.matchAll(/["'](src\/[^"']+\.tsx?)["']/g)) {
    if (match[1]) entries.add(match[1]);
  }
  return entries;
}

interface ImportGraph {
  importedFiles: Set<string>;
  importedNames: Map<string, Set<string>>;
}

function buildImportedFiles(desktopRoot: string, allFiles: string[]): Set<string> {
  const knownFiles = new Set(allFiles);
  const importedFiles = new Set<string>();
  for (const file of allFiles) {
    const source = readFileSync(file, "utf8");
    for (const specifier of scanSpecifiers(file, source)) {
      const target = resolveImport(desktopRoot, file, specifier, knownFiles);
      if (target) importedFiles.add(target);
    }
  }
  return importedFiles;
}

function buildImportGraph(
  desktopRoot: string,
  allFiles: string[],
  wantedTargets?: ReadonlySet<string>,
): ImportGraph {
  const knownFiles = new Set(allFiles);
  const importedFiles = new Set<string>();
  const importedNames = new Map<string, Set<string>>();

  const mark = (target: string, name: string) => {
    importedFiles.add(target);
    let names = importedNames.get(target);
    if (!names) {
      names = new Set();
      importedNames.set(target, names);
    }
    names.add(name);
  };

  for (const file of allFiles) {
    const source = readFileSync(file, "utf8");
    if (wantedTargets) {
      let hitsTarget = false;
      for (const specifier of scanSpecifiers(file, source)) {
        const target = resolveImport(desktopRoot, file, specifier, knownFiles);
        if (target && wantedTargets.has(target)) {
          hitsTarget = true;
          break;
        }
      }
      if (!hitsTarget) continue;
    }
    const sf = ts.createSourceFile(file, source, ts.ScriptTarget.Latest, false);
    const visit = (node: ts.Node) => {
      markNodeImports(desktopRoot, file, node, knownFiles, mark);
      ts.forEachChild(node, visit);
    };
    visit(sf);
  }
  return { importedFiles, importedNames };
}

function markNodeImports(
  desktopRoot: string,
  file: string,
  node: ts.Node,
  knownFiles: ReadonlySet<string>,
  mark: (target: string, name: string) => void,
): void {
  if (ts.isImportDeclaration(node) && ts.isStringLiteral(node.moduleSpecifier)) {
    const target = resolveImport(desktopRoot, file, node.moduleSpecifier.text, knownFiles);
    if (!target) return;
    const clause = node.importClause;
    if (!clause) {
      mark(target, "*");
      return;
    }
    if (clause.name) mark(target, "default");
    const bindings = clause.namedBindings;
    if (!bindings) return;
    if (ts.isNamespaceImport(bindings)) {
      mark(target, "*");
      return;
    }
    for (const el of bindings.elements) mark(target, (el.propertyName ?? el.name).text);
    return;
  }
  if (
    ts.isExportDeclaration(node) &&
    node.moduleSpecifier &&
    ts.isStringLiteral(node.moduleSpecifier)
  ) {
    const target = resolveImport(desktopRoot, file, node.moduleSpecifier.text, knownFiles);
    if (!target) return;
    if (node.exportClause && ts.isNamedExports(node.exportClause)) {
      for (const el of node.exportClause.elements) mark(target, (el.propertyName ?? el.name).text);
      return;
    }
    mark(target, "*");
    return;
  }
  if (
    ts.isCallExpression(node) &&
    node.expression.kind === ts.SyntaxKind.ImportKeyword &&
    node.arguments[0] &&
    ts.isStringLiteral(node.arguments[0])
  ) {
    const target = resolveImport(desktopRoot, file, node.arguments[0].text, knownFiles);
    if (target) mark(target, "*");
  }
}

function hasModuleAugmentation(source: string, fileName: string): boolean {
  const sf = ts.createSourceFile(fileName, source, ts.ScriptTarget.Latest, true);
  return sf.statements.some((stmt) => ts.isModuleDeclaration(stmt));
}

function exportedSymbols(source: string, fileName: string): Map<string, number> {
  const sf = ts.createSourceFile(fileName, source, ts.ScriptTarget.Latest, true);
  const found = new Map<string, number>();
  const lineOf = (node: ts.Node) => sf.getLineAndCharacterOfPosition(node.getStart(sf)).line + 1;

  for (const stmt of sf.statements) {
    const mods = ts.canHaveModifiers(stmt) ? ts.getModifiers(stmt) : undefined;
    const isExport = mods?.some((m) => m.kind === ts.SyntaxKind.ExportKeyword) ?? false;
    const isDefault = mods?.some((m) => m.kind === ts.SyntaxKind.DefaultKeyword) ?? false;
    if (isDefault) {
      found.set("default", lineOf(stmt));
      continue;
    }
    if (!isExport) {
      if (
        ts.isExportDeclaration(stmt) &&
        stmt.exportClause &&
        ts.isNamedExports(stmt.exportClause)
      ) {
        for (const el of stmt.exportClause.elements) found.set(el.name.text, lineOf(el));
      }
      continue;
    }
    if (
      (ts.isFunctionDeclaration(stmt) ||
        ts.isClassDeclaration(stmt) ||
        ts.isInterfaceDeclaration(stmt) ||
        ts.isTypeAliasDeclaration(stmt) ||
        ts.isEnumDeclaration(stmt)) &&
      stmt.name
    ) {
      found.set(stmt.name.text, lineOf(stmt));
    } else if (ts.isVariableStatement(stmt)) {
      for (const decl of stmt.declarationList.declarations) {
        if (ts.isIdentifier(decl.name)) found.set(decl.name.text, lineOf(decl));
      }
    }
  }
  return found;
}

export function orphanFiles(desktopRoot: string): string[] {
  const allFiles = walkCode(desktopRoot);
  const importedFiles = buildImportedFiles(desktopRoot, allFiles);
  const entrypoints = new Set([...ENTRYPOINTS, ...viteEntrypoints(desktopRoot)]);
  const problems: string[] = [];

  for (const file of allFiles) {
    const rel = relative(desktopRoot, file).replace(/\\/g, "/");
    if (
      !rel.startsWith("src/") ||
      rel.startsWith("src/renderer/public/") ||
      rel === "src/contract/generated.ts" ||
      /\.test\.tsx?$/.test(rel) ||
      entrypoints.has(rel) ||
      PAGE_FILE.test(rel)
    )
      continue;
    if (importedFiles.has(file)) continue;
    if (hasModuleAugmentation(readFileSync(file, "utf8"), file)) continue;
    problems.push(`desktop/${rel}:1: file is not imported anywhere: wire it in or delete it`);
  }
  return problems.sort();
}

export function unusedAddedExports(
  desktopRoot: string,
  changedRelPaths: string[],
  oldText: (rel: string) => string,
): string[] {
  const targets = changedRelPaths
    .map((rel) => rel.replace(/^desktop\//, ""))
    .filter(
      (rel) =>
        rel.startsWith("src/") &&
        /\.(?:ts|tsx)$/.test(rel) &&
        !/\.test\.tsx?$/.test(rel) &&
        rel !== "src/contract/generated.ts" &&
        !PAGE_FILE.test(rel) &&
        !PRELOAD_EDGE.test(rel) &&
        existsSync(join(desktopRoot, rel)),
    )
    .sort();
  if (!targets.length) return [];

  const allFiles = walkCode(desktopRoot);
  const wantedTargets = new Set(targets.map((rel) => join(desktopRoot, rel)));
  const { importedNames } = buildImportGraph(desktopRoot, allFiles, wantedTargets);
  const problems: string[] = [];

  for (const rel of targets) {
    const file = join(desktopRoot, rel);
    const used = importedNames.get(file) ?? new Set<string>();
    if (used.has("*")) continue;
    const now = exportedSymbols(readFileSync(file, "utf8"), file);
    const was = exportedSymbols(oldText(`desktop/${rel}`), file);
    for (const [name, line] of now) {
      if (was.has(name) || used.has(name)) continue;
      problems.push(
        `desktop/${rel}:${line}: export \`${name}\` is not imported anywhere: ` +
          "import it, drop `export`, or delete it",
      );
    }
  }
  return problems;
}

function main(): void {
  const desktopRoot = resolve(import.meta.dirname, "..");
  const args = process.argv.slice(2);
  const changedIndex = args.indexOf("--changed");
  if (changedIndex !== -1) {
    const base = args[changedIndex + 1];
    if (!base) {
      console.error("check-unused: --changed requires a base commit");
      process.exit(2);
    }
    const repoRoot = resolve(desktopRoot, "..");
    const git = (gitArgs: string[]) =>
      execFileSync("git", gitArgs, { cwd: repoRoot, encoding: "utf8" });
    const changed = [
      ...new Set([
        ...git(["diff", "--name-only", "--no-renames", base]).split("\n"),
        ...git(["ls-files", "--others", "--exclude-standard"]).split("\n"),
      ]),
    ].filter(Boolean);
    const oldText = (rel: string) => {
      try {
        return git(["show", `${base}:${rel}`]);
      } catch {
        return "";
      }
    };
    const found = unusedAddedExports(desktopRoot, changed, oldText);
    for (const problem of found) console.log(problem);
    if (found.length) process.exit(1);
    return;
  }

  const found = orphanFiles(desktopRoot);
  for (const problem of found) console.log(problem);
  if (found.length) {
    console.log(`check-unused: ${found.length} orphan file(s).`);
    process.exit(1);
  }
  console.log("check-unused: every desktop/src file is imported");
}

if (import.meta.main) main();
