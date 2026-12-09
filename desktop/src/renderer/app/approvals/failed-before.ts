// A returned card's reminder as the window draws it, with what the card needs from the window.
import type { ApprovalCard } from "../../../contract/generated";
import { useConnectors } from "../../api/connectors";
import { useCustomMcp } from "../../api/custom-mcp";
import { useHeldBy } from "./card-voice";
import { failedBeforeWords } from "../../api/failed-before-mark";

export {
  type FailedBefore,
  failedBeforeOf,
  failedBeforeWords,
  yesNowKey,
} from "../../api/failed-before-mark";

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
