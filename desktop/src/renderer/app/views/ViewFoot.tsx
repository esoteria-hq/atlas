// Atlas answering for a view: one line under the frame when a change it asked for was refused.
import { useConnectors } from "../../api/connectors";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { useNavigator } from "../../store/nav";
import { useBoxHandles } from "../session/box-handle";
import type { ViewFoot as Foot } from "./view-keeper";
import { ASK_ATLAS, askIn, WAITING_FOR_YES } from "./view-words";

export function ViewFoot({ foot, server }: { foot: Foot; server: string }) {
  const box = useBoxHandles();
  const navigator = useNavigator();
  const connectors = useConnectors().data?.connectors ?? [];
  const named = connectors.filter((each) => each.name.toLowerCase() === server.toLowerCase());
  const lost =
    foot.kind === "no-answer" && named.length === 1 && named[0]?.status === "need"
      ? named[0]
      : null;
  return (
    <div
      role="status"
      className="flex h-11 flex-none items-center gap-2 border-t border-hair-2 px-3 text-meta text-ink-2"
    >
      {foot.kind === "waiting" ? (
        <>
          <Icon name="pause" size="xs" />
          <span className="min-w-0 flex-1 truncate">{WAITING_FOR_YES}</span>
        </>
      ) : (
        <>
          <span className="min-w-0 flex-1 truncate" title={foot.text}>
            {foot.text}
          </span>
          {lost ? (
            <Button
              variant="ghost"
              size="sm"
              onClick={() => navigator.go("connectors", { id: lost.id })}
            >
              Reconnect {lost.name}
            </Button>
          ) : (
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                box?.put(askIn(server));
                box?.focus();
              }}
            >
              {ASK_ATLAS}
            </Button>
          )}
        </>
      )}
    </div>
  );
}
