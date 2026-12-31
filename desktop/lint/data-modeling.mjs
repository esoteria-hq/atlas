// Structural data-modeling guardrails for desktop/lint/config.mjs, ratcheted downward via
// desktop/data-modeling.json (mirrors lint/page-effects.mjs).
import { readFileSync } from "node:fs";
import { join, relative, resolve, sep } from "node:path";

const DESKTOP = join(import.meta.dirname, "..");
const BUDGET_PATH = "data-modeling.json";
const DATA_MODELING_SHAPE =
  'data-modeling.json is not the shape lint reads: write it as JSON {"about": "<why>", ' +
  '"optionalBags": {"src/<file>": <count>}, "shadowWireTypes": {"src/<file>": <count>}}.';
const GENERATED_CONTRACT = join(DESKTOP, "src/contract/generated.ts");
const DISCRIMINANTS = new Set(["kind", "status", "type", "phase", "use"]);
const IGNORED_BAG_NAMES = /(Props|Options|Config|Params|Context)$/;

const BUDGET_OPTION = {
  type: "object",
  properties: { counts: { type: "string" } },
  additionalProperties: false,
};

const BUDGET_CACHE = new Map();
let GENERATED_TYPES;

export default {
  meta: { name: "data-modeling" },
  rules: {
    "no-optional-bag": noOptionalBag(),
    "no-shadow-wire-types": noShadowWireTypes(),
  },
};

function generatedWireTypes() {
  if (GENERATED_TYPES) return GENERATED_TYPES;
  const text = readFileSync(GENERATED_CONTRACT, "utf8");
  const found = new Set();
  for (const match of text.matchAll(/^export\s+(?:interface|type)\s+([A-Z]\w*)\b/gm))
    found.add(match[1]);
  GENERATED_TYPES = found;
  return found;
}

function loadBudget(path) {
  const full = resolve(DESKTOP, path);
  if (BUDGET_CACHE.has(full)) return BUDGET_CACHE.get(full);
  try {
    const parsed = JSON.parse(readFileSync(full, "utf8"));
    const bags = validCountMap(parsed?.optionalBags);
    const shadows = validCountMap(parsed?.shadowWireTypes);
    const value = bags && shadows ? { optionalBags: bags, shadowWireTypes: shadows } : null;
    BUDGET_CACHE.set(full, value);
    return value;
  } catch {
    BUDGET_CACHE.set(full, null);
    return null;
  }
}

function validCountMap(raw) {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const out = {};
  for (const [key, val] of Object.entries(raw)) {
    if (typeof val !== "number" || !Number.isInteger(val) || val <= 0) return null;
    out[key] = val;
  }
  return out;
}

function propertyName(member) {
  if (!member || member.type !== "TSPropertySignature") return null;
  if (member.key?.type === "Identifier") return member.key.name;
  if (member.key?.type === "Literal" && typeof member.key.value === "string")
    return member.key.value;
  return null;
}

function includesNull(typeNode) {
  if (!typeNode) return false;
  if (typeNode.type === "TSNullKeyword") return true;
  if (typeNode.type === "TSUnionType") return typeNode.types.some(includesNull);
  return false;
}

function isLiteralUnionOrLiteral(typeNode) {
  if (!typeNode) return false;
  if (typeNode.type === "TSLiteralType") return true;
  if (typeNode.type === "TSUnionType")
    return typeNode.types.length > 0 && typeNode.types.every((t) => t.type === "TSLiteralType");
  return false;
}

function isOptionalBag(name, members) {
  if (!name || IGNORED_BAG_NAMES.test(name)) return false;
  let optionalCount = 0;
  let nullableCount = 0;
  let hasDiscriminant = false;
  for (const member of members) {
    if (member.type !== "TSPropertySignature") continue;
    const key = propertyName(member);
    const ann = member.typeAnnotation?.typeAnnotation;
    if (key && DISCRIMINANTS.has(key) && isLiteralUnionOrLiteral(ann)) hasDiscriminant = true;
    if (member.optional) optionalCount += 1;
    if (includesNull(ann)) nullableCount += 1;
  }
  return optionalCount >= 6 || (hasDiscriminant && (optionalCount >= 3 || nullableCount >= 4));
}

function noOptionalBag() {
  return {
    meta: { type: "problem", schema: [BUDGET_OPTION] },
    create(context) {
      const budget = loadBudget(context.options[0]?.counts ?? BUDGET_PATH);
      const file = relative(DESKTOP, context.filename).split(sep).join("/");
      const found = [];
      return {
        TSInterfaceDeclaration(node) {
          if (isOptionalBag(node.id?.name, node.body?.body ?? [])) found.push(node);
        },
        TSTypeAliasDeclaration(node) {
          if (
            node.typeAnnotation?.type === "TSTypeLiteral" &&
            isOptionalBag(node.id?.name, node.typeAnnotation.members ?? [])
          )
            found.push(node);
        },
        "Program:exit"() {
          if (!budget) {
            context.report({ loc: { line: 1, column: 0 }, message: DATA_MODELING_SHAPE });
            return;
          }
          const may = budget.optionalBags[file] ?? 0;
          if (found.length < may) {
            context.report({
              loc: { line: 1, column: 0 },
              message:
                `This file holds ${found.length} optional-field bag(s) and data-modeling.json ` +
                `still lets it keep ${may}: ${found.length ? `write ${found.length}` : "delete its line"} ` +
                `for "${file}" in data-modeling.json so the budget only goes down.`,
            });
            return;
          }
          if (found.length > may) {
            const first = found[0];
            context.report({
              node: first,
              message:
                `Avoid optional-field bags (${found.length} here, budget ${may} in data-modeling.json): ` +
                "model variants as a discriminated union with a literal `kind` or `status` tag so " +
                "impossible states cannot be represented.",
            });
          }
        },
      };
    },
  };
}

function noShadowWireTypes() {
  return {
    meta: { type: "problem", schema: [BUDGET_OPTION] },
    create(context) {
      const budget = loadBudget(context.options[0]?.counts ?? BUDGET_PATH);
      const wireTypes = generatedWireTypes();
      const file = relative(DESKTOP, context.filename).split(sep).join("/");
      const found = [];
      const check = (node) => {
        const name = node.id?.name;
        if (name && wireTypes.has(name)) found.push({ node, name });
      };
      return {
        TSInterfaceDeclaration: check,
        TSTypeAliasDeclaration: check,
        "Program:exit"() {
          if (!budget) {
            context.report({ loc: { line: 1, column: 0 }, message: DATA_MODELING_SHAPE });
            return;
          }
          const may = budget.shadowWireTypes[file] ?? 0;
          if (found.length < may) {
            context.report({
              loc: { line: 1, column: 0 },
              message:
                `This file shadows ${found.length} generated wire type(s) and data-modeling.json ` +
                `still lets it keep ${may}: ${found.length ? `write ${found.length}` : "delete its line"} ` +
                `for "${file}" in data-modeling.json so the budget only goes down.`,
            });
            return;
          }
          if (found.length > may) {
            const names = found.map((entry) => entry.name).join(", ");
            context.report({
              node: found[0].node,
              message:
                `Do not shadow generated wire types (${names}): import directly from ` +
                "src/contract/generated.ts (budget " +
                `${may} in data-modeling.json).`,
            });
          }
        },
      };
    },
  };
}
