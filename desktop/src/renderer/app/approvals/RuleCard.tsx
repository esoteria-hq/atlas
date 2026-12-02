// An "Add rule?" card's body (Grok's ProposeRuleChange): the Auto Review rule the user said in chat,
// its exact sentence and its list, and on an update the rule as it stands. Its yes (Add rule,
// Update rule, Remove rule) is the only thing that saves it; once saved it says where it now is.
// It takes no edits: a different sentence is asked of Atlas in words.
import type { AutoReviewRuleKind, RuleChange } from "../../../contract/generated";
import { Lines, QUIET } from "./card-parts";

export const LIST_NAMES: Readonly<Record<AutoReviewRuleKind, string>> = {
  allow_automatically: "Allow automatically",
  ask_first: "Ask first",
};

/** What the click did, said plainly on the card once it went. */
function doneLine(rule: RuleChange): string {
  switch (rule.action) {
    case "add":
      return `Added to ${LIST_NAMES[rule.kind]}. It's in Settings → Auto-review.`;
    case "update":
      return "Updated. It reads so in Settings → Auto-review.";
    case "remove":
      return `Removed from ${LIST_NAMES[rule.kind]} in Settings → Auto-review.`;
    default: {
      const _exhaustive: never = rule.action;
      return _exhaustive;
    }
  }
}

export function RuleShown({ rule, done }: { rule: RuleChange; done: boolean }) {
  const before = rule.before;
  return (
    <div className="flex flex-col gap-1">
      <Lines
        lines={[
          [
            "List",
            before && before.kind !== rule.kind
              ? `${LIST_NAMES[before.kind]} → ${LIST_NAMES[rule.kind]}`
              : LIST_NAMES[rule.kind],
          ],
          ["Now", before ? <span className="text-ink-3">{before.text}</span> : null],
        ]}
      />
      <p
        className={
          rule.action === "remove"
            ? "mt-2 whitespace-pre-wrap line-through"
            : "mt-2 whitespace-pre-wrap"
        }
      >
        {rule.text}
      </p>
      <p className={QUIET}>{done ? doneLine(rule) : "Nothing is saved until you press it."}</p>
    </div>
  );
}
