// Which of the user's apps a failed approval card acted through, when the engine lists that app's
// connection as needing the user (`connection.list`: needs reconnecting): the clear fix for the
// failure, which the card offers as its main key ("Reconnect Slack") beside Try again
// (.scratch/home-today-output/issues/05-card-state-in-the-pill.md). The engine sends a failure's
// reason only as words, so a lost connection is read from the connections it already lists: the
// app tiles, and the custom connections, which no tile holds.
import { type ApprovalCard, KIND_FACTS, type McpConnectionView } from "../../../contract/generated";
import { type Connector, useConnectors } from "../../api/connectors";
import { customLost, useCustomMcp } from "../../api/custom-mcp";

/** The app a card acts in by name, for the kinds that name it. */
export const appOf = (card: ApprovalCard): string | undefined =>
  card.tool_action?.app ??
  card.crm?.crm ??
  card.auto_review?.app ??
  card.finance?.app ??
  card.purchase?.app ??
  card.spend?.app ??
  card.app_action?.app ??
  card.app_launch?.app;

/** The connection the card acted through: for a kind that acts in the user's own account (its
 * address the card's account), one of its providers' and the account it acts as (a Slack or CRM
 * connection reads as "{address} in {workspace}"), else the app it names. */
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

/** The app a failed card's fix brings back, and how: Reconnect a connection that needs the user,
 * or Connect an app the card acted through that has no connection left at all (live 2026-11-06:
 * "Slack isn't connected any more" offered only Try again, which can't work until it is back). */
export interface LostApp {
  app: LostConnection;
  fix: "Reconnect" | "Connect";
}

/** The connection a fix opens on Connectors (`id`, a connection's or an app's), the app it is of
 * (`connector`: "slack", "custom_mcp") and its name as the user knows it. */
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

/** The kind's app as its tile on Connectors, when none of its connections is left. */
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

/** The lost custom connection a card acted through: the one it names as its app ("Company CRM"). */
function lostCustomOf(
  card: ApprovalCard,
  customs: readonly McpConnectionView[],
): LostConnection | null {
  const app = appOf(card)?.toLowerCase();
  const lost = customs.find((each) => customLost(each) && each.name.toLowerCase() === app);
  return lost ? { id: lost.id, connector: "custom_mcp", name: lost.name } : null;
}

/** The app whose lost connection a failed card acted through, among the app tiles and the custom
 * connections; null when none is lost. */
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

/** The app a stuck card's fix brings back, from the connections the engine lists now. */
export function useLostApp(card: ApprovalCard | null): LostApp | null {
  const connectors = useConnectors().data?.connectors;
  const customs = useCustomMcp().data?.connections;
  return card && connectors ? lostAppOf(card, connectors, customs) : null;
}
