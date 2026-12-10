// A disconnect, held thirty seconds with Undo: nothing reaches Atlas until the window runs out.
// Ported from old Atlas apps/desktop/src/renderer/views/atlas/ConnectorsSheet.tsx
// `DisconnectSheet`.
import { useQueryClient } from "@tanstack/react-query";
import { type Connector, CONNECTORS_KEY, type WhatItRead } from "../../api/connectors";
import { useConnectorsApi } from "../../api/engine-connectors";
import { toast, toastWithUndo } from "../../components/toast";
import { attempt } from "../../lib/attempt";
import { useConnectorsStore } from "../../store/connectors";
import { HELD_FOR } from "./connector-words";

export function useDisconnect() {
  const held = useConnectorsStore();
  const connectorsApi = useConnectorsApi();
  const queries = useQueryClient();
  const undo = (c: Connector) => {
    if (held.undo(c.id)) toast(`${c.name} stays connected. Nothing was deleted.`);
  };
  return {
    disconnect: (c: Connector, again: () => void, read: WhatItRead = "keep") => {
      const fire = async () => {
        const gone = await attempt(connectorsApi.disconnect(c.id, read));
        if (gone.ok)
          toast(
            read === "delete"
              ? `${c.name} disconnected, and Atlas deleted what it read from it.`
              : `${c.name} disconnected. Nothing it already read is deleted.`,
            { action: { label: "Connect again", onClick: again } },
          );
        else toast(`Atlas could not disconnect ${c.name}, so it is still connected.`);
        void queries.invalidateQueries({ queryKey: CONNECTORS_KEY });
      };
      if (!held.hold(c.id, fire)) return;
      const going = read === "delete" ? " and deleting what Atlas read" : "";
      toastWithUndo(`Disconnecting ${c.name}${going}. It goes in ${HELD_FOR}.`, {
        label: `Disconnect ${c.name}`,
        run: () => undo(c),
      });
    },
    undo,
  };
}
