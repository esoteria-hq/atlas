// A returned card's mark (`failed_before`) and its reminder's words, read with no hook or store.
import { type ApprovalCard, KIND_FACTS, type McpConnectionView } from "../../contract/generated";
import { outcomeOf } from "../../shared/card-outcome";
import { yesKey } from "../../shared/yes-key";
import type { Connector } from "./connectors";

interface FailedBeforeMark {
  at: number;
  connectionId: string;
}

/** The engine's mark, only on a card still waiting; else null. */
export function failedBeforeOf(card: ApprovalCard): FailedBeforeMark | null {
  if (card.lifecycle.status !== "pending" || !card.lifecycle.failed_before) return null;
  const mark = card.lifecycle.failed_before;
  return { at: mark.at, connectionId: mark.connection_id };
}

/** The custom connections as the window last read them, and when (in seconds). */
export interface CustomsRead {
  connections: readonly McpConnectionView[];
  readAt: number;
}

/** The reminder's one line; "back" only from connections read after the card came back (`readAt`,
 * in seconds). Null for a card with no mark. */
export function failedBeforeWords(
  card: ApprovalCard,
  connectors: readonly Connector[],
  {
    readAt,
    waitsOn = null,
    customs,
  }: { readAt: number; waitsOn?: string | null; customs?: CustomsRead },
): string | null {
  const mark = failedBeforeOf(card);
  if (!mark) return null;
  const held = KIND_FACTS[card.kind].family === "held_action";
  if (held && waitsOn) return `Waiting until you reconnect ${waitsOn}.`;
  const notWent = outcomeOf(card).yes.not_went;
  const first = `This ${notWent.charAt(0).toLowerCase()}${notWent.slice(1)}.`;
  const back = waitsOn ? null : backOf(mark, connectors, readAt, customs);
  if (!back) return first;
  return held
    ? `${back} is back. ${yesNowKey(yesKey(card))} runs it.`
    : `${first} ${back} is back.`;
}

function backOf(
  mark: FailedBeforeMark,
  connectors: readonly Connector[],
  readAt: number,
  customs: CustomsRead | undefined,
): string | null {
  const tile = connectors.find((connector) => connector.id === mark.connectionId);
  if (tile) return readAt >= mark.at ? tile.name : null;
  const custom = customs?.connections.find((connection) => connection.id === mark.connectionId);
  return custom && customs && customs.readAt >= mark.at ? custom.name : null;
}

export const yesNowKey = (yes: string): string => `${yes} now`;
