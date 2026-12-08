// What a line that says Atlas has no AI to run on names: the choices Settings › Language offers
// here.
import type { ModelKeyView } from "../contract/generated";

export type HeldOn = "no-ai" | "subscription" | "key";

export function heldOn({ use, plan }: Pick<ModelKeyView, "use" | "plan">): HeldOn {
  if (use === "claude-subscription" || use === "chatgpt-subscription") return "subscription";
  return plan === null && (use === "needs-key" || use === "key-refused") ? "no-ai" : "key";
}

export const NO_AI = {
  title: "Atlas has no AI to run on yet",
  choices:
    "Choose your Claude or ChatGPT subscription, or add your own AI key, in Settings › Language.",
};
