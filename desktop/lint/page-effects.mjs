// Page code holds no new effect: the page-effects plugin's rules and the counts they hold it to
// (page-effects.json), which lint/config.mjs turns on for the renderer.
import { readFileSync } from "node:fs";
import { join, relative, resolve, sep } from "node:path";

const DESKTOP = join(import.meta.dirname, "..");
const APP = `${DESKTOP}/src/renderer/app`;
const TIMERS_HELPER = "src/renderer/lib/timers.ts";

/** The effects page code still holds, by file (a file not listed may hold none), read by
 * `page-effects/no-new-effect` from its `counts` option, a path under desktop/. */
const PAGE_EFFECTS = "page-effects.json";
const COUNTS_OPTION = {
  type: "object",
  properties: { counts: { type: "string" } },
  additionalProperties: false,
};
const PAGE_EFFECT_COUNTS = new Map();
const PAGE_EFFECTS_SHAPE =
  'page-effects.json is not the shape lint reads: write it as JSON {"about": "<why>", ' +
  '"files": {"src/renderer/app/<file>": <its effects, a whole number above 0>}}.';
const EFFECT_HOOK = /^use(Layout|Insertion)?Effect$/;

/** The plugin lint/config.mjs loads: no-effect-wrapper for the renderer, no-new-effect for its
 * pages (src/renderer/app/). A page holds no new effect: effects live in the shared hooks of lib/,
 * store/, api/ and components/, as Dune allows them only inside its own APIs
 * (~/code/atlas-studies/grokbot/DUNE.md, section 6, lines 149-150). Today's are counted in
 * page-effects.json, and the count only goes down. A shared hook calls React's effect hook
 * directly, its callback in place, so it is never a wrapper that runs any effect. */
export default {
  meta: { name: "page-effects" },
  rules: { "no-new-effect": noNewEffect(), "no-effect-wrapper": noEffectWrapper() },
};

/** A page file holds exactly its count of effects in page-effects.json: one more is a new effect,
 * one fewer a count left to lower. Either is reported once, at the file's import from React, since
 * which of its effects is the new one can't be told. */
function noNewEffect() {
  const effects = (count) => (count === 0 ? "no effect" : `${count} effect${count > 1 ? "s" : ""}`);
  return {
    meta: { type: "problem", schema: [COUNTS_OPTION] },
    create(context) {
      const counts = pageEffects(context.options[0]?.counts ?? PAGE_EFFECTS);
      const file = relative(DESKTOP, context.filename).split(sep).join("/");
      let holds = 0;
      let first;
      return {
        ImportDeclaration(node) {
          if (node.source.value !== "react" || node.importKind === "type") return;
          first ??= node;
          holds += effectReaches(context, node).filter((reach) => reach.hook).length;
        },
        "Program:exit"() {
          const at = first ? { node: first } : { loc: { line: 1, column: 0 } };
          if (!counts) return context.report({ ...at, message: PAGE_EFFECTS_SHAPE });
          const may = counts[file] ?? 0;
          if (holds < may)
            context.report({
              ...at,
              message:
                `This file holds ${effects(holds)} and page-effects.json still lets it keep ` +
                `${may}: ${holds ? `write ${holds} for` : "delete its line"} "${file}" there, so ` +
                "the list only goes down.",
            });
          if (holds > may)
            context.report({
              ...at,
              message:
                `A page holds no new effect: this file holds ${effects(holds)} and may keep ` +
                `${may} (page-effects.json, whose total scripts/check_changes.py lets only go ` +
                "down). " +
                (may === 0
                  ? "If it was moved, renamed or split off a listed file, move that file's " +
                    `count in page-effects.json to "${file}" instead. Else read`
                  : "Read") +
                ` with useQuery (api/plan.ts); set a timer with useTimer, after or every from ` +
                `${TIMERS_HELPER}; hear an outside change through the shared hook that owns it ` +
                "(an engine event invalidates its read in its api/ hook, as api/trail.ts does; " +
                "the clock is useNow and the window's height useShorterThan, in " +
                "src/renderer/lib/); when none fits, add a hook to src/renderer/lib/ named for " +
                "the one outside thing it follows, and call it here.",
            });
        },
      };
    },
  };
}

/** React's effect hooks are called where they are reached, with the callback written in place:
 * one re-exported, stored, passed on or handed its callback from outside is a wrapper any page
 * could run any effect through, uncounted. Page code may pass a named callback, since
 * page-effects.json counts each of its effects anyway. */
function noEffectWrapper() {
  const message =
    "A shared hook names the one outside thing it follows: call useEffect or useLayoutEffect in " +
    "it directly, with the callback written in place, in a hook named for that thing (useNow " +
    "follows the clock and useShorterThan the window's height, in src/renderer/lib/). An effect " +
    "hook, or React itself, re-exported, stored, passed on or handed its callback from outside " +
    "lets a page run any effect through it, which page-effects.json can't count.";
  const inPlace = (callback) =>
    callback?.type === "ArrowFunctionExpression" || callback?.type === "FunctionExpression";
  const fromReact = (node) => node.source?.value === "react" && node.exportKind !== "type";
  return {
    meta: { type: "problem", schema: [] },
    create(context) {
      const inPage = !relative(APP, context.filename).startsWith("..");
      return {
        ExportAllDeclaration(node) {
          if (fromReact(node)) context.report({ node, message });
        },
        ExportNamedDeclaration(node) {
          if (!fromReact(node)) return;
          for (const specifier of node.specifiers)
            if (keyOf(specifier.local) === "default" || EFFECT_HOOK.test(keyOf(specifier.local)))
              context.report({ node: specifier, message });
        },
        ImportDeclaration(node) {
          if (node.source.value !== "react" || node.importKind === "type") return;
          for (const reach of effectReaches(context, node)) {
            const callback = reach.node.parent.arguments?.[0];
            if (!reach.called) context.report({ node: reach.node, message });
            else if (!inPage && !inPlace(callback))
              context.report({ node: callback ?? reach.node, message });
          }
        },
      };
    },
  };
}

/** Each place a file reaches React's effect hooks through `declaration`, its import from "react":
 * a hook imported by any name, read off the namespace or default import (`React.useEffect`,
 * `React["useLayoutEffect"]`) or taken off it (`const { useEffect } = React`), with whether it is
 * called right there; and each place React itself is handed on (stored, passed, exported, read by
 * a key not written out), past which no reach can be followed. */
function effectReaches(context, declaration) {
  const found = [];
  const reads = (variable) =>
    (variable?.references ?? [])
      .filter((each) => each.isRead() && each.isValueReference !== false)
      .map((each) => each.identifier);
  const hook = (node) =>
    found.push({
      node,
      hook: true,
      called: node.parent.type === "CallExpression" && node.parent.callee === node,
    });
  const handedOn = (node) => found.push({ node, hook: false, called: false });
  const whole = (node) => {
    const read = node.parent;
    if (read.type === "MemberExpression" && read.object === node) {
      const key = read.computed && read.property.type !== "Literal" ? null : keyOf(read.property);
      if (key === null) handedOn(read);
      else if (EFFECT_HOOK.test(key)) hook(read);
    } else if (
      read.type === "VariableDeclarator" &&
      read.init === node &&
      read.id.type === "ObjectPattern"
    ) {
      const declared = context.sourceCode.getDeclaredVariables(read);
      for (const property of read.id.properties) {
        const written =
          property.type === "Property" && (!property.computed || property.key.type === "Literal");
        if (written && !EFFECT_HOOK.test(keyOf(property.key))) continue;
        if (written && property.value.type === "Identifier")
          reads(declared.find((each) => each.name === property.value.name)).forEach(hook);
        else handedOn(property);
      }
    } else handedOn(node);
  };
  for (const specifier of declaration.specifiers) {
    if (specifier.importKind === "type") continue;
    const [variable] = context.sourceCode.getDeclaredVariables(specifier);
    const name = specifier.type === "ImportSpecifier" ? keyOf(specifier.imported) : "default";
    if (name === "default" || specifier.type === "ImportNamespaceSpecifier")
      reads(variable).forEach(whole);
    else if (EFFECT_HOOK.test(name)) reads(variable).forEach(hook);
  }
  return found;
}

/** An identifier's name or a literal's value: a key as it is written. */
function keyOf(node) {
  return node.type === "Identifier" ? node.name : String(node.value);
}

/** page-effects.json's counts by page file, read once per path, or undefined when the file isn't
 * the shape PAGE_EFFECTS_SHAPE says. */
function pageEffects(path) {
  if (!PAGE_EFFECT_COUNTS.has(path)) {
    let files;
    try {
      ({ files } = JSON.parse(readFileSync(resolve(DESKTOP, path), "utf8")));
    } catch {
      files = undefined;
    }
    const whole =
      typeof files === "object" &&
      files !== null &&
      !Array.isArray(files) &&
      Object.values(files).every((count) => Number.isInteger(count) && count > 0);
    PAGE_EFFECT_COUNTS.set(path, whole ? files : undefined);
  }
  return PAGE_EFFECT_COUNTS.get(path);
}
