// Which area a thing belongs to: the `area` the engine puts on it, decided once for the chat the
// work is in (atlas/store/work_area_rules.py). An area the desktop does not know reads as none. An
// area's apps are the connectors whose business category it holds.
import type { TrailEntry } from "../../api/trail";
import type { Need } from "../../api/needs";
import type { RoutineSuggestion } from "../../api/routines";
import { type Category, connectorCategory } from "../connectors";
import type { Connector } from "../../api/connectors";
import { AREAS, type AreaId, isAreaId } from "./areas";

/** The engine's own area value, read defensively: absent is null; one the desktop does not
 * know is null too, so the thing shows where it shows today. */
function engineAreaValue(area: unknown): AreaId | null {
  if (area === undefined || area === null) return null;
  if (isAreaId(area)) return area;
  if (import.meta.env.DEV)
    console.info(`Atlas sent an area the desktop does not know: ${String(area)}`);
  return null;
}

function engineArea(thing: object): AreaId | null {
  return engineAreaValue((thing as { area?: unknown }).area);
}

/** The area whose apps hold `category`, in table order; null when none does. */
export function areaOfCategory(category: Category | null): AreaId | null {
  if (!category) return null;
  return AREAS.find((area) => area.apps.includes(category))?.id ?? null;
}

export function areaOfConnector(connector: Connector): AreaId | null {
  return areaOfCategory(connectorCategory(connector));
}

/** The area of something on Needs you: its card's, or Atlas's own work's. */
export function areaOfNeed(need: Need): AreaId | null {
  return engineArea(need.from === "approval" ? need.part.card : need.work);
}

/** The area of a Trail record. */
export const areaOfAct = (record: TrailEntry): AreaId | null =>
  engineAreaValue(record.attribution?.area);

/** The area a routine suggestion belongs to. */
export const areaOfSuggestion = (suggestion: RoutineSuggestion): AreaId | null =>
  engineArea(suggestion);

/** What needs the user in `area`: the one rule an area page, its card on the Work page and its
 * row in the rail all count by. A held card is part of its blocker and is not counted, as
 * everywhere. */
export function needsIn(area: AreaId, needs: readonly Need[]): Need[] {
  return needs.filter((need) => !need.heldBy && areaOfNeed(need) === area);
}

export function stoppedIn(area: AreaId, needs: readonly Need[]): number {
  return needsIn(area, needs).filter((need) => need.when === "now").length;
}
