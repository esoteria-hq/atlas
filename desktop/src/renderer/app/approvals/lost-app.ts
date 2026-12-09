// Which of the user's apps a failed approval card acted through, when its connection needs them.
import type { ApprovalCard } from "../../../contract/generated";
import { useConnectors } from "../../api/connectors";
import { useCustomMcp } from "../../api/custom-mcp";
import { type LostApp, lostAppOf } from "../../api/lost-app";

export { appOf, type LostApp, type LostConnection, lostAppOf } from "../../api/lost-app";

export function useLostApp(card: ApprovalCard | null): LostApp | null {
  const connectors = useConnectors().data?.connectors;
  const customs = useCustomMcp().data?.connections;
  return card && connectors ? lostAppOf(card, connectors, customs) : null;
}
