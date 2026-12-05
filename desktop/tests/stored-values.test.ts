// One writer per stored value (docs/adr/2026-11-09-one-writer-per-stored-value.md): each value the
// desktop keeps across restarts has one owner in stored-values.json, which alone names its key; the
// lint lets only owners touch the browser's storage, and each owner keeps only its listed keys.
import { globSync, readFileSync } from "node:fs";
import { join, sep } from "node:path";
import ts from "typescript";
import { describe, expect, it } from "vitest";
import { isRecord, isString } from "../src/shared/narrow";
import { lintProbe } from "./lint-probe";

const KEPT_IN = ["localStorage", "sessionStorage", "indexedDB", "file"] as const;
type KeptIn = (typeof KEPT_IN)[number];

interface Stored {
  key: string;
  prefix: boolean;
  in: KeptIn;
  owner: string;
}

const isKeptIn = (value: unknown): value is KeptIn => KEPT_IN.some((each) => each === value);

function readStored(raw: unknown): Stored[] {
  if (!isRecord(raw) || !Array.isArray(raw.values))
    throw new Error("stored-values.json: no values");
  return raw.values.map((value: unknown) => {
    if (!isRecord(value) || !isString(value.key) || !isString(value.owner) || !isKeptIn(value.in))
      throw new Error(`stored-values.json: not a stored value: ${JSON.stringify(value)}`);
    return { key: value.key, prefix: value.prefix === true, in: value.in, owner: value.owner };
  });
}

const DESKTOP = join(__dirname, "..");
const STORED = readStored(JSON.parse(readFileSync(join(DESKTOP, "stored-values.json"), "utf8")));
const SHIPPED = globSync("{src,web,preview}/**/*.{ts,tsx}", { cwd: DESKTOP })
  .map((file) => file.split(sep).join("/"))
  .filter((file) => !/\.test\.tsx?$/.test(file) && !file.includes("/dist/"));
const STORAGES = new Set(["localStorage", "sessionStorage", "indexedDB"]);
const OWNERS_HELPER = "src/renderer/store/kept.ts";
const named = (value: Stored) => value.key + (value.prefix ? "*" : "");

function withoutComments(code: string): string {
  return code.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:"'`])\/\/.*$/gm, "$1");
}

/** The files whose code (not comments) names `value`'s key as a string's start, or as a whole
 * string when it is a single key. */
function namers(value: Stored): string[] {
  const key = value.key.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const pattern = new RegExp(`["'\`]${key}${value.prefix ? "" : "[\"'`]"}`);
  return SHIPPED.filter((file) =>
    pattern.test(withoutComments(readFileSync(join(DESKTOP, file), "utf8"))),
  );
}

interface OwnerReading {
  /** The keys it writes ("key*" for a family). */
  keys: string[];
  /** Written keys the reading can't follow back to a string in the file. */
  unfollowed: string[];
  /** Storage itself, anywhere but before a dot or after `typeof`: handed out to others. */
  handedOut: string[];
}

/** What each file writes to storage, read from its code: the first argument of every setItem,
 * removeItem, indexedDB.open and the owners' helper's `keep`, followed through the file's own
 * constants, helpers and their callers. */
function readOwners(owners: string[]): Map<string, OwnerReading> {
  const program = ts.createProgram({
    rootNames: owners.map((owner) => join(DESKTOP, owner)),
    options: { noLib: true, noResolve: true, jsx: ts.JsxEmit.Preserve },
  });
  const checker = program.getTypeChecker();
  return new Map(
    owners.map((owner) => {
      const source = program.getSourceFile(join(DESKTOP, owner));
      if (!source) throw new Error(`${owner} is missing`);
      const all: ts.Node[] = [];
      const visit = (node: ts.Node) => {
        all.push(node);
        ts.forEachChild(node, visit);
      };
      visit(source);
      const unfollowed: string[] = [];
      const handedOut: string[] = [];
      const where = (node: ts.Node) =>
        `${owner}:${source.getLineAndCharacterOfPosition(node.getStart()).line + 1}`;
      const declarationOf = (node: ts.Node) => checker.getSymbolAtLocation(node)?.valueDeclaration;
      const functionOf = (callee: ts.Expression): ts.FunctionLikeDeclaration | null => {
        const declaration = declarationOf(callee);
        if (declaration && ts.isFunctionDeclaration(declaration)) return declaration;
        const value =
          declaration && ts.isVariableDeclaration(declaration) ? declaration.initializer : null;
        return value && (ts.isArrowFunction(value) || ts.isFunctionExpression(value))
          ? value
          : null;
      };
      const callsOf = (fn: ts.Node) =>
        all.filter(
          (node): node is ts.CallExpression =>
            ts.isCallExpression(node) && functionOf(node.expression) === fn,
        );
      const returnsOf = (fn: ts.FunctionLikeDeclaration): ts.Expression[] => {
        const body = fn.body;
        if (!body) return [];
        if (!ts.isBlock(body)) return [body];
        return all.flatMap((node) =>
          ts.isReturnStatement(node) &&
          node.expression &&
          node.pos >= body.pos &&
          node.end <= body.end
            ? [node.expression]
            : [],
        );
      };
      const keysOf = (expression: ts.Expression, family: boolean, depth = 0): string[] => {
        let node = expression;
        while (ts.isParenthesizedExpression(node) || ts.isAsExpression(node))
          node = node.expression;
        if (depth < 20) {
          if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node))
            return [node.text + (family ? "*" : "")];
          if (ts.isTemplateExpression(node))
            return node.head.text
              ? [`${node.head.text}*`]
              : node.templateSpans
                  .slice(0, 1)
                  .flatMap((span) => keysOf(span.expression, true, depth + 1));
          if (ts.isBinaryExpression(node) && node.operatorToken.kind === ts.SyntaxKind.PlusToken)
            return keysOf(node.left, true, depth + 1);
          if (ts.isConditionalExpression(node))
            return [node.whenTrue, node.whenFalse].flatMap((each) =>
              keysOf(each, family, depth + 1),
            );
          const fn = ts.isCallExpression(node) ? functionOf(node.expression) : null;
          if (fn) return returnsOf(fn).flatMap((each) => keysOf(each, family, depth + 1));
          const declaration = ts.isIdentifier(node) ? declarationOf(node) : undefined;
          if (declaration && ts.isVariableDeclaration(declaration) && declaration.initializer)
            return keysOf(declaration.initializer, family, depth + 1);
          if (declaration && ts.isParameter(declaration)) {
            const at = declaration.parent.parameters.indexOf(declaration);
            const calls = callsOf(declaration.parent);
            if (calls.length > 0)
              return calls.flatMap((call) => {
                const argument = call.arguments[at];
                return argument ? keysOf(argument, family, depth + 1) : [];
              });
          }
        }
        unfollowed.push(
          `${where(node)}: can't tell which key \`${node.getText()}\` is; build it in this file ` +
            "from a constant, not from what a caller outside passes",
        );
        return [];
      };
      const writes = (call: ts.CallExpression) => {
        const callee = call.expression;
        if (ts.isPropertyAccessExpression(callee))
          return (
            ["setItem", "removeItem", "open"].includes(callee.name.text) &&
            ts.isIdentifier(callee.expression) &&
            STORAGES.has(callee.expression.text)
          );
        // The owners' helper (src/renderer/store/kept.ts) writes the key its caller names.
        return (
          ts.isIdentifier(callee) &&
          callee.text === "keep" &&
          (checker.getSymbolAtLocation(callee)?.declarations ?? []).some(
            (declaration) =>
              ts.isImportSpecifier(declaration) &&
              ts.isStringLiteral(declaration.parent.parent.parent.moduleSpecifier) &&
              /(^|\/)kept$/.test(declaration.parent.parent.parent.moduleSpecifier.text),
          )
        );
      };
      const keys = new Set<string>();
      for (const node of all) {
        const [first] = ts.isCallExpression(node) && writes(node) ? node.arguments : [];
        if (first) for (const key of keysOf(first, false)) keys.add(key);
        if (ts.isIdentifier(node) && STORAGES.has(node.text)) {
          const parent = node.parent;
          const used =
            (ts.isPropertyAccessExpression(parent) && parent.expression === node) ||
            ts.isTypeOfExpression(parent);
          if (!used) handedOut.push(`${where(node)}: hands out ${node.text} itself`);
        }
      }
      return [owner, { keys: [...keys].sort(), unfollowed, handedOut }];
    }),
  );
}

describe("stored values", () => {
  it("each key has one owner, and no key falls inside another's family", () => {
    const clashes = STORED.flatMap((value) =>
      STORED.filter(
        (other) =>
          other !== value &&
          (other.key === value.key || (value.prefix && other.key.startsWith(value.key))),
      ).map((other) => `${other.key} (${other.owner}) is ${value.key}'s (${value.owner})`),
    );
    expect(
      clashes,
      "Give each stored value a key of its own, outside any other's family, in stored-values.json",
    ).toEqual([]);
  });

  it.each(STORED.map((value) => [value.key, value] as const))(
    "%s is named by its owner alone",
    (_key, value) => {
      expect(namers(value)).toEqual([value.owner]);
    },
  );

  const owners = [...new Set(STORED.filter((value) => value.in !== "file").map((v) => v.owner))];
  const readings = readOwners([...owners, OWNERS_HELPER]);

  it.each(owners)("%s writes only its listed keys and hands out no storage", (owner) => {
    const listed = STORED.filter((value) => value.owner === owner).map(named);
    expect(readings.get(owner)).toEqual({
      keys: [...new Set(listed)].sort(),
      unfollowed: [],
      handedOut: [],
    });
  });

  it("the owners' helper hands out no storage; its keys are its callers'", () => {
    expect(readings.get(OWNERS_HELPER)?.handedOut).toEqual([]);
  });
});

describe("the lint", () => {
  // Only the storage rules, and no type information: a typed lint takes seconds to start.
  const lint = (code: string, file: string) =>
    lintProbe(file, code)
      .filter(({ rule }) => rule.startsWith("no-restricted-"))
      .map(({ text }) => text);

  it.each([
    ["bare", 'localStorage.getItem("atlas.rail.folded");', "localStorage"],
    ["on window", 'window.localStorage.getItem("atlas.rail.folded");', "localStorage"],
    ["through a name", 'const w = window;\nw.localStorage.getItem("a");', "localStorage"],
    ["through a cast", '(window as Window).localStorage.getItem("a");', "localStorage"],
    ["on window.self", 'window.self.localStorage.getItem("a");', "localStorage"],
    ["on the document's view", 'document.defaultView?.localStorage.getItem("a");', "localStorage"],
    ["by its name in brackets", 'globalThis["sessionStorage"].getItem("a");', "sessionStorage"],
    ["taken apart", "const { indexedDB: db } = window;\ndb.open('a');", "indexedDB"],
    ["through the owners' helper", 'import { keep } from "../../store/kept";', "localStorage"],
  ])("refuses storage reached %s outside its owners, naming them", async (_how, code, storage) => {
    const messages = await lint(`${code}\n`, "src/renderer/app/shell/Shell.tsx");
    expect(messages).toHaveLength(1);
    expect(messages[0]).toContain(`Only a stored value's owner touches ${storage}`);
    expect(messages[0]).toContain("stored-values.json");
    if (storage === "localStorage")
      expect(messages[0]).toContain("src/renderer/store/rail-fold.ts (atlas.rail.folded");
  });

  it("lets an owner keep its value", async () => {
    const code = 'export const kept = localStorage.getItem("atlas.sidePane.width");\n';
    expect(await lint(code, "src/renderer/store/side-pane.ts")).toEqual([]);
  });
});
