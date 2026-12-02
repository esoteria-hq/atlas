// A disconnect, held thirty seconds with Undo (old Atlas apps/desktop/src/renderer/views/atlas/
// ConnectorsSheet.tsx `DisconnectSheet`'s press, ConnectorsConnected.tsx's Undo; old Atlas
// ADR-1782): nothing reaches Atlas until the window runs out, and each step says what happened.
import { useQueryClient } from "@tanstack/react-query";
import { type Connector, CONNECTORS_KEY } from "../../api/connectors";
import { useSources } from "../../api/sources";
import { toast, toastWithUndo } from "../../components/toast";
import { attempt } from "../../lib/attempt";
import { useConnectorsStore } from "../../store/connectors";
import { HELD_FOR } from "./connector-words";

export function useDisconnect() {
  const held = useConnectorsStore();
  const sources = useSources();
  const queries = useQueryClient();
  const undo = (c: Connector) => {
    if (held.undo(c.id)) toast(`${c.name} stays connected. Nothing was deleted.`);
  };
  return {
    /** Holds the disconnect; when it goes, `again` is the toast's way back to connecting it. */
    disconnect: (c: Connector, again: () => void) => {
      const fire = async () => {
        const gone = await attempt(sources.disconnect(c.id));
        if (gone.ok)
          toast(`${c.name} disconnected. Nothing it already read is deleted.`, {
            action: { label: "Connect again", onClick: again },
          });
        else toast(`Atlas could not disconnect ${c.name}, so it is still connected.`);
        void queries.invalidateQueries({ queryKey: CONNECTORS_KEY });
      };
      if (!held.hold(c.id, fire)) return;
      toastWithUndo(`Disconnecting ${c.name}. It goes in ${HELD_FOR}.`, {
        label: `Disconnect ${c.name}`,
        run: () => undo(c),
      });
    },
    undo,
  };
}
