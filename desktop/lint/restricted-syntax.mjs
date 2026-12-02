// One rule, no-restricted-syntax, that lint/config.mjs loads under several plugin names (locales,
// memos, set-aside, effect-reads, edges), so each keeps its own selectors on files another also
// covers: the built-in rule takes one list per file, a later override's replacing an earlier's.

/** Reports each node a configured selector matches, with that selector's message. */
const noRestrictedSyntax = {
  meta: { type: "suggestion", schema: false },
  create(context) {
    const visitors = {};
    for (const option of context.options) {
      const { selector, message } = typeof option === "string" ? { selector: option } : option;
      const report = (node) =>
        context.report({ node, message: message ?? `Using '${selector}' is not allowed.` });
      const before = visitors[selector];
      visitors[selector] = before
        ? (node) => {
            before(node);
            report(node);
          }
        : report;
    }
    return visitors;
  },
};

export default {
  meta: { name: "restricted-syntax" },
  rules: { "no-restricted-syntax": noRestrictedSyntax },
};
