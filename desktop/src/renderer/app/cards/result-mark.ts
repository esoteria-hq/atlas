// The icon and the ink a thing Atlas found wears: one answer for its leaf on Home, its tile on
// Needs you and its open card, so it is the same thing in each.
import type { ExecutionCard } from "../../../contract/generated";
import { aboutWords } from "../../components/card-frame";
import type { IconName } from "../../components/icon";
import { lightOfIcon } from "../../components/icon-light";
import { logoFiled } from "../approvals/app-logo";
import type { Light } from "../../lib/lights";

export function resultIcon(work: ExecutionCard): IconName {
  const source = (aboutWords(work) ?? "").toLowerCase();
  if (source.includes("mail") || source.includes("outlook")) return "mail";
  if (source.includes("slack") || source.includes("message")) return "chat";
  if (source.includes("calendar")) return "cal";
  if (work.origin.kind === "routine") return "repeat";
  return "doc";
}

/** The app a piece of Atlas's work came from or is stopped on, by its logo, when Atlas holds
 * one. */
export function workLogo(work: ExecutionCard): string | null {
  const lost = work.stuck?.fix === "connect" ? work.stuck.connector : null;
  return logoFiled(lost ?? work.about?.item?.app);
}

/** It names a move of the user's, or follows an item stopped on them. */
const isYourMove = (work: ExecutionCard): boolean =>
  !!work.your_move || /^blocked$/i.test(work.about?.item?.state ?? "");

/** Gold while it is the user's move, else its icon's own. */
export const resultLight = (work: ExecutionCard): Light =>
  isYourMove(work) ? "amber" : (lightOfIcon(resultIcon(work)) ?? "lake");
