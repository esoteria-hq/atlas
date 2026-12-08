// Recognizes the actions that a capsule's drafted card can take from spoken words.
import type { ComposeAppActResult } from "../../contract/generated";
import type { CapsuleDecision } from "../../preload/bridge";

export const decides = (verb: ComposeAppActResult["verb"]): verb is CapsuleDecision =>
  verb === "approve" || verb === "not_now" || verb === "dismiss";

export function cardTakes(act: ComposeAppActResult): boolean {
  if (act.verb === "value") return !!act.amount && act.amount > 0;
  return act.verb === "revise" || act.verb === "forget_figure" || decides(act.verb);
}
