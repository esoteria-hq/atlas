// A chat's hand-overs as cards: each helper's Take over card (`SignInCard`) sits under the reply
// holding the Task call that started that helper, whatever turn came after, as Grok Bot adds each
// hand-over to the transcript where it was asked and draws it there
// (~/code/grok-re/static/sand-host/x-6c92fae/sand-host/host-main.cjs:796708-796713; its renderer,
// index.eager-app-Cji2jV06.js at 2188736, 3242089 and 3193139). Only one still waiting shows
// Take over; one handed back keeps its settled line. A waiting one whose reply isn't read in sits
// under the newest reply instead, so it is never lost; a settled one there shows nothing.
import { useStore } from "@nanostores/react";
import type { TaskView } from "../../../contract/generated";
import { useScreenStore } from "../../store/screen";
import type { ShownReply } from "./AtlasAsks";
import { SignInCard } from "./CloudComputerCard";
import { waitsOnHandOver } from "./use-tasks";

/** The hand-overs (`useHandOvers`) whose cards sit in reply `replyId` (null: after the thread);
 * `home` is the newest reply, or null while the user's message is last. */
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

/** The calls that started the hand-overs still waiting: the replies a chat reads in so each one
 * waiting is reached (`useWaitingCardsRead`). */
export const waitingHandOverCalls = (handOvers: readonly TaskView[]): string[] =>
  handOvers.flatMap((helper) =>
    waitsOnHandOver(helper) && helper.started_by ? [helper.started_by] : [],
  );
