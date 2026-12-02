// An email or Slack draft card's menu: Grok's Send without a draft (`approval.drafts_off`), after
// which the engine sends that account's next message with no draft card after Auto Review. The
// card itself still waits for the user's Send, and hears its new state as approval.update, as
// every client does; a refusal comes back as words to show. Allow these recipients goes with the
// Send itself (`allow_recipients`); the sentence it will save, for the recipients typed, is the
// engine's (`approval.send_rule`).
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import type { ApprovalCard, ApprovalSendRuleResult, EmailEdits } from "../../contract/generated";
import type { CardEdits } from "../store/chat";
import { reason } from "../../shared/engine-client";
import { useEngine } from "./engine-context";

export function useDraftMenu(cardId: string): {
  sendWithoutDraft: () => void;
  /** Why the last choice didn't land; null once one does. */
  problem: string | null;
} {
  const engine = useEngine();
  const [problem, setProblem] = useState<string | null>(null);
  const sendWithoutDraft = () => {
    setProblem(null);
    engine
      .once("approval.drafts_off", { approval_id: cardId })
      .catch((error: unknown) => setProblem(`Atlas couldn't change that. ${reason(error)}`));
  };
  return { sendWithoutDraft, problem };
}

/** The sentence Allow these recipients would save for `card` sent to the recipients the user typed
 * on it (`edits`), as the engine words it (`approval.send_rule`, the same builder a Send uses); the
 * card's own `draft_rule` while none were changed. Read only while `asked`; `rule` null, with the
 * engine's `why_not`, when it would save none; undefined until first read. */
export function useRecipientsRule(
  card: ApprovalCard,
  edits: CardEdits,
  asked: boolean,
): ApprovalSendRuleResult | undefined {
  const engine = useEngine();
  const typed: EmailEdits = {
    ...("to" in edits && edits.to ? { to: edits.to } : {}),
    ...("cc" in edits && edits.cc ? { cc: edits.cc } : {}),
    ...("bcc" in edits && edits.bcc ? { bcc: edits.bcc } : {}),
  };
  const changed = Object.keys(typed).length > 0;
  const read = useQuery({
    queryKey: ["send-rule", card.id, card.content_revision ?? 1, typed],
    queryFn: () => engine.request("approval.send_rule", { approval_id: card.id, edits: typed }),
    enabled: asked && changed,
    placeholderData: keepPreviousData,
  });
  return changed ? read.data : { rule: card.draft_rule ?? null };
}
