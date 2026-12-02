// The main window's one engine client, for what speaks to the engine itself rather than through
// the chat stores (the rep's connections).
import { createContext, use } from "react";
import type { EngineClient } from "../../shared/engine-client";

export const EngineContext = createContext<EngineClient | null>(null);

export function useEngine(): EngineClient {
  const engine = use(EngineContext);
  if (!engine) throw new Error("useEngine needs the main window's EngineContext");
  return engine;
}
