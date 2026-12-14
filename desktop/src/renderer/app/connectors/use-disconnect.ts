// Disconnect a built-in connector immediately once the user confirms in `DisconnectSheet`.
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { type Connector, CONNECTORS_KEY, type WhatItRead } from "../../api/connectors";
import { useConnectorsApi } from "../../api/engine-connectors";
import { HEALTH_KEY } from "../../api/health";
import { toast } from "../../components/toast";
import { attempt } from "../../lib/attempt";

export function useDisconnect() {
  const connectorsApi = useConnectorsApi();
  const queries = useQueryClient();
  const [busy, setBusy] = useState(false);
  const disconnect = async (c: Connector, again: () => void, read: WhatItRead = "keep") => {
    if (busy) return false;
    setBusy(true);
    const gone = await attempt(connectorsApi.disconnect(c.id, read));
    void Promise.all([
      queries.invalidateQueries({ queryKey: CONNECTORS_KEY }),
      queries.invalidateQueries({ queryKey: HEALTH_KEY }),
    ]);
    setBusy(false);
    if (gone.ok) {
      toast(
        read === "delete"
          ? `${c.name} disconnected, and Atlas deleted what it read from it.`
          : `${c.name} disconnected. Nothing it already read is deleted.`,
        { action: { label: "Connect again", onClick: again } },
      );
      return true;
    }
    toast(`Atlas could not disconnect ${c.name}, so it is still connected.`);
    return false;
  };
  return { busy, disconnect };
}
