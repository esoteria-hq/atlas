// The order `Start something` lists an area's starts in (A-R12), one rule for the area page and the
// Work page's area cards: pinned, new, used, then the table's (starter-order.ts), from the engine's
// read of the area's starts (area-starts.ts).
import { useState } from "react";
import { useDocuments } from "../../api/documents";
import { isNewStart, useAreaStarts, usePinStart } from "./area-starts";
import type { Area, ListedStarter } from "./areas";
import { lastUsedAt, orderStarters } from "./starter-order";

export function useStartOrder(
  area: Pick<Area, "id" | "starters">,
  starters: readonly ListedStarter[],
) {
  const starts = useAreaStarts(area);
  const togglePin = usePinStart(area.id);
  const documents = useDocuments().data?.documents ?? [];
  // What counts as new is judged once per visit, so a start never changes under the user.
  const [visitStartedAt] = useState(() => Date.now());
  const isNew = (id: string) => isNewStart(starts, id, visitStartedAt);
  const ordered = orderStarters(starters, {
    pinned: starts.pinned,
    isNew,
    usedAt: (one) => lastUsedAt(one, starts.lastUsedAt, documents),
  });
  return { ordered, pinned: starts.pinned, togglePin, isNew };
}
