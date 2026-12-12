import { EngineClient } from "../../desktop/src/shared/engine-client";
import type { KeyStore } from "../../desktop/src/shared/request-keys";
import { serverAddress } from "./server-address";

export {
  EngineClient,
  EngineError,
  answerOf,
  type SocketConnectionState,
} from "../../desktop/src/shared/engine-client";
export type { KeyStore } from "../../desktop/src/shared/request-keys";

type MobileConnection = {
  serverUrl: string;
  token: string;
  randomUUID: () => string;
  keyStore?: KeyStore | null;
};

/** Keep one client across background/foreground transitions so start() replays missed events.
 * Switching profiles requires a new client and a separate store of request keys. */
export function createMobileEngine({
  serverUrl,
  token,
  randomUUID,
  keyStore,
}: MobileConnection): EngineClient {
  const url = serverAddress(serverUrl).replace(/^http/, "ws") + "/ws";
  if (!/^[A-Za-z0-9._~-]+$/.test(token)) throw new Error("Enter a valid Atlas connection code.");
  return new EngineClient({
    address: async () => ({ url, token }),
    randomUUID,
    keyStore,
  });
}
