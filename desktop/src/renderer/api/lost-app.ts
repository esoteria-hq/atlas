// Pure connection-matching helpers for failed approval cards, shared by api/ and app/.
import { type ApprovalCard, KIND_FACTS, type McpConnectionView } from "../../contract/generated";
import { type Connector, connectorId } from "./connectors";
import { customLost } from "./custom-mcp";

export function appOf(card: ApprovalCard): string | undefined {
  const { body } = card;
  switch (body.kind) {
    case "tool.action":
      return body.tool_action.app;
    case "crm.change":
      return body.crm.crm;
    case "auto_review.action":
      return body.auto_review.app;
    case "finance.write":
      return body.finance.app;
    case "finance.buy":
      return body.purchase.app;
    case "credits.spend":
      return body.spend.app;
    case "credits.app_action":
      return body.app_action.app;
    case "app.launch":
      return body.app_launch.app;
    case "email.send":
    case "calendar.change":
    case "google.request":
    case "microsoft.request":
    case "slack.send":
    case "notes.append":
    case "imessage.send":
    case "instantly.send":
    case "browser.send":
    case "sales.quote":
    case "rule.change":
    case "skill.save":
    case "lessons.offer":
    case "mac_app.use":
    case "screen_control.lease":
    case "tool.request":
      return undefined;
  }
}

function actsThrough(card: ApprovalCard, connector: Connector): boolean {
  const providers = KIND_FACTS[card.kind].accountProviders;
  if (providers.length > 0) {
    const account = connector.identity?.account ?? "";
    return (
      providers.includes(connectorId(connector)) &&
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
  connector: connectorId(connector),
  name: connector.name,
});

function goneApp(card: ApprovalCard, connectors: readonly Connector[]): Connector | null {
  const providers = KIND_FACTS[card.kind].accountProviders;
  const byProvider = providers.length > 0;
  const ofKind = (connector: Connector) =>
    byProvider
      ? providers.includes(connectorId(connector))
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
