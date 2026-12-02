// A hosted MCP connection's name, tool refresh and removal; its tools' toggles and levels are its
// action rows (`ConnectorActions`), saved one at a time. Only removal closes its Manage panel.
import { answerOf } from "../../api";
import { useState } from "react";
import { type QueryClient, useQueryClient } from "@tanstack/react-query";
import type { McpConnectionView } from "../../../contract/generated";
import { reason } from "../../api";
import { MCP_KEY } from "../../api/custom-mcp";
import { permissionLevelsKey } from "../../api/permission-levels";
import { useEngine } from "../../api/engine-context";
import type { EngineClient } from "../../../shared/engine-client";
import { attempt } from "../../lib/attempt";

async function manage(
  kind: "save" | "refresh" | "remove",
  engine: EngineClient,
  queries: QueryClient,
  current: McpConnectionView,
  name: string,
  setCurrent: (connection: McpConnectionView) => void,
): Promise<void> {
  if (kind === "save") {
    const answer = await engine
      .once("mcp.update", { connection_id: current.id, name })
      .then(answerOf);
    setCurrent(answer.connection);
  } else if (kind === "refresh") {
    const answer = await engine.once("mcp.refresh", { connection_id: current.id }).then(answerOf);
    setCurrent(answer.connection);
    await queries.invalidateQueries({ queryKey: permissionLevelsKey(current.id) });
  } else {
    await engine.once("mcp.remove", { connection_id: current.id });
  }
  await queries.invalidateQueries({ queryKey: MCP_KEY });
}

export function useMcpManagement(connection: McpConnectionView, onClose: () => void) {
  const engine = useEngine();
  const queries = useQueryClient();
  const [current, setCurrent] = useState(connection);
  const [name, setName] = useState(connection.name);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = async (kind: "save" | "refresh" | "remove") => {
    setBusy(true);
    setError(null);
    const done = await attempt(manage(kind, engine, queries, current, name, setCurrent));
    if (!done.ok) {
      setError(reason(done.error));
      const reread = await attempt(queries.invalidateQueries({ queryKey: MCP_KEY }));
      setBusy(false);
      if (!reread.ok) throw reread.error;
      return;
    }
    if (kind === "remove") onClose();
    setBusy(false);
  };
  return { current, name, setName, busy, error, run };
}
