// The Canvas compiler the engine runs on the server
// (docs/adr/2026-10-31-canvases-compile-on-the-server.md): a strict type check of one Canvas
// module against the kit's own sources, then the module compiled for the frame.
// `node compile.mjs [--kit <dir>]` answers one JSON request a line on stdin (`{"source": "…"}`)
// with one a line on stdout: `{"ok": true, "module": "…"}`, or
// `{"ok": false, "errors": [{"line", "column", "message"}]}`. The engine keeps it running
// (atlas/integrations/canvas_compiler.py); a release carries it bundled with TypeScript.
//
// A Canvas has the DOM's types (a custom visual's refs, a <canvas> and its animation frames), but
// naming any of the ways out of its page (`fetch`, `WebSocket`, `RTCPeerConnection`, `location`…)
// or of making code from text (`eval`, `Function`) is refused, as is an import of anything but the
// kit and a colour written into the source. That check is a lint, catching an honest mistake with
// its line and column; the sealed frame's policy is the seal, keeping any Canvas off the network.
// The compiled module is CommonJS, reaching the kit and React's JSX runtime through the `require`
// the frame gives it (src/canvas/runtime.tsx), and every element of a kit block carries `__block`,
// its name, and `__at`, the line and column it was written at.
/* global process, URL */
import path from "node:path";
import readline from "node:readline";
import { fileURLToPath } from "node:url";
import ts from "typescript";

const KIT_MODULE = "atlas/canvas";
const given = process.argv.indexOf("--kit");
const kit = path.resolve(
  given > 0
    ? process.argv[given + 1]
    : fileURLToPath(new URL("../src/canvas/kit", import.meta.url)),
);
const kitIndex = path.join(kit, "index.ts");
// Beside the kit, so React's types resolve from the same node_modules as the kit's.
const SOURCE = path.join(path.dirname(kit), "source.canvas.tsx");

const OPTIONS = {
  strict: true,
  noEmit: true,
  noUncheckedIndexedAccess: true,
  jsx: ts.JsxEmit.ReactJSX,
  target: ts.ScriptTarget.ES2022,
  module: ts.ModuleKind.ESNext,
  moduleResolution: ts.ModuleResolutionKind.Bundler,
  lib: ["lib.es2022.d.ts", "lib.dom.d.ts", "lib.dom.iterable.d.ts"],
  types: [],
  skipLibCheck: true,
  paths: { [KIT_MODULE]: [kitIndex] },
};

const host = ts.createCompilerHost(OPTIONS);
const files = new Map();
const readFile = host.readFile.bind(host);
const fileExists = host.fileExists.bind(host);
const getSourceFile = host.getSourceFile.bind(host);
const cached = new Map();
host.readFile = (name) => files.get(name) ?? readFile(name);
host.fileExists = (name) => files.has(name) || fileExists(name);
host.getSourceFile = (name, version) => {
  if (files.has(name)) return ts.createSourceFile(name, files.get(name), version, true);
  if (!cached.has(name)) cached.set(name, getSourceFile(name, version));
  return cached.get(name);
};

let previous;

function at(sourceFile, node) {
  const { line, character } = sourceFile.getLineAndCharacterOfPosition(node.getStart(sourceFile));
  return { line: line + 1, column: character + 1 };
}

const OUTSIDE = new Set([
  "fetch",
  "XMLHttpRequest",
  "WebSocket",
  "EventSource",
  "sendBeacon",
  "importScripts",
  "RTCPeerConnection",
  "webkitRTCPeerConnection",
  "RTCDataChannel",
  "Worker",
  "SharedWorker",
  "serviceWorker",
  "WebTransport",
  "location",
  "eval",
  "Function",
]);
// The globals the ways out hang off, as in `window.fetch`, `navigator.sendBeacon` or
// `document.location`.
const GLOBALS = new Set([
  "window",
  "globalThis",
  "self",
  "navigator",
  "document",
  "top",
  "parent",
  "frames",
]);
// The global object's own names, which a Canvas uses only to reach a part of it by name
// (`window.innerWidth`), never as a value of its own to pass, alias or index by a computed name.
const GLOBAL_OBJECTS = new Set(["window", "globalThis", "self"]);
const COLOUR =
  /^(?:#(?:[0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})|(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch)\(.*)$/i;
// A name that holds paint: a colour written there is the Canvas's own, not data that looks like
// one (a ticket "#1042", a code "#cafe").
const PAINT = /colou?r|fill|stroke|background|border|shadow|outline|tint|accent/i;

/** `node` without the parentheses, `as`, `!` and `satisfies` around it, as in `(window as any)`. */
function bare(node) {
  while (
    ts.isParenthesizedExpression(node) ||
    ts.isAsExpression(node) ||
    ts.isNonNullExpression(node) ||
    ts.isTypeAssertionExpression(node) ||
    ts.isSatisfiesExpression(node)
  ) {
    node = node.expression;
  }
  return node;
}

/** The outermost of the parentheses, `as`, `!` and `satisfies` around `node`. */
function wrapped(node) {
  while (node.parent && bare(node.parent) === bare(node)) node = node.parent;
  return node;
}

const isGlobal = (node, names = GLOBALS) =>
  ts.isIdentifier(bare(node)) && names.has(bare(node).text);

/** Whether `node` names a property or attribute (`row.fetch`, `{ fetch: 1 }`, `fetch=`) rather
 * than reaching the global of that name; `window.fetch` and its like still reach it, as does a
 * name taken apart from anything but an object written there (`const { fetch: f } = g`). */
function namesAProperty(node) {
  const parent = node.parent;
  if (ts.isPropertyAccessExpression(parent) && parent.name === node) {
    return !isGlobal(parent.expression);
  }
  if (ts.isBindingElement(parent)) {
    if (parent.propertyName !== node) return false;
    const declared = parent.parent.parent;
    return !(
      ts.isVariableDeclaration(declared) &&
      !(declared.initializer && ts.isObjectLiteralExpression(bare(declared.initializer)))
    );
  }
  return (
    (ts.isPropertyAssignment(parent) ||
      ts.isPropertySignature(parent) ||
      ts.isPropertyDeclaration(parent) ||
      ts.isMethodDeclaration(parent) ||
      ts.isMethodSignature(parent) ||
      ts.isJsxAttribute(parent)) &&
    parent.name === node
  );
}

/** Whether the colour literal `node` is written where paint goes: the value of a property,
 * attribute or variable whose name holds paint, directly or in a list or condition there. */
function paints(node) {
  let holder = node.parent;
  while (
    ts.isArrayLiteralExpression(holder) ||
    ts.isConditionalExpression(holder) ||
    ts.isParenthesizedExpression(holder) ||
    ts.isBinaryExpression(holder) ||
    ts.isJsxExpression(holder)
  ) {
    holder = holder.parent;
  }
  const named =
    ts.isPropertyAssignment(holder) || ts.isJsxAttribute(holder) || ts.isVariableDeclaration(holder)
      ? holder.name
      : undefined;
  return named !== undefined && PAINT.test(named.getText());
}

const outside = (name) =>
  `A Canvas reaches nothing outside its page: ${name} isn't there. Write its data into it.`;

/** Why `node` reaches out of its page, or undefined: a name of a way out, the global object as a
 * value or indexed by a computed name, or a function's `constructor` called to make code. */
function reachesOut(node) {
  if (ts.isIdentifier(node) && OUTSIDE.has(node.text) && !namesAProperty(node)) {
    return outside(node.text);
  }
  if (ts.isElementAccessExpression(node) && isGlobal(node.expression)) {
    const key = bare(node.argumentExpression);
    if (ts.isStringLiteralLike(key)) {
      if (OUTSIDE.has(key.text)) return outside(key.text);
    } else if (isGlobal(node.expression, GLOBAL_OBJECTS) && !ts.isNumericLiteral(key)) {
      return "A Canvas names what it reaches on the page as written, not computed.";
    }
  }
  if (ts.isIdentifier(node) && GLOBAL_OBJECTS.has(node.text) && !namesAProperty(node)) {
    const outer = wrapped(node);
    const holder = outer.parent;
    const reachedByName =
      ((ts.isPropertyAccessExpression(holder) || ts.isElementAccessExpression(holder)) &&
        holder.expression === outer) ||
      ts.isTypeOfExpression(holder) ||
      ts.isTypeQueryNode(holder) ||
      (ts.isQualifiedName(holder) && holder.left === outer);
    if (!reachedByName) {
      return `A Canvas reaches ${node.text}'s parts by name (${node.text}.innerWidth), not ${node.text}.`;
    }
  }
  if (ts.isCallExpression(node) || ts.isNewExpression(node)) {
    const called = bare(node.expression);
    const named = ts.isPropertyAccessExpression(called)
      ? called.name.text
      : ts.isElementAccessExpression(called) && ts.isStringLiteralLike(called.argumentExpression)
        ? called.argumentExpression.text
        : undefined;
    if (named === "constructor") return "A Canvas makes no code from text.";
  }
  return undefined;
}

/** Every import, export-from, `import()` and `require()` naming anything but the kit, every
 * reach out of its page, and every colour written in. */
function refusedParts(sourceFile) {
  const found = [];
  const visit = (node) => {
    let named;
    if ((ts.isImportDeclaration(node) || ts.isExportDeclaration(node)) && node.moduleSpecifier) {
      named = node.moduleSpecifier;
    } else if (ts.isImportEqualsDeclaration(node)) {
      named = node.moduleReference;
    } else if (
      ts.isCallExpression(node) &&
      (node.expression.kind === ts.SyntaxKind.ImportKeyword ||
        (ts.isIdentifier(node.expression) && node.expression.text === "require"))
    ) {
      named = node.arguments[0] ?? node;
    }
    const reach = reachesOut(node);
    if (named && !(ts.isStringLiteral(named) && named.text === KIT_MODULE)) {
      const name = ts.isStringLiteral(named) ? named.text : named.getText(sourceFile);
      found.push({
        ...at(sourceFile, named),
        message: `A Canvas imports only "${KIT_MODULE}", not "${name}".`,
      });
    } else if (reach) {
      found.push({ ...at(sourceFile, node), message: reach });
    } else if (
      (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) &&
      COLOUR.test(node.text.trim()) &&
      paints(node)
    ) {
      found.push({
        ...at(sourceFile, node),
        message: `A Canvas takes its colours from useCanvasTheme(), not "${node.text}".`,
      });
    }
    ts.forEachChild(node, visit);
  };
  visit(sourceFile);
  return found;
}

function hasDefaultExport(sourceFile) {
  return sourceFile.statements.some(
    (statement) =>
      ts.isExportAssignment(statement) ||
      (ts.canHaveModifiers(statement) &&
        (ts.getModifiers(statement) ?? []).some((m) => m.kind === ts.SyntaxKind.DefaultKeyword)),
  );
}

/** Adds `__at="line:column"` and `__block` (its name) to each element whose tag is a block
 * imported from the kit. */
function placing(sourceFile) {
  const blocks = new Set();
  for (const statement of sourceFile.statements) {
    const bindings = ts.isImportDeclaration(statement)
      ? statement.importClause?.namedBindings
      : undefined;
    if (bindings && ts.isNamedImports(bindings)) {
      for (const element of bindings.elements) blocks.add(element.name.text);
    }
  }
  return (context) => {
    const visit = (node) => {
      if (
        (ts.isJsxOpeningElement(node) || ts.isJsxSelfClosingElement(node)) &&
        ts.isIdentifier(node.tagName) &&
        blocks.has(node.tagName.text)
      ) {
        const where = at(sourceFile, node);
        const place = ts.factory.createJsxAttribute(
          ts.factory.createIdentifier("__at"),
          ts.factory.createStringLiteral(`${where.line}:${where.column}`),
        );
        const named = ts.factory.createJsxAttribute(
          ts.factory.createIdentifier("__block"),
          ts.factory.createStringLiteral(node.tagName.text),
        );
        const visited = ts.visitEachChild(node, visit, context);
        const attributes = ts.factory.updateJsxAttributes(visited.attributes, [
          ...visited.attributes.properties,
          place,
          named,
        ]);
        return ts.isJsxOpeningElement(node)
          ? ts.factory.updateJsxOpeningElement(
              visited,
              visited.tagName,
              visited.typeArguments,
              attributes,
            )
          : ts.factory.updateJsxSelfClosingElement(
              visited,
              visited.tagName,
              visited.typeArguments,
              attributes,
            );
      }
      return ts.visitEachChild(node, visit, context);
    };
    return (file) => ts.visitNode(file, visit);
  };
}

export function compile(source) {
  files.set(SOURCE, source);
  const parsed = ts.createSourceFile(
    SOURCE,
    source,
    ts.ScriptTarget.ES2022,
    true,
    ts.ScriptKind.TSX,
  );
  const refused = refusedParts(parsed);
  if (refused.length) return { ok: false, errors: refused };
  const program = ts.createProgram({
    rootNames: [SOURCE],
    options: OPTIONS,
    host,
    oldProgram: previous,
  });
  previous = program;
  const file = program.getSourceFile(SOURCE);
  const diagnostics = [
    ...program.getSyntacticDiagnostics(file),
    ...program.getSemanticDiagnostics(file),
  ];
  const errors = diagnostics.map((diagnostic) => {
    const where =
      diagnostic.file && diagnostic.start !== undefined
        ? diagnostic.file.getLineAndCharacterOfPosition(diagnostic.start)
        : undefined;
    return {
      line: where ? where.line + 1 : null,
      column: where ? where.character + 1 : null,
      message: ts.flattenDiagnosticMessageText(diagnostic.messageText, "\n"),
    };
  });
  if (!errors.length && !hasDefaultExport(parsed)) {
    errors.push({
      line: 1,
      column: 1,
      message: "A Canvas default-exports the component that draws it.",
    });
  }
  if (errors.length) return { ok: false, errors };
  const out = ts.transpileModule(source, {
    fileName: SOURCE,
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
      jsx: ts.JsxEmit.ReactJSX,
      esModuleInterop: false,
    },
    transformers: { before: [placing(parsed)] },
  });
  return { ok: true, module: out.outputText };
}

if (process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1])) {
  for await (const line of readline.createInterface({ input: process.stdin })) {
    let answer;
    try {
      answer = compile(JSON.parse(line).source);
    } catch (error) {
      answer = {
        ok: false,
        errors: [
          {
            line: null,
            column: null,
            message: `The compiler failed: ${error instanceof Error ? error.message : String(error)}`,
          },
        ],
      };
    }
    process.stdout.write(JSON.stringify(answer) + "\n");
  }
}
