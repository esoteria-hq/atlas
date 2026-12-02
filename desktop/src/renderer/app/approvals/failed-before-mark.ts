// A card whose send its connection turned back, because the connection needed reconnecting,
// returned to waiting (FIX-SPEC-QUEUE Q3, Q-R8 to Q-R10; V17 the Grok Bot way): it comes up as a
// reminder that it didn't go, asking for the yes again. The engine marks it
// `failed_before: { at, connection_id }` and never sends on the old yes
// (atlas/store/returned_cards.py).
//
// What reads the mark and words it, with no hook and no store: the card groups and the needs list
// read it too, and stay free of the window's state (`failed-before.ts` holds the hook).
import { type ApprovalCard, KIND_FACTS, type McpConnectionView } from "../../../contract/generated";
import type { Connector } from "../../api/connectors";
import { outcomeOf } from "./card-outcome";

export interface FailedBefore {
  at: number;
  connectionId: string;
}

/** The engine's mark on a waiting card, or null: only on a card still waiting. */
export function failedBeforeOf(card: ApprovalCard): FailedBefore | null {
  const mark = card.failed_before;
  if (card.status !== "pending" || !mark) return null;
  return { at: mark.at, connectionId: mark.connection_id };
}

/** The custom connections as the window last read them, and when (in seconds). */
export interface CustomsRead {
  connections: readonly McpConnectionView[];
  readAt: number;
}

/** The reminder's one line (Q-R8). A draft says "This" and the engine's own word for a yes that
 * didn't go (`Didn't send`, `Didn't book`), then the connection back by name. A held action says
 * what it waits on while its connection is lost again ("Waiting until you reconnect Company
 * CRM."), then that its yes now runs it (ESO-536: "This failed." beside Allow once now read as if
 * nothing could be done). "Back" is said only while it is true (Q-R10): not when the connection
 * can't be found, nor while the card waits on it again (`waitsOn`, its name), nor from
 * connections read (`readAt`, `customs.readAt`, in seconds) before the card came back, which
 * still list the connection as it was before the send (V18). Null for a card with no mark. */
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
    ? `${back} is back. ${yesNowKey(card.yes_word)} runs it.`
    : `${first} ${back} is back.`;
}

/** The name of the connection the mark names, from a read made after the card came back. */
function backOf(
  mark: FailedBefore,
  connectors: readonly Connector[],
  readAt: number,
  customs: CustomsRead | undefined,
): string | null {
  const tile = connectors.find((connector) => connector.id === mark.connectionId);
  if (tile) return readAt >= mark.at ? tile.name : null;
  const custom = customs?.connections.find((connection) => connection.id === mark.connectionId);
  return custom && customs && customs.readAt >= mark.at ? custom.name : null;
}

/** The returned card's main key: its yes key as it reads, then " now" ("Send now"). */
export const yesNowKey = (yes: string): string => `${yes} now`;
