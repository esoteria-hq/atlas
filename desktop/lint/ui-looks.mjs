// One look, enforced: the ui-looks plugin's rules, which lint/config.mjs turns on for the
// renderer, the website and the preview.
import { existsSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";

/** The components/ui controls that own their look (docs/guides/desktop/renderer.md, One look), by
 * module. */
const UI_CONTROLS = ["button", "chip", "keycap", "textarea"];
/** What a call site may put on one's className: where it sits, never how it looks. Each is a whole
 * utility once its variants (`md:`, `group-hover:`) and a leading `-` or `!` are taken off. */
const LAYOUT_UTILITIES = [
  // Its width in its row or column; its height, padding and type are its size's.
  "w-.+",
  "min-w-.+",
  "max-w-.+",
  // Room around it.
  "m[xytrblse]?-.+",
  // Where it is placed.
  "static",
  "relative",
  "absolute",
  "fixed",
  "sticky",
  "inset(-[xy])?-.+",
  "(top|right|bottom|left|start|end)-.+",
  "z-.+",
  "translate-[xy]-.+",
  // Its share of a flex or grid parent.
  "flex-(1|auto|initial|none)",
  "grow(-0)?",
  "shrink(-0)?",
  "basis-.+",
  "order-.+",
  "(self|justify-self|place-self)-.+",
  "(col|row)-(span|start|end)-.+",
  // Whether it shows.
  "hidden",
  "invisible",
  "visible",
  // Its own display again, after `hidden` (a key shown only on a narrow window).
  "inline-flex",
];

/** The components/ui control a raw element is drawn as when its className draws one
 * (`ui-looks/raw-control`); any other element with role="button" is a Button too. A <select> or
 * a text <input> has no control there yet, so it isn't checked. */
const RAW_ELEMENTS = { button: "Button", a: "Button", input: "Button", textarea: "Textarea" };
/** What draws a control on a raw element: a shape and a surface together, at rest or on hover,
 * or a shared control's own classes. Text, layout and a focus or pressed treatment draw nothing.
 * Each is a whole utility, as in LAYOUT_UTILITIES. */
const CONTROL_LOOK = {
  // A key's outline: rounded, padded, or a fixed height.
  shape: ["rounded(?!-none$).*", "p[xytrblse]?-(?!0$).+", "(h|size)-(?!full$|auto$|fit$).+"],
  // Something to see: a fill, an edge all round, a shadow or a ring.
  surface: [
    "bg-(?!transparent$|none$).+",
    "border(-[1-9]\\d*|-\\[[^\\]]+\\])?",
    "shadow-(?!none$).+",
    "ring(-[1-9]\\d*)?",
  ],
  // The shared controls' own classes (components/ui/paper.css), worn without the component.
  named: ["btn(-.+)?", "kc", "chip(-.+)?"],
};
/** Variants under which a utility is a treatment, not a look: keyboard focus, a press, disabled,
 * a placeholder, or a state the element is in (`aria-pressed:`, `aria-selected:`,
 * `data-[state=open]:`). */
const TREATMENT_VARIANTS = /focus|active|disabled|placeholder|aria-|data-/;
/** What a raw element drawn as a control may rightly be instead, stated on it as `data-raw`
 * (T3 Code's web-ui rule: a raw element is right when it isn't the control a primitive provides). */
const RAW_KINDS = {
  row: "a line of a list or menu: the whole line opens or picks what it names",
  tab: "one of a set of places or views, the one showing marked: a page's tabs, the rail, a settings list",
  chip: "one of a few picks laid side by side, drawn by its feature: a toggle with aria-pressed, or a name to add",
  tile: "a face that opens what it shows: a document, a routine, an app, a person, a picture",
  word: "words in running text that open what they name, a name or an amount, washed on hover",
  editor: "a writing surface that is the page's body, not a box in a form",
  field:
    "a box among a form's raw <input>s, drawn as they are, since there is no Input control yet",
};
/** ARIA roles that already say a raw element is another control than a key. */
const RAW_ROLES = ["tab", "radio", "option", "switch", "checkbox"];

/** The plugin lint/config.mjs loads. One look, enforced: a components/ui control owns how it
 * looks, and a call site says only where it sits (T3 Code's web-ui rule). The controls themselves
 * draw raw elements, so raw-control is off in components/ui. */
export default {
  meta: { name: "ui-looks" },
  rules: { "layout-only": layoutOnly(), "raw-control": rawControl() },
};

/** `className` on a components/ui control (UI_CONTROLS) holds only LAYOUT_UTILITIES. A core rule
 * can't split a class string into utilities, so this one is the config's own. */
function layoutOnly() {
  const module = new RegExp(`(^|/)ui/(${UI_CONTROLS.join("|")})$`);
  const layout = new RegExp(`^(?:${LAYOUT_UTILITIES.join("|")})$`);
  return {
    meta: { type: "problem", schema: [] },
    create(context) {
      const controls = new Map();
      return {
        ImportDeclaration(node) {
          const name = String(node.source.value).match(module)?.[2];
          if (!name) return;
          for (const each of node.specifiers)
            if (each.type === "ImportSpecifier") controls.set(each.local.name, name);
        },
        JSXAttribute(node) {
          if (node.name.name !== "className" || node.parent.name.type !== "JSXIdentifier") return;
          const control = node.parent.name.name;
          const file = controls.get(control);
          if (!file) return;
          const looks = classTokens(context, node.value).filter(
            (token) => !layout.test(utilityOf(token)),
          );
          if (looks.length === 0) return;
          context.report({
            node,
            message:
              `<${control}>'s className changes how it looks (${[...new Set(looks)].join(" ")}): ` +
              "a components/ui control owns its look, and a call site says only where it sits " +
              "(width, margin, position, its flex or grid place, hidden). Pick a variant or size; " +
              `a look several screens share becomes one in components/ui/${file}.tsx (and ` +
              "paper.css) with a comment naming its job; a look one feature alone has is that " +
              "feature's own small component.",
          });
        },
      };
    },
  };
}

/** A raw element of RAW_ELEMENTS, or one with role="button", whose className draws a control
 * (CONTROL_LOOK) is that control, or says what else it is: `data-raw` naming one of RAW_KINDS, or
 * a role of RAW_ROLES. What it says is read as its className is, so a const in braces counts. */
function rawControl() {
  const whole = (list) => new RegExp(`^(?:${list.join("|")})$`);
  const shape = whole(CONTROL_LOOK.shape);
  const surface = whole(CONTROL_LOOK.surface);
  const named = whole(CONTROL_LOOK.named);
  const kinds = Object.entries(RAW_KINDS)
    .map(([kind, meaning]) => `"${kind}" for ${meaning}`)
    .join("; ");
  // Every value it may have names one of `allowed`.
  const only = (values, allowed) => values.length > 0 && values.every((each) => allowed(each));
  return {
    meta: { type: "problem", schema: [] },
    create(context) {
      return {
        JSXOpeningElement(node) {
          const tag = node.name.type === "JSXIdentifier" ? node.name.name : "";
          if (!/^[a-z]/.test(tag)) return;
          const attribute = (name) =>
            node.attributes.find((each) => each.type === "JSXAttribute" && each.name.name === name)
              ?.value;
          const said = (name) => valueStrings(context, attribute(name));
          const role = said("role");
          const control = role.includes("button")
            ? "Button"
            : Object.hasOwn(RAW_ELEMENTS, tag) && RAW_ELEMENTS[tag];
          if (!control) return;
          if (tag === "input" && !role.includes("button")) {
            if (!only(said("type"), (type) => /^(button|submit|reset)$/.test(type))) return;
          }
          const raw = said("data-raw");
          if (only(raw, (kind) => Object.hasOwn(RAW_KINDS, kind))) return;
          if (only(role, (each) => RAW_ROLES.includes(each))) return;
          const looks = classTokens(context, attribute("className")).filter(
            (token) => !TREATMENT_VARIANTS.test(variantsOf(token)),
          );
          const shapes = looks.filter((token) => shape.test(utilityOf(token)));
          const surfaces = looks.filter((token) => surface.test(utilityOf(token)));
          const names = looks.filter((token) => named.test(utilityOf(token)));
          const drawn =
            names.length > 0
              ? names
              : shapes.length > 0 && surfaces.length > 0
                ? [...shapes, ...surfaces]
                : [];
          if (drawn.length === 0) return;
          const instead = raw.length ? `data-raw="${raw.join("|")}" isn't a kind it may be. ` : "";
          context.report({
            node,
            message:
              `This raw <${tag}> is drawn as a control (${[...new Set(drawn)].join(" ")}). ` +
              instead +
              `Use ${control} from components/ui with a variant and size, adding one there ` +
              "(and in paper.css) with a comment naming its job when none fits; or, when it " +
              "isn't that control, say what it is with data-raw, one of RAW_KINDS in " +
              `lint/ui-looks.mjs: ${kinds}. A role of ${RAW_ROLES.join(", ")} says it too.`,
          });
        },
      };
    },
  };
}

/** A utility's variants (`md:hover:`), and the utility itself without them, a leading `-` or `!`
 * and a trailing `!`. */
function variantsOf(token) {
  return token
    .split(/:(?![^[]*\])/)
    .slice(0, -1)
    .join(":");
}
function utilityOf(token) {
  return token
    .split(/:(?![^[]*\])/)
    .at(-1)
    .replace(/^!?-?/, "")
    .replace(/!$/, "");
}

/** Every class an attribute's value may hold (`valueStrings`), one utility each. */
function classTokens(context, value) {
  return valueStrings(context, value)
    .flatMap((text) => text.split(/\s+/))
    .filter(Boolean);
}

/** Every string an attribute's value may be, read through `cn(…)`, conditions, arrays, template
 * strings, and a const of this file or one it imports. */
function valueStrings(context, value) {
  const seen = new Set();
  function strings(node) {
    if (!node || seen.has(node)) return [];
    seen.add(node);
    switch (node.type) {
      case "Literal":
        return typeof node.value === "string" ? [node.value] : [];
      case "TemplateLiteral":
        return [
          ...node.quasis.map((quasi) => quasi.value.cooked ?? ""),
          ...node.expressions.flatMap(strings),
        ];
      case "JSXExpressionContainer":
        return strings(node.expression);
      case "CallExpression":
      case "NewExpression":
        return node.arguments.flatMap(strings);
      case "ConditionalExpression":
        return [...strings(node.consequent), ...strings(node.alternate)];
      case "LogicalExpression":
        return node.operator === "&&"
          ? strings(node.right)
          : [...strings(node.left), ...strings(node.right)];
      case "ArrayExpression":
        return node.elements.flatMap(strings);
      case "ObjectExpression":
        return node.properties.flatMap((each) =>
          each.type === "Property" ? strings(each.key) : [],
        );
      case "Identifier": {
        const scope = context.sourceCode.getScope(node);
        let found = null;
        for (let at = scope; at && !found; at = at.upper) found = at.set.get(node.name);
        const made = found?.defs[0];
        if (made?.node.type === "VariableDeclarator") return strings(made.node.init);
        if (made?.type === "ImportBinding" && made.node.type === "ImportSpecifier")
          return exportedString(context.filename, made.parent.source.value, made.node);
        return [];
      }
      default:
        return [];
    }
  }
  return strings(value);
}

/** The string a relative import names, when its module exports it as a plain `const`. */
function exportedString(importer, source, specifier) {
  if (!source.startsWith(".")) return [];
  const base = join(dirname(importer), source);
  const file = [".ts", ".tsx", "/index.ts"].map((end) => base + end).find(existsSync);
  if (!file) return [];
  const name = specifier.imported.name;
  const found = readFileSync(file, "utf8").match(
    new RegExp(`export const ${name}\\s*=\\s*(["'\`])([^"'\`]*)\\1`),
  );
  return found ? [found[2]] : [];
}
