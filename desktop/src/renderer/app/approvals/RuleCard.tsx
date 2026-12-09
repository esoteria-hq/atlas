// An "Add rule?" card's body: the Auto Review rule the user said in chat, as it would stand.
import type { AutoReviewRuleKind, RuleChange } from "../../../contract/generated";
import { Lines, QUIET } from "./card-parts";

export const LIST_NAMES: Readonly<Record<AutoReviewRuleKind, string>> = {
  allow_automatically: "Allow automatically",
  ask_first: "Ask first",
};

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
    <div className="flex flex-col gap-2">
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
        className={`m-0 rounded-inset bg-paper px-3 py-2 text-body whitespace-pre-wrap text-ink-2 [overflow-wrap:anywhere]${rule.action === "remove" ? " line-through" : ""}`}
      >
        {rule.text}
      </p>
      {done && <p className={QUIET}>{doneLine(rule)}</p>}
    </div>
  );
}
