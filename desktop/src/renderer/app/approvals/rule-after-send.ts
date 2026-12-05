// What became of the rule a draft's Send carried, or the person a text's Always allow carried.
import type { ApprovalCard } from "../../../contract/generated";

/** Null while the send goes, or when the card carried neither. */
export function ruleAfterSend(
  card: Partial<Pick<ApprovalCard, "allowed_recipient_outcome" | "draft_rule_outcome">>,
): string | null {
  const person = card.allowed_recipient_outcome;
  if (person && person !== "on_send") return PERSON_AFTER_SEND[person];
  const outcome = card.draft_rule_outcome;
  return outcome && outcome !== "on_send" ? RULE_AFTER_SEND[outcome] : null;
}

const RULE_AFTER_SEND = {
  added: "Added to your Allow rules",
  not_sent: "Not added to your Allow rules, as it didn't send",
  not_saved: "Not added: your Allow rules are full",
} as const;

const PERSON_AFTER_SEND = {
  added: "Added to your allowed recipients",
  not_sent: "Not added to your allowed recipients, as it didn't send",
} as const;
