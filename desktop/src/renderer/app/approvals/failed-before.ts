// A returned card's reminder as the window draws it (FIX-SPEC-QUEUE Q3): the mark and its words
// are read in `failed-before-mark.ts`, with no hook, so the card groups and the needs list can read
// them too; this adds what the card needs from the window's state.
import type { ApprovalCard } from "../../../contract/generated";
import { useConnectors } from "../../api/connectors";
import { useCustomMcp } from "../../api/custom-mcp";
import { useHeldBy } from "./card-voice";
import { failedBeforeWords } from "./failed-before-mark";

export {
  type FailedBefore,
  failedBeforeOf,
  failedBeforeWords,
  yesNowKey,
} from "./failed-before-mark";

/** A returned card's reminder (FIX-SPEC-QUEUE Q3), saying what it waits on while its connection
 * is lost again (Q-R10), in a chat too. */
export function useFailedBefore(card: ApprovalCard): string | null {
  const read = useConnectors();
  const customs = useCustomMcp();
  const waitsOn = useHeldBy(card)?.app.name ?? null;
  return failedBeforeWords(card, read.data?.connectors ?? [], {
    readAt: read.dataUpdatedAt / 1000,
    waitsOn,
    customs: {
      connections: customs.data?.connections ?? [],
      readAt: customs.dataUpdatedAt / 1000,
    },
  });
}
