// The icon stopped work wears, by what the user is asked to do about it: the same on its card and
// in every list of what needs them.
import type { StuckFix } from "../../../contract/generated";
import type { IconName } from "../../components/icon";

export function stuckIcon(fix: StuckFix | "continue", waitReason: string | null): IconName {
  if (fix === "connect") return "key";
  if (fix === "try_again") return "reload";
  // A sign-in is a lock; anything else a page wants of the user is done by their own hand.
  if (fix === "take_over") return waitReason === "sign-in" ? "lock" : "hand";
  return "alert";
}
