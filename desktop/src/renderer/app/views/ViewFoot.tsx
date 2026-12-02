// Atlas answering for a view (FIX-SPEC-R6 S32, ruling D1): one 44 px line under the frame, inside
// Atlas's surface, when the engine refused a change the view asked for, or the view's server did
// not answer, in the engine's own sentence. `Ask Atlas` focuses the box and, only if it is empty,
// starts the ask there; nothing is sent. A server whose one connection of that name is lost
// offers Reconnect instead, which opens it in Connectors. Held for the user's yes (views ask
// 31; needs Vivek: V43): the pause mark and `Waiting for your yes.`, the approval card being the
// chat's lit card; no approval card is ever drawn here.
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
