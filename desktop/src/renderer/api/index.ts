// The renderer's only way to the engine: its WebSocket JSON-RPC client, on main's settings.
import { type EngineAddress, EngineClient } from "../../shared/engine-client";
export { ASKED_AGAIN_MS } from "../../shared/request-keys";
import { onTheWeb } from "../lib/platform";
import { keptRequestKeys } from "../store/request-keys-kept";

export {
  type SocketConnectionState,
  type EngineAddress,
  EngineClient,
  EngineError,
  NeverReceived,
  NotSentError,
  type EventOf,
  type ProfileEventOf,
  reason,
  ALREADY_DONE,
  AlreadyDone,
  answerOf,
  failureWords,
} from "../../shared/engine-client";

/** A client for the user's engine; it connects on `start()` and stays up until `close()`. Its
 * request keys live in `localStorage`, so a reload or another tab sends an intent under the key
 * it already went under. */
export function createEngineClient(): EngineClient {
  return new EngineClient({ address: engineAddress, keyStore: keptRequestKeys });
}

/** The engine's /ws on the server main read from client.json, over ws:// or wss://; null for a
 * computer not set up or signed out (no key), whose every dial the engine would refuse. The
 * website dials with no key: its cookie carries it. */
async function engineAddress(): Promise<EngineAddress | null> {
  const server = await window.atlas.connection();
  if (!server || (!server.token && !onTheWeb())) return null;
  return { url: server.serverUrl.replace(/^http/, "ws") + "/ws", token: server.token };
}
