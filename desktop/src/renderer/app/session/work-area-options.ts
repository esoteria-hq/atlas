// Work area metadata shared by the chat rail menu and the open chat header picker.
import type { SessionSetAreaParams } from "../../../contract/generated";
import type { IconName } from "../../components/icon";

type WorkAreaId = NonNullable<SessionSetAreaParams["area"]>;

export const NO_AREA = "none";

export const WORK_AREA_META: Record<WorkAreaId, { label: string; icon: IconName }> = {
  sales: { label: "Sales", icon: "sales" },
  marketing: { label: "Marketing", icon: "marketing" },
  finance: { label: "Finance", icon: "finance" },
  operations: { label: "Operations", icon: "ops" },
  make: { label: "Make", icon: "pen" },
};

export const WORK_AREA_ORDER: readonly WorkAreaId[] = [
  "sales",
  "marketing",
  "finance",
  "operations",
  "make",
];

export function isWorkArea(value: string): value is WorkAreaId {
  return Object.hasOwn(WORK_AREA_META, value);
}
