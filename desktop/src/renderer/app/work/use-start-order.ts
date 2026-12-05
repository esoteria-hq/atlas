// The order `Start something` lists an area's starts in (A-R12), one rule for the area page and the
// Work page's area cards: pinned, new, used, then the table's (starter-order.ts).
import { useState } from "react";
import { useDocuments } from "../../api/documents";
import type { Area, ListedStarter } from "./areas";
import type { StartedHere } from "./started-here";
import { useStarterNew } from "./starter-new";
import { lastUsedAt, orderStarters } from "./starter-order";
import { useStarterPins } from "./starter-pins";

export function useStartOrder(
  area: Pick<Area, "id">,
  starters: readonly ListedStarter[],
  started: readonly StartedHere[],
) {
  const pins = useStarterPins(area.id);
  const documents = useDocuments().data?.documents ?? [];
  // What counts as new is judged once per visit, so a start never changes under the user.
  const [now] = useState(() => Date.now());
  const starterNew = useStarterNew(
    starters.map((one) => one.id),
    now,
  );
  const ordered = orderStarters(starters, {
    pinned: pins.pinned,
    isNew: starterNew.isNew,
    usedAt: (one) => lastUsedAt(one, started, documents),
  });
  return {
    ordered,
    pinned: pins.pinned,
    togglePin: pins.toggle,
    isNew: starterNew.isNew,
    opened: starterNew.opened,
  };
}
