// The fake engine's Auto Review rules (auto_review.*): none until a test or the user adds them, kept as the engine keeps them (spaces collapsed, the same words in one
// list kept once, 20 at most in each list, a rule saved here from Settings, each list oldest first).
import type {
  AutoReviewRule,
  AutoReviewRuleKind,
  AutoReviewSettings,
} from "../../src/contract/generated";
import type { FakeEngine } from "./fake-engine";

const INVALID_PARAMS = -32602;
const INTERNAL_ERROR = -32603;
// The engine's `MOST_RULES` and its refusal of one more (`RulesFull`).
const MOST_RULES = 20;
const LIST_NAMES: Record<AutoReviewRuleKind, string> = {
  allow_automatically: "Allow automatically",
  ask_first: "Ask first",
};
const full = (kind: AutoReviewRuleKind) =>
  `You already have ${MOST_RULES} ${LIST_NAMES[kind]} rules, the most there can be. Remove or reword one first.`;

export class FakeAutoReview {
  /** Every rule, oldest first. */
  rules: AutoReviewRule[] = [];
  /** Set to fail every change with this reason, as an engine that can't save does. */
  refusal: string | null = null;
  private made = 0;

  /** A rule as if the user had saved it before, from `source`. */
  seed(text: string, kind: AutoReviewRuleKind, source: AutoReviewRule["source"] = "settings") {
    this.made += 1;
    this.rules.push({ id: `rule-${this.made}`, text, kind, source, created_at: this.made });
  }

  readonly handlers: Pick<
    FakeEngine["handlers"],
    | "auto_review.read"
    | "auto_review.add_rule"
    | "auto_review.edit_rule"
    | "auto_review.remove_rule"
  > = {
    "auto_review.read": (_params, { answer }) => answer(this.settings()),
    "auto_review.add_rule": ({ text, kind }, { answer, refuse }) => {
      const words = text.replace(/\s+/g, " ").trim();
      if (this.refusal) return refuse({ code: INTERNAL_ERROR, message: this.refusal });
      if (!words) return refuse({ code: INVALID_PARAMS, message: "A rule needs words." });
      const list = this.rules.filter((rule) => rule.kind === kind);
      if (!list.some((rule) => rule.text === words)) {
        if (list.length >= MOST_RULES) return refuse({ code: INVALID_PARAMS, message: full(kind) });
        this.seed(words, kind);
      }
      answer(this.settings());
    },
    "auto_review.edit_rule": ({ rule_id, text, kind }, { answer, refuse }) => {
      const words = text.replace(/\s+/g, " ").trim();
      const rule = this.rules.find((each) => each.id === rule_id);
      if (this.refusal) return refuse({ code: INTERNAL_ERROR, message: this.refusal });
      if (!words || !rule) return refuse({ code: INVALID_PARAMS, message: "That rule is gone." });
      const into = this.rules.filter((each) => each.kind === kind).length;
      if (rule.kind !== kind && into >= MOST_RULES)
        return refuse({ code: INVALID_PARAMS, message: full(kind) });
      rule.text = words;
      rule.kind = kind;
      answer(this.settings());
    },
    "auto_review.remove_rule": ({ rule_id }, { answer, refuse }) => {
      if (this.refusal) return refuse({ code: INTERNAL_ERROR, message: this.refusal });
      this.rules = this.rules.filter((rule) => rule.id !== rule_id);
      answer(this.settings());
    },
  };

  private settings(): AutoReviewSettings {
    const of = (kind: AutoReviewRuleKind) =>
      this.rules.filter((rule) => rule.kind === kind).map((rule) => structuredClone(rule));
    return {
      allow_automatically: of("allow_automatically"),
      ask_first: of("ask_first"),
    };
  }
}
