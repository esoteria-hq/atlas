// Which of the user's apps a failed approval card acted through, when its connection needs them.
import { type ApprovalCard, KIND_FACTS, type McpConnectionView } from "../../../contract/generated";
import { type Connector, useConnectors } from "../../api/connectors";
import { customLost, useCustomMcp } from "../../api/custom-mcp";

export const appOf = (card: ApprovalCard): string | undefined =>
  card.tool_action?.app ??
  card.crm?.crm ??
  card.auto_review?.app ??
  card.finance?.app ??
  card.purchase?.app ??
  card.spend?.app ??
  card.app_action?.app ??
  card.app_launch?.app;

function actsThrough(card: ApprovalCard, connector: Connector): boolean {
  const providers = KIND_FACTS[card.kind].accountProviders;
  if (providers.length > 0) {
    const account = connector.account ?? "";
    return (
      providers.includes(connector.connector ?? connector.id) &&
      (account === card.account || account.startsWith(`${card.account} in `))
    );
  }
  const app = appOf(card);
  return !!app && connector.name.toLowerCase() === app.toLowerCase();
}

export interface LostApp {
  app: LostConnection;
  fix: "Reconnect" | "Connect";
}

/** The connection a fix opens on Connectors; `id` is a connection's or an app's. */
export interface LostConnection {
  id: string;
  connector: string;
  name: string;
}

const tileOf = (connector: Connector): LostConnection => ({
  id: connector.id,
  connector: connector.connector ?? connector.id,
  name: connector.name,
});

function goneApp(card: ApprovalCard, connectors: readonly Connector[]): Connector | null {
  const providers = KIND_FACTS[card.kind].accountProviders;
  const byProvider = providers.length > 0;
  const ofKind = (connector: Connector) =>
    byProvider
      ? providers.includes(connector.connector ?? connector.id)
      : connector.name.toLowerCase() === appOf(card)?.toLowerCase();
  if (!byProvider && !appOf(card)) return null;
  const mine = connectors.filter(ofKind);
  if (mine.some((connector) => connector.status === "on" || connector.status === "need"))
    return null;
  return mine.find((connector) => connector.status === "off") ?? null;
}

function lostCustomOf(
  card: ApprovalCard,
  customs: readonly McpConnectionView[],
): LostConnection | null {
  const app = appOf(card)?.toLowerCase();
  const lost = customs.find((each) => customLost(each) && each.name.toLowerCase() === app);
  return lost ? { id: lost.id, connector: "custom_mcp", name: lost.name } : null;
}

/** Null when no connection the card acted through is lost. */
export function lostAppOf(
  card: ApprovalCard,
  connectors: readonly Connector[],
  customs: readonly McpConnectionView[] = [],
): LostApp | null {
  const need = connectors.find(
    (connector) => connector.status === "need" && actsThrough(card, connector),
  );
  if (need) return { app: tileOf(need), fix: "Reconnect" };
  const custom = lostCustomOf(card, customs);
  if (custom) return { app: custom, fix: "Reconnect" };
  const gone = goneApp(card, connectors);
  return gone ? { app: tileOf(gone), fix: "Connect" } : null;
}

export function useLostApp(card: ApprovalCard | null): LostApp | null {
  const connectors = useConnectors().data?.connectors;
  const customs = useCustomMcp().data?.connections;
  return card && connectors ? lostAppOf(card, connectors, customs) : null;
}
