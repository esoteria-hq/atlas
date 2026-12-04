// Every process main starts hides its console window: on Windows a console program started from
// the app without `windowsHide: true` opens a black window over Atlas for as long as it runs.
// node:child_process's functions are checked where they are called, a promisified one's
// (`const run = promisify(execFile)`) where it is; one passed on otherwise can't be, and is refused.

const STARTS = new Set([
  "spawn",
  "spawnSync",
  "exec",
  "execSync",
  "execFile",
  "execFileSync",
  "fork",
]);
const MODULES = new Set(["node:child_process", "child_process"]);

const UNHIDDEN =
  "On Windows this process opens a console window over Atlas: put `windowsHide: true` in the " +
  "options object of this call (it does nothing on a Mac).";
const PASSED_ON =
  "A child_process function passed on can't be checked for `windowsHide: true`: call it here, " +
  "with `windowsHide: true` in its options object.";

const hides = (call) =>
  call.arguments.some(
    (argument) =>
      argument.type === "ObjectExpression" &&
      argument.properties.some(
        (property) =>
          property.type === "Property" &&
          !property.computed &&
          (property.key.name ?? property.key.value) === "windowsHide" &&
          property.value.type === "Literal" &&
          property.value.value === true,
      ),
  );

const windowsHide = {
  meta: { type: "problem", schema: [] },
  create(context) {
    // The local names of child_process's starts, and of the module itself (`import * as cp`).
    const starts = new Set();
    const modules = new Set();
    const isStart = (node) =>
      (node.type === "Identifier" && starts.has(node.name)) ||
      (node.type === "MemberExpression" &&
        node.object.type === "Identifier" &&
        modules.has(node.object.name) &&
        !node.computed &&
        STARTS.has(node.property.name));
    return {
      ImportDeclaration(node) {
        if (!MODULES.has(node.source.value) || node.importKind === "type") return;
        for (const specifier of node.specifiers) {
          if (specifier.type === "ImportSpecifier") {
            if (specifier.importKind !== "type" && STARTS.has(specifier.imported.name))
              starts.add(specifier.local.name);
          } else modules.add(specifier.local.name);
        }
      },
      CallExpression(node) {
        if (isStart(node.callee) && !hides(node)) context.report({ node, message: UNHIDDEN });
      },
      "CallExpression > Identifier.arguments, CallExpression > MemberExpression.arguments"(node) {
        if (!isStart(node)) return;
        const call = node.parent;
        const promisified =
          call.arguments.length === 1 &&
          (call.callee.name ?? call.callee.property?.name) === "promisify" &&
          call.parent.type === "VariableDeclarator" &&
          call.parent.id.type === "Identifier";
        if (promisified) starts.add(call.parent.id.name);
        else context.report({ node, message: PASSED_ON });
      },
    };
  },
};

export default {
  meta: { name: "hidden-consoles" },
  rules: { "windows-hide": windowsHide },
};
