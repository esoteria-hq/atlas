// What a line that says Atlas has no AI to run on names: the choices Settings › Model offers on
// this Atlas. With no gateway naming a plan and no working key or subscription, that is the user's
// Claude or ChatGPT subscription or their own key; on a subscription chosen that can't run, the
// engine's words name it and what fixes it; anywhere else (the Own-key plan), the user's key.
import type { ModelKeyView } from "../contract/generated";

export type HeldOn = "no-ai" | "subscription" | "key";

export function heldOn({ use, plan }: Pick<ModelKeyView, "use" | "plan">): HeldOn {
  if (use === "claude-subscription" || use === "chatgpt-subscription") return "subscription";
  return plan === null && (use === "needs-key" || use === "key-refused") ? "no-ai" : "key";
}

export const NO_AI = {
  title: "Atlas has no AI to run on yet",
  choices:
    "Choose your Claude or ChatGPT subscription, or add your own AI key, in Settings › Model.",
};
