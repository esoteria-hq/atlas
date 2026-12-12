// The cloud computer's hand-over card in a chat, when Atlas asks the user for a step there.
import type {
  BrowserPlace,
  HumanControlPurpose,
  HumanControlRequest,
} from "../../../contract/generated";
import { useStore } from "@nanostores/react";
import { useState } from "react";
import {
  CardFoot,
  CardFrame,
  CardHead,
  CardHeading,
  CardMainKey,
  CardProblem,
  CardStatePill,
  CardSub,
  type SettledLine,
} from "../../components/card-frame";
import { Button } from "../../components/ui/button";
import type { Reply } from "../../store/chat";
import { type AskedStep, type HandBackEnding, useScreenStore } from "../../store/screen";
import { SCREEN_ITEM, useSidePane } from "../../store/side-pane";
import { askIn, controlWords, pictureOf, placeWords, ScreenPreview, waitsForRep } from "../screen";
import { useChatStores } from "./chat-context";

export function CloudComputerCard({ reply, newest }: { reply: Reply; newest: boolean }) {
  const screen = useScreenStore();
  const state = useStore(screen.$screen);
  const endings = useStore(screen.$endings);
  const pane = useSidePane();
  const { sessionId, messages } = useStore(useChatStores().chat.$chat);
  const latest = messages.at(-1);
  const current = latest?.role === "atlas" ? latest : null;
  const live = state.available || current?.status === "streaming";
  const ask = askIn(reply);
  const ended = ask ? endings[ask.callId] : undefined;
  const inControl = state.holder === "user" && (state.asked || state.ask === ask?.callId);
  const liveAndWaiting = live && waitsForRep(state, reply);
  if (ask && (ended || (newest && (inControl || liveAndWaiting)))) {
    const step: AskedStep = { key: ask.callId };
    return (
      <AskCard
        purpose={ask.purpose}
        instruction={ask.reason}
        ended={ended}
        inControl={inControl}
        browser={state.browser}
        problem={state.problem}
        sessionId={sessionId}
        onTakeOver={() => screen.takeOver(true, step)}
        onHandBack={(ending) => screen.handBack(ending, step)}
        onOpen={() => pane.open(sessionId, SCREEN_ITEM)}
      />
    );
  }
  return null;
}

/** A helper job's sign-in card; while `waiting`, an earlier ask's ending doesn't settle it. */
export function SignInCard({
  sessionId,
  taskId,
  request,
  waiting,
}: {
  sessionId: string;
  taskId: string;
  request?: HumanControlRequest | null | undefined;
  waiting: boolean;
}) {
  const screen = useScreenStore();
  const state = useStore(screen.$screen);
  const kept = useStore(screen.$endings)[taskId];
  const ended = waiting ? undefined : kept;
  const step: AskedStep = {
    key: taskId,
    sessionId,
    ...(request?.task_id !== undefined ? { taskId: request.task_id } : {}),
  };
  const here = state.sessionId === sessionId;
  return (
    <AskCard
      purpose={request?.purpose ?? "sign-in"}
      instruction={request?.reason ?? ""}
      ended={ended}
      inControl={here && state.holder === "user"}
      browser={state.browser}
      problem={here ? state.problem : null}
      sessionId={sessionId}
      taskId={request?.task_id ?? taskId}
      onTakeOver={() => screen.takeOver(true, step)}
      onHandBack={(ending) => screen.handBack(ending, step)}
      onOpen={() => screen.signIn(sessionId, request?.task_id)}
    />
  );
}

const ENDED: Record<HandBackEnding, Pick<SettledLine, "outcome" | "tone">> = {
  done: { outcome: "Done", tone: "success" },
  skipped: { outcome: "Skipped", tone: "quiet" },
  closed: { outcome: "Closed", tone: "quiet" },
  expired: { outcome: "Expired", tone: "quiet" },
};

function AskCard({
  purpose,
  instruction,
  ended,
  inControl,
  browser,
  problem,
  sessionId,
  taskId,
  onTakeOver,
  onHandBack,
  onOpen,
}: {
  purpose: HumanControlPurpose;
  instruction: string;
  ended?: HandBackEnding | undefined;
  inControl: boolean;
  browser: BrowserPlace | null;
  problem: string | null;
  sessionId: string | null;
  taskId?: string | null | undefined;
  onTakeOver: () => Promise<void>;
  onHandBack: (ending: HandBackEnding) => Promise<void>;
  onOpen: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const run = (work: () => Promise<void>) => {
    if (busy) return;
    setBusy(true);
    void work().finally(() => setBusy(false));
  };
  const title = controlWords(purpose).title;
  const words = placeWords(browser);
  const head = (
    <>
      <CardHead
        icon="computer"
        kind={words.name}
        tag={
          ended ? undefined : (
            <CardStatePill
              state={
                inControl
                  ? { word: "In control", tone: "working" }
                  : { word: "Waiting", tone: "handed" }
              }
            />
          )
        }
      />
      <div className="flex flex-col gap-0.5">
        <CardHeading>{title}</CardHeading>
        {instruction && <CardSub>{instruction}</CardSub>}
      </div>
    </>
  );
  if (ended)
    return (
      <CardFrame
        label={title}
        compact
        settled={{
          icon: "computer",
          source: words.name,
          ...ENDED[ended],
          ...(instruction ? { detail: instruction } : {}),
          keys:
            pictureOf({ browser }) !== null ? (
              <Button variant="quiet" size="sm" onClick={onOpen}>
                {words.open}
              </Button>
            ) : undefined,
        }}
      >
        {head}
      </CardFrame>
    );
  return (
    <div className="max-w-[min(80%,560px,100%_-_82px)]">
      <CardFrame label={title} compact>
        {head}
        {pictureOf({ browser }) !== null ? (
          <ScreenPreview
            sessionId={sessionId}
            taskId={taskId ?? null}
            inControl={inControl}
            onTakeOver={() => run(onTakeOver)}
          />
        ) : (
          <p className="m-0 text-faint text-ink-3">
            {inControl ? words.userHolds : words.atlasHolds}
          </p>
        )}
        {problem && <CardProblem>{problem}</CardProblem>}
        <CardFoot>
          <Button
            variant="ghost"
            size="sm"
            disabled={busy}
            onClick={() => run(() => onHandBack("skipped"))}
          >
            Skip
          </Button>
          {inControl ? (
            <CardMainKey disabled={busy} onClick={() => run(() => onHandBack("done"))}>
              I&apos;m done
            </CardMainKey>
          ) : (
            <>
              <Button
                variant="quiet"
                size="sm"
                disabled={busy}
                onClick={() => run(() => onHandBack("done"))}
              >
                I&apos;m done
              </Button>
              <CardMainKey disabled={busy} onClick={() => run(onTakeOver)}>
                {words.takeOver}
              </CardMainKey>
            </>
          )}
        </CardFoot>
      </CardFrame>
    </div>
  );
}
