// What a thing that needs the user wears: its icon, its app's logo and its ink.
import type { ReactNode } from "react";
import { liveTasks, needingCardsOf, waitsOnRep } from "../../api/executions";
import type { Need } from "../../api/needs";
import { AppPlate, logoIdOf } from "../approvals/app-logo";
import type { IconName } from "../../components/icon";
import type { Light } from "../../lib/lights";
import { ICON } from "../approvals/card-icons";
import { resultIcon, resultLight, workLogo } from "../cards/result-mark";
import { inkOf } from "./NeedTile";
import { stuckIcon } from "../cards/stuck-icon";

/** The icon a thing wears, the same in every list and on its open card. */
export function needIcon(need: Need): IconName {
  if (need.from === "approval") return ICON[need.part.card.kind];
  const { work } = need;
  if (need.kind === "answer") return "help";
  if (work.stuck) return stuckIcon(work.stuck.fix, work.task.wait_reason);
  if (work.secure_forms?.some((form) => form.state === "waiting" || form.state === "uncertain"))
    return "lock";
  const waits = liveTasks(work).find((task) => waitsOnRep(task, work))?.wait_reason;
  if (waits === "sign-in") return stuckIcon("take_over", waits);
  return needingCardsOf(work).length ? stuckIcon("continue", waits ?? null) : resultIcon(work);
}

/** The app's logo, as its card wears it; none for a kind its icon says. */
export function needLogo(need: Need): string | null {
  if (need.from === "approval") return logoIdOf(need.part.card);
  return need.kind === "answer" ? null : workLogo(need.work);
}

export function markOf(need: Need, deep: boolean): ReactNode {
  const logo = needLogo(need);
  return logo ? <AppPlate id={logo} light={needLight(need)} deep={deep} /> : undefined;
}

/** The ink its card wears. */
export const needLight = (need: Need): Light =>
  need.from === "work" && !need.work.stuck ? resultLight(need.work) : inkOf(needIcon(need));
