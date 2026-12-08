// Settings > Coding reads: built-in open-source coding harnesses (OpenCode, Pi), user-configured
// ACP harnesses, installed status on this computer, and quick-fill presets (`coding_harness.read`).
import { queryOptions } from "@tanstack/react-query";
import type { EngineClient } from "../../shared/engine-client";

export const CODING_HARNESSES = ["coding_harnesses"] as const;

export const codingHarnessesQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: CODING_HARNESSES,
    queryFn: () => engine.request("coding_harness.read", {}),
  });
