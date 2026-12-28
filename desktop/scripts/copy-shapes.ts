// The page copy's shapes (api/page-copy.ts): for every kept read, a digest of the type its read
// returns, written out in full (each field, its type, the fields of that, down to the bottom), under
// its key's fixed start. The copy keeps a read only while its shape here is the one it was written
// with, so an app update drops the reads whose shape it changed and keeps every other.
//   bun scripts/copy-shapes.ts           writes src/renderer/api/copy-shapes.json
//   bun scripts/copy-shapes.ts --check   (desktop-static) fails when the file isn't this code's
/* global console, process */
import { createHash } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import ts from "typescript";

const DESKTOP = join(import.meta.dirname, "..");
const OUT = join(DESKTOP, "src/renderer/api/copy-shapes.json");

const KEPT_CANDIDATE = /\b(?:kept|followed|queryFn|queryOptions|useQuery|useSuspenseQuery)\b/;

function program(): ts.Program {
  const config = ts.getParsedCommandLineOfConfigFile(
    join(DESKTOP, "tsconfig.web.json"),
    {},
    { ...ts.sys, onUnRecoverableConfigFileDiagnostic: () => undefined },
  );
  if (!config) throw new Error("tsconfig.web.json didn't parse");
  // Only pass files that could hold a kept read as roots; TypeScript still resolves every file
  // they import so return types stay exact while skipping unrelated UI components.
  const roots = config.fileNames.filter(
    (file) =>
      file.includes("/src/renderer/") &&
      !file.endsWith(".d.ts") &&
      KEPT_CANDIDATE.test(readFileSync(file, "utf8")),
  );
  return ts.createProgram(roots.length ? roots : config.fileNames, {
    ...config.options,
    composite: false,
    noEmit: true,
  });
}

function mayBeKeptRead(node: ts.ObjectLiteralExpression): boolean {
  if (node.parent && ts.isJsxExpression(node.parent)) return false;
  let hasSpread = false;
  let hasMeta = false;
  let hasQueryFn = false;
  for (const prop of node.properties) {
    if (ts.isSpreadAssignment(prop)) {
      hasSpread = true;
      continue;
    }
    const name = prop.name;
    if (name && (ts.isIdentifier(name) || ts.isStringLiteral(name))) {
      if (name.text === "meta") hasMeta = true;
      else if (name.text === "queryFn") hasQueryFn = true;
    }
  }
  if (hasMeta && hasQueryFn) return true;
  if (!hasSpread) return false;
  // A spread-built kept read either writes meta/queryFn beside the spread or is passed to a
  // query hook/helper or returned as query options, never nested inside a plain style/props map.
  const parent = node.parent;
  return (
    hasMeta ||
    hasQueryFn ||
    (parent !== undefined &&
      (ts.isCallExpression(parent) ||
        ts.isReturnStatement(parent) ||
        ts.isArrowFunction(parent) ||
        ts.isVariableDeclaration(parent)))
  );
}

/** `type` written out in full: the same text for the same shape, whatever its names. */
function shapeWriter(checker: ts.TypeChecker) {
  const fromLib = (type: ts.Type) =>
    (type.getSymbol()?.getDeclarations() ?? []).some((declaration) =>
      /node_modules\/typescript\/lib\//.test(declaration.getSourceFile().fileName),
    );
  const write = (type: ts.Type, open: Map<ts.Type, number>): string => {
    if (open.has(type)) return `#${open.get(type)}`;
    if (type.isUnion())
      return type.types
        .map((member) => write(member, open))
        .sort()
        .join("|");
    if (type.isIntersection())
      return type.types
        .map((member) => write(member, open))
        .sort()
        .join("&");
    if (!(type.flags & ts.TypeFlags.Object)) return checker.typeToString(type);
    if (checker.isArrayType(type) || checker.isTupleType(type)) {
      const items = checker.getTypeArguments(type as ts.TypeReference);
      const inner = new Map(open).set(type, open.size);
      const written = items.map((item) => write(item, inner)).join(",");
      return checker.isArrayType(type) ? `${written}[]` : `[${written}]`;
    }
    // Date, Map, Uint8Array: the platform's, whole.
    if (fromLib(type)) return checker.typeToString(type);
    if (type.getCallSignatures().length) return "fn";
    const inner = new Map(open).set(type, open.size);
    const fields = checker
      .getPropertiesOfType(type)
      .map((property) => {
        const optional = property.flags & ts.SymbolFlags.Optional ? "?" : "";
        const declared = property.valueDeclaration ?? property.declarations?.[0];
        const of = declared
          ? checker.getTypeOfSymbolAtLocation(property, declared)
          : checker.getTypeOfSymbol(property);
        return `${property.name}${optional}:${write(of, inner)}`;
      })
      .sort();
    const index = checker
      .getIndexInfosOfType(type)
      .map((info) => `[${checker.typeToString(info.keyType)}]:${write(info.type, inner)}`);
    return `{${[...index, ...fields].join(";")}}`;
  };
  return (type: ts.Type) => write(type, new Map());
}

/** The fixed words a query key starts with, `people/named` for `[...PEOPLE_KEY, "named", asked]`:
 * written in the key's array, or the words of a constant spread into it or given as it. */
function keyStart(checker: ts.TypeChecker, key: ts.Expression): string | null {
  /** A constant's words; the last is "" when the words stop inside it. */
  const wordsOf = (type: ts.Type): string[] | null => {
    if (type.isStringLiteral()) return [type.value];
    if (!checker.isTupleType(type)) return null;
    const words: string[] = [];
    for (const part of checker.getTypeArguments(type as ts.TypeReference)) {
      if (!part.isStringLiteral()) return words.length ? [...words, ""] : null;
      words.push(part.value);
    }
    return words;
  };
  /** A constant's own array, when its type doesn't keep its words (`["executions"]`, not as
   * const), or the key a helper it calls builds (`chatPageKey(id)`). */
  const writtenIn = (named: ts.Expression): string[] | null => {
    const callee = ts.isCallExpression(named) ? named.expression : named;
    const symbol = ts.isIdentifier(callee) ? checker.getSymbolAtLocation(callee) : undefined;
    const resolved =
      symbol && symbol.flags & ts.SymbolFlags.Alias ? checker.getAliasedSymbol(symbol) : symbol;
    const declared = resolved?.valueDeclaration;
    if (!declared || !ts.isVariableDeclaration(declared) || !declared.initializer) return null;
    let written: ts.Expression | undefined = declared.initializer;
    if (ts.isCallExpression(named)) {
      written = undefined;
      const find = (node: ts.Node) => {
        if (written) return;
        if (ts.isPropertyAssignment(node) && node.name.getText() === "queryKey")
          written = node.initializer;
        else ts.forEachChild(node, find);
      };
      find(declared.initializer);
    }
    const start = written && keyStart(checker, written);
    return start ? [...start.split("/"), ""] : null;
  };
  const words: string[] = [];
  for (const item of ts.isArrayLiteralExpression(key) ? key.elements : [key]) {
    const named = ts.isSpreadElement(item) ? item.expression : item;
    const more = ts.isStringLiteralLike(item)
      ? [item.text]
      : (wordsOf(checker.getTypeAtLocation(named)) ?? writtenIn(named));
    if (!more) break;
    words.push(...more.filter((word) => word !== ""));
    if (more.at(-1) === "") break;
  }
  return words.length ? words.join("/") : null;
}

/** The declaration `named` stands for: a constant's, or a function's it calls. */
function declarationOf(checker: ts.TypeChecker, named: ts.Expression): ts.Node | null {
  const callee = ts.isCallExpression(named) ? named.expression : named;
  const symbol = ts.isIdentifier(callee) ? checker.getSymbolAtLocation(callee) : undefined;
  const resolved =
    symbol && symbol.flags & ts.SymbolFlags.Alias ? checker.getAliasedSymbol(symbol) : symbol;
  return resolved?.valueDeclaration ?? null;
}

/** The `queryKey` a read's options are written with: their own, or that of the options they
 * spread (`{ ...fooQuery(x), ...kept }`, `{ ...options, enabled }`), the last one written winning
 * as in the object; null when none can be found. */
function keyOf(checker: ts.TypeChecker, options: ts.ObjectLiteralExpression): ts.Expression | null {
  for (const property of [...options.properties].reverse()) {
    if (ts.isPropertyAssignment(property) && property.name.getText() === "queryKey")
      return property.initializer;
    if (ts.isSpreadAssignment(property)) {
      const spread = spreadKeyOf(checker, property.expression, 0);
      if (spread) return spread;
    }
  }
  return null;
}

/** The `queryKey` of the options `spread` stands for: an object, a constant holding one, or what a
 * function it calls returns. */
function spreadKeyOf(
  checker: ts.TypeChecker,
  spread: ts.Expression,
  depth: number,
): ts.Expression | null {
  if (depth > 8) return null;
  let written: ts.Expression = spread;
  while (
    ts.isParenthesizedExpression(written) ||
    ts.isAsExpression(written) ||
    ts.isSatisfiesExpression(written)
  )
    written = written.expression;
  if (ts.isObjectLiteralExpression(written)) return keyOf(checker, written);
  if (!ts.isIdentifier(written) && !ts.isCallExpression(written)) return null;
  const declared = declarationOf(checker, written);
  if (!declared) return null;
  if (ts.isIdentifier(written)) {
    if (!ts.isVariableDeclaration(declared) || !declared.initializer) return null;
    return spreadKeyOf(checker, declared.initializer, depth + 1);
  }
  // A function's: the first options with a key it builds.
  let found: ts.Expression | null = null;
  const find = (node: ts.Node) => {
    if (found) return;
    if (ts.isObjectLiteralExpression(node)) found = keyOf(checker, node);
    if (!found) ts.forEachChild(node, find);
  };
  find(declared);
  return found;
}

/** Where a node is, for a check's message. */
const where = (node: ts.Node) =>
  `${node.getSourceFile().fileName}:${node.getSourceFile().getLineAndCharacterOfPosition(node.getStart()).line + 1}`;

/** Every kept read in the renderer (an object with a `queryKey`, a `queryFn` and `meta.kept`
 * true, however it was put together, spreads included), by its key's start, with the shape its
 * `queryFn` returns. A kept read whose key it can't find fails it. */
export function copyShapes(): Record<string, string> {
  const built = program();
  const checker = built.getTypeChecker();
  const shapeOf = shapeWriter(checker);
  const found = new Map<string, Set<string>>();
  const visit = (node: ts.Node) => {
    if (ts.isObjectLiteralExpression(node) && mayBeKeptRead(node)) {
      const type = checker.getTypeAtLocation(node);
      const meta = type.getProperty("meta");
      const metaType = meta && checker.getTypeOfSymbolAtLocation(meta, node);
      // A read kept only sometimes (`...(find ? {} : followed("trail"))`) is kept.
      const kept = (metaType?.isUnion() ? metaType.types : metaType ? [metaType] : [])
        .map((member) => member.getProperty("kept"))
        .find((property) => property !== undefined);
      const read = type.getProperty("queryFn");
      if (kept && read) {
        const isKept = checker.getTypeOfSymbolAtLocation(kept, node);
        const key = keyOf(checker, node);
        const start = key && keyStart(checker, key);
        // Spread from `queryOptions`, it is a function or `skipToken`.
        const readType = checker.getTypeOfSymbolAtLocation(read, node);
        const signature = (readType.isUnion() ? readType.types : [readType])
          .flatMap((member) => member.getCallSignatures())
          .at(0);
        if (isKept.flags & ts.TypeFlags.BooleanLiteral && checker.typeToString(isKept) === "true") {
          // Uncounted, it would never be copied, or would take a shorter key's shape (`shapeOf`'s
          // longest match): a read whose shape changed would then be drawn from an older copy.
          if (!key)
            throw new Error(
              `${where(node)}: a kept read whose queryKey this script can't find: write it in ` +
                "the options, or spread options that write it (`...fooQuery(x)`)",
            );
          if (!start) throw new Error(`${where(node)}: a kept read whose key starts with no words`);
          if (!signature) throw new Error(`${where(node)}: a kept read with no queryFn to read`);
          const data =
            checker.getAwaitedType(signature.getReturnType()) ?? signature.getReturnType();
          const shapes = found.get(start) ?? new Set<string>();
          shapes.add(shapeOf(data));
          found.set(start, shapes);
        }
      }
    }
    ts.forEachChild(node, visit);
  };
  for (const file of built.getSourceFiles()) {
    if (!file.fileName.includes("/src/renderer/") || file.isDeclarationFile) continue;
    if (!KEPT_CANDIDATE.test(file.text)) continue;
    visit(file);
  }
  return Object.fromEntries(
    [...found]
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([start, shapes]) => [
        start,
        createHash("sha256")
          .update([...shapes].sort().join("\n"))
          .digest("hex")
          .slice(0, 12),
      ]),
  );
}

if (import.meta.main) {
  const text = `${JSON.stringify(copyShapes(), null, 2)}\n`;
  if (process.argv.includes("--check")) {
    if (readFileSync(OUT, "utf8") !== text) {
      console.error(
        "src/renderer/api/copy-shapes.json isn't what the kept reads return now: run " +
          "`bun scripts/copy-shapes.ts` and commit it (a read whose shape changed is then dropped " +
          "from the page copy, as it must be).",
      );
      process.exit(1);
    }
  } else writeFileSync(OUT, text);
}
