// The app a start waits on, and where Connectors opens for it: on the app it names, else on its
// kind.
import { type Connector, connectorId } from "../../api/connectors";
import { connectorCategory } from "../connectors";
import type { ListedStarter, Starter } from "./areas";

export const connectorsAt = (starter: Pick<Starter, "app" | "needs">) =>
  starter.app ? { id: starter.app } : starter.needs ? { tab: starter.needs } : undefined;

/** The app a start works in: the one it names, else one of its kind that is on or it waits for. */
export function appOfStart(
  starter: Pick<ListedStarter, "app" | "needs" | "needsName">,
  connectors: readonly Connector[],
): Connector | null {
  if (starter.app) return connectors.find((c) => connectorId(c) === starter.app) ?? null;
  if (!starter.needs) return null;
  const ofKind = connectors.filter((c) => connectorCategory(c) === starter.needs);
  return (
    ofKind.find((c) => c.status === "on") ??
    ofKind.find((c) => c.name === starter.needsName) ??
    null
  );
}
