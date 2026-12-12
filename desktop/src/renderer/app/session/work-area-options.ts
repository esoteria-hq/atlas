// Work area options for the chat rail menu, derived from the canonical rail table
// (`shell/nav.ts` -> `work/areas.ts`) so area labels live in one place.
import type { SessionSetAreaParams } from "../../../contract/generated";
import type { IconName } from "../../components/icon";
import { WORK } from "../shell/nav";

type WorkAreaId = NonNullable<SessionSetAreaParams["area"]>;

export const NO_AREA = "none";

const WORK_AREA_IDS = new Set<string>(["sales", "marketing", "finance", "operations", "make"]);

export function isWorkArea(value: string): value is WorkAreaId {
  return WORK_AREA_IDS.has(value);
}

interface WorkAreaOption {
  id: WorkAreaId;
  label: string;
  icon: IconName;
}

export const WORK_AREA_OPTIONS: readonly WorkAreaOption[] = WORK.flatMap((place) =>
  isWorkArea(place.section) ? [{ id: place.section, label: place.label, icon: place.icon }] : [],
);
