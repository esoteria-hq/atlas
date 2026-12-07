// A chat's hand-overs as cards: each helper's Take over card under the reply that started it.
import { useStore } from "@nanostores/react";
import type { TaskView } from "../../../contract/generated";
import { useScreenStore } from "../../store/screen";
import type { ShownReply } from "./AtlasAsks";
import { SignInCard } from "./CloudComputerCard";
import { waitsOnHandOver } from "./use-tasks";

/** The hand-overs whose cards sit in reply `replyId` (null: after the thread); `home` is the newest
 * reply, or null while the user's message is last. */
export function HandOverCards({
  handOvers,
  replyId,
  home,
  replies,
}: {
  handOvers: readonly TaskView[];
  replyId: string | null;
  home: string | null;
  replies: readonly ShownReply[];
}) {
  const endings = useStore(useScreenStore().$endings);
  const here = handOvers.filter((helper) => {
    const waiting = waitsOnHandOver(helper);
    if (!waiting && !(helper.id in endings)) return false;
    const call = helper.started_by;
    const asked = call ? replies.find((reply) => reply.callIds.includes(call))?.id : undefined;
    return asked !== undefined ? asked === replyId : waiting && home === replyId;
  });
  return here.map((helper) => (
    <SignInCard
      key={helper.id}
      sessionId={helper.session_id}
      taskId={helper.id}
      request={helper.human_control}
      waiting={waitsOnHandOver(helper)}
    />
  ));
}

export const waitingHandOverCalls = (handOvers: readonly TaskView[]): string[] =>
  handOvers.flatMap((helper) =>
    waitsOnHandOver(helper) && helper.started_by ? [helper.started_by] : [],
  );
