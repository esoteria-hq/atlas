// Rules on how a desktop test waits, each refusing a mistake that makes a test slow or hang.
//   wait-reads-at-once: a `waitFor` or `eventually` callback is tried again until it passes, so a
//     wait inside it (an `await`, a `findBy…`) waits twice and outlasts the test's time.
//   typing-fakes-the-date: user-event waits on timers, so a test that types after faking the whole
//     clock hangs; it fakes only the date.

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

const TESTS = new Set(["it", "test"]);
const USER = new Set(["user", "userEvent"]);
/** user-event's calls that act, each waiting on a timer between its steps. */
const ACTS = new Set([
  "click",
  "dblClick",
  "tripleClick",
  "hover",
  "unhover",
  "tab",
  "type",
  "keyboard",
  "clear",
  "paste",
  "pointer",
  "selectOptions",
  "deselectOptions",
  "upload",
  "copy",
  "cut",
]);

const FAKES_EVERYTHING =
  "user-event waits on a timer between its steps, so under a fully fake clock its typing and " +
  'clicks never finish: fake only the date, vi.useFakeTimers({ toFake: ["Date"] }), or fake the ' +
  "clock in a test that doesn't type.";

const span = (node) => node.range ?? [node.start, node.end];
const isVi = (node, name) =>
  node.type === "CallExpression" &&
  node.callee.type === "MemberExpression" &&
  node.callee.object.type === "Identifier" &&
  node.callee.object.name === "vi" &&
  !node.callee.computed &&
  node.callee.property.name === name;

/** Whether this vi.useFakeTimers() fakes setTimeout: it names no toFake, and no clock that moves
 * on its own (shouldAdvanceTime), nor options it can't read. */
function fakesEverything(call) {
  const options = call.arguments[0];
  if (!options) return true;
  if (options.type !== "ObjectExpression") return false;
  return options.properties.every(
    (property) =>
      property.type === "Property" &&
      !property.computed &&
      !["toFake", "shouldAdvanceTime"].includes(property.key.name ?? property.key.value),
  );
}

/** The test the call is in (`it`'s or `test`'s function), else the describe or file around it,
 * whose tests a beforeEach's clock reaches. */
function reach(node) {
  let at = node.parent;
  let outer = null;
  while (at) {
    if (FUNCTIONS.has(at.type) && at.parent?.type === "CallExpression") {
      let callee = at.parent.callee;
      while (callee.type === "CallExpression" || callee.type === "MemberExpression")
        callee = callee.type === "CallExpression" ? callee.callee : callee.object;
      if (callee.type === "Identifier" && TESTS.has(callee.name)) return at;
      if (callee.type === "Identifier" && callee.name === "describe" && !outer) outer = at;
    }
    if (at.type === "Program") return outer ?? at;
    at = at.parent;
  }
  return outer;
}

const typingFakesTheDate = {
  meta: { type: "problem", schema: [] },
  create(context) {
    const fakes = [];
    const reals = [];
    const acts = [];
    return {
      CallExpression(node) {
        if (isVi(node, "useFakeTimers") && fakesEverything(node)) fakes.push(node);
        else if (isVi(node, "useRealTimers")) reals.push(span(node)[0]);
        else if (
          node.callee.type === "MemberExpression" &&
          node.callee.object.type === "Identifier" &&
          USER.has(node.callee.object.name) &&
          !node.callee.computed &&
          ACTS.has(node.callee.property.name)
        )
          acts.push(span(node)[0]);
      },
      "Program:exit"() {
        for (const fake of fakes) {
          const region = reach(fake);
          if (!region) continue;
          const [, from] = span(fake);
          const [, to] = span(region);
          const backAt = Math.min(...reals.filter((at) => at > from && at < to), to);
          if (acts.some((at) => at > from && at < backAt))
            context.report({ node: fake, message: FAKES_EVERYTHING });
        }
      },
    };
  },
};

export default {
  meta: { name: "tests" },
  rules: { "wait-reads-at-once": waitReadsAtOnce, "typing-fakes-the-date": typingFakesTheDate },
};
