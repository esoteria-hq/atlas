// Re-probe absent engine methods on reconnect and refresh queries once a self-hosted engine
// finishes updating, leaving Finance's money picture untouched.
import type { QueryClient } from "@tanstack/react-query";
import type { EngineClient } from "../../../shared/engine-client";
import { useEngineUpgradeRefresh } from "../../store/self-hosting";
import { forgetAbsent } from "../make/served";

export function useEngineUpgradeSync(
  engine: EngineClient,
  queries: QueryClient,
  onUpgrade?: () => void,
): void {
  useEngineUpgradeRefresh(engine, queries, forgetAbsent, onUpgrade);
}
