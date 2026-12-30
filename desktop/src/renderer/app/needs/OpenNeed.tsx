// The thing that is open: its approval card, its group, or what its work asks.
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { ExecutionCard } from "../../../contract/generated";
import { EXECUTIONS, isUrgentAlert, needingCardsOf, waitsOnRep } from "../../api/executions";
import type { Need } from "../../api/needs";
import {
  CARD_KIND,
  CardFoot,
  CardFrame,
  CardHead,
  CardHeading,
  CardMainKey,
} from "../../components/card-frame";
import { Button } from "../../components/ui/button";
import { ApprovalCardView } from "../approvals/ApprovalCardView";
import { CardGroupView } from "../approvals/CardGroupView";
import { ResultCard } from "../cards/ResultCard";
import { WorkAsks } from "../cards/WorkAsks";
import { longerThanShown } from "./letter-lines";
import type { FromOf } from "./NeedTag";
import { useTasks } from "../session/use-tasks";
import { useCardAttention } from "../cards/use-card-attention";
import { askedAllAnswered, useAnswerTaken } from "./flown";
import { PRESS_ROOM } from "../../components/ui/press-room";
import { cn } from "../../lib/utils";

export function OpenNeed({ need, fromOf }: { need: Need; fromOf: FromOf }) {
  if (need.from === "approval" && need.group) return <CardGroupView parts={need.group} lit />;
  if (need.from === "approval")
    return <ApprovalCardView part={need.part} from={fromOf(need.part.card)} />;
  if (!needingCardsOf(need.work).length && isUrgentAlert(need.work))
    return <ResultCard work={need.work} />;
  return (
    <>
      <WorkAsks work={need.work} />
      <AskedNothing work={need.work} />
    </>
  );
}

/** Work that is still listed while what it asked for has just changed: said where its card was,
 * with a way to look again, never an empty place. */
function AskedNothing({ work }: { work: ExecutionCard }) {
  const queries = useQueryClient();
  const attention = useCardAttention(work);
  const [none, setNone] = useState(false);
  const [watch] = useState(() => (mark: HTMLElement | null) => {
    const at = mark?.parentElement;
    if (!at) return;
    const look = () =>
      setNone(![...at.children].some((one) => !one.matches("[hidden], [data-asked-nothing]")));
    look();
    const changed = new MutationObserver(look);
    changed.observe(at, { childList: true });
    return () => changed.disconnect();
  });
  const taken = useAnswerTaken(work);
  const read = useTasks({ sessionId: null, taskId: work.task.id });
  // Only once its tasks are read is it known whether it waits on something, or on something next.
  const known = !!read.data && !read.isFetching;
  const goes = known && !read.data?.tasks.some((task) => waitsOnRep(task, work)) ? taken : null;
  const lookAgain = () => {
    void queries.invalidateQueries({ queryKey: EXECUTIONS });
    void queries.invalidateQueries({ queryKey: ["durable-tasks"] });
  };
  return (
    <>
      <span ref={watch} hidden />
      {none && goes && <span ref={(mark) => void (mark && askedAllAnswered(work, goes))} hidden />}
      {none && known && (
        <div data-asked-nothing="">
          <CardFrame label={work.title}>
            <CardHead icon="alert" kind={CARD_KIND.stuck} from={work} />
            <CardHeading>{work.title}</CardHeading>
            <p className="m-0 text-ink-2">
              {taken ? "Atlas has your answer." : "This changed a moment ago."}
            </p>
            {!taken && (
              <CardFoot>
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={attention.busy}
                  onClick={attention.notNow}
                >
                  Not now
                </Button>
                <CardMainKey onClick={lookAgain}>Look again</CardMainKey>
              </CardFoot>
            )}
          </CardFrame>
        </div>
      )}
    </>
  );
}

export function ClampedLetter({
  need,
  fromOf,
}: {
  need: Extract<Need, { from: "approval" }>;
  fromOf: FromOf;
}) {
  const [whole, setWhole] = useState(false);
  const long = longerThanShown(
    need.part.card.body.kind === "email.send" ? need.part.card.body.email.body : "",
  );
  return (
    <>
      <div className={whole ? "" : "[&_.letter]:line-clamp-3"}>
        <OpenNeed need={need} fromOf={fromOf} />
      </div>
      {long && (
        <button
          type="button"
          onClick={() => setWhole(!whole)}
          className={cn(
            PRESS_ROOM,
            "self-start text-meta text-ink-3 underline decoration-hair underline-offset-[3px] hover:text-ink",
          )}
        >
          {whole ? "Show less" : "Show the whole email"}
        </button>
      )}
    </>
  );
}
