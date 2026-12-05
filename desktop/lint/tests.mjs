// Rules on how a desktop test waits, each refusing a mistake that makes a test slow or hang.
//   wait-reads-at-once: a `waitFor` or `eventually` callback is tried again until it passes, so a
//     wait inside it (an `await`, a `findBy…`) waits twice and outlasts the test's time.

const WAITS = new Set(["waitFor", "eventually"]);
const FINDS = /^find(All)?By/;
const FUNCTIONS = new Set(["ArrowFunctionExpression", "FunctionExpression", "FunctionDeclaration"]);

const READS_AT_ONCE =
  "This wait's callback waits itself, and it is tried again until it passes: read it at once " +
  "with getBy…/queryBy… and no await (a findBy… or an awaited helper inside it waits twice). " +
  "An action tried again with its check (a scroll) says why on an eslint-disable-next-line.";

/** Whether `node` is in a wait's callback itself, not in a function inside that callback. */
function inWait(node) {
  let at = node.parent;
  while (at && !FUNCTIONS.has(at.type)) at = at.parent;
  const call = at?.parent;
  return (
    call?.type === "CallExpression" &&
    call.arguments[0] === at &&
    call.callee.type === "Identifier" &&
    WAITS.has(call.callee.name)
  );
}

const finds = (callee) =>
  (callee.type === "Identifier" && FINDS.test(callee.name)) ||
  (callee.type === "MemberExpression" &&
    !callee.computed &&
    callee.property.type === "Identifier" &&
    FINDS.test(callee.property.name));

const waitReadsAtOnce = {
  meta: { type: "problem", schema: [] },
  create(context) {
    return {
      AwaitExpression(node) {
        if (inWait(node)) context.report({ node, message: READS_AT_ONCE });
      },
      CallExpression(node) {
        if (finds(node.callee) && inWait(node) && node.parent.type !== "AwaitExpression")
          context.report({ node, message: READS_AT_ONCE });
      },
    };
  },
};

export default {
  meta: { name: "tests" },
  rules: { "wait-reads-at-once": waitReadsAtOnce },
};
