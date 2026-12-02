// Hosted MCP queries share the main window's engine connection and query cache.
import type { EngineClient } from "../../shared/engine-client";
import type { McpConnectionView, McpPresetView, McpStartResult } from "../../contract/generated";
import { useEffect } from "react";
import { queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEngine } from "./engine-context";
import { kept } from "./page-copy";
import { sleep } from "../lib/timers";

export const MCP_KEY = ["custom-mcp"] as const;
export const MCP_CATALOG_KEY = ["mcp-catalog"] as const;

export function useMcpCatalog() {
  const engine = useEngine();
  return useQuery(mcpCatalogQuery(engine));
}

export const mcpCatalogQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: MCP_CATALOG_KEY,
    queryFn: () => engine.request("mcp.catalog", {}),
    refetchInterval: 30_000,
    ...kept,
  });

export function matchesMcpConnection({
  connection,
  find,
  presets,
}: {
  connection: McpConnectionView;
  find: string;
  presets: readonly McpPresetView[];
}) {
  const preset = presets.find((p) => p.id === connection.preset_id);
  return `${connection.name} ${connection.url} ${preset?.name ?? ""}`
    .toLowerCase()
    .includes(find.trim().toLowerCase());
}

export function useCustomMcp() {
  const engine = useEngine();
  const queries = useQueryClient();
  useEffect(
    () =>
      engine.onState((state) => {
        if (state === "open") {
          void queries.invalidateQueries({ queryKey: MCP_KEY });
          void queries.invalidateQueries({ queryKey: MCP_CATALOG_KEY });
        }
      }),
    [engine, queries],
  );
  return useQuery(customMcpQuery(engine));
}

export const customMcpQuery = (engine: EngineClient) =>
  queryOptions({ queryKey: MCP_KEY, queryFn: () => engine.request("mcp.list", {}), ...kept });

/** A custom connection that stopped and needs the user to reconnect it. One this Atlas hasn't
 * switched on ("unavailable") is no fault of theirs. */
export const customLost = (c: McpConnectionView) =>
  c.state !== "connected" && c.state !== "unavailable";

export async function finishMcpSignIn(
  engine: EngineClient,
  setup: McpStartResult,
  signal: AbortSignal,
): Promise<McpStartResult> {
  if (!setup.authorization_url || !setup.sign_in_host)
    throw new Error("The server provided no compatible sign-in page.");
  await window.atlas.openSignIn(setup.authorization_url, {
    provider: "custom_mcp",
    host: setup.sign_in_host,
  });
  const deadline = Date.now() + 3 * 60_000;
  while (!signal.aborted && Date.now() < deadline) {
    const answer = await engine.request("mcp.status", { attempt_id: setup.attempt_id });
    if (answer.problem) throw new Error(answer.problem);
    if (answer.ready) return answer;
    await sleep(1000, signal);
  }
  throw new Error(
    signal.aborted ? "Sign-in cancelled." : "Sign-in timed out. Start again from Connectors.",
  );
}
