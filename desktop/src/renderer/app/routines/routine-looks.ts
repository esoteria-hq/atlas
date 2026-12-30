// The icon and the ink a routine wears, on its card and on every one of its runs: Atlas's own mark
// for it, the one for what it makes, or its work area's.
import type { Routine } from "../../api/routines";
import type { IconName } from "../../components/icon";
import { areaById } from "../work";
import { iconFor, looksOf } from "./looks";
import type { Looks } from "./runs-ahead";

export function routineLooks(r: Routine, own?: IconName): Looks {
  const area = r.display?.area ? areaById(r.display.area)?.icon : undefined;
  return looksOf(r.display?.icon ?? own ?? iconFor(r.name, r.does) ?? area ?? "repeat");
}
