// The cloud computer's one card in a chat, Grok Bot's hand-over card (CARDS.md:27): when Atlas asks
// the user for a step there (`browser_ask_user`: a sign-in, a code, a step only they can do), the
// newest reply carries a full card (`AskCard`): its title by purpose, Atlas's instruction, a live
// preview that takes over on click, and Skip · I'm done · Take over from the start (Grok Bot's
// "Action needed"). Handed back, it settles to "Cloud computer · Done | Skipped | Closed ·
// {instruction}" with Open computer. A helper job's sign-in wears the same card (`SignInCard`), on
// that job's computer. Nothing else of the computer is a card in the reply: the chat's Cloud
// computer entry (`CloudComputerEntry.tsx`) says its stage and opens the Screen.
// With a self-hosted Atlas browsing in its own Chrome on the user's computer, the card names Atlas's
// browser, draws no preview (it has no screen) but a line saying where it is, and its Take over is
// Show Atlas's browser, which opens it as a window of its own; the press is the same.
import type {
  BrowserPlace,
  HumanControlPurpose,
  HumanControlRequest,
} from "../../../contract/generated";
import { useStore } from "@nanostores/react";
import {
  CardFoot,
  CardFrame,
  CardHead,
  CardHeading,
  CardMainKey,
  CardProblem,
  CardSub,
  type SettledLine,
} from "../../components/card-frame";
import { Button } from "../../components/ui/button";
import type { Reply } from "../../store/chat";
import { type AskedStep, type HandBackEnding, useScreenStore } from "../../store/screen";
import { SCREEN_ITEM, useSidePane } from "../../store/side-pane";
import { askIn, controlWords, placeWords, ScreenPreview, waitsForRep } from "../screen";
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
  // A stored ask is history until the computer's state is known: it never comes back on its own.
  const waiting = live && waitsForRep(state, reply);
  if (ask && (ended || (newest && (inControl || waiting)))) {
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
        onTakeOver={() => void screen.takeOver(true, step)}
        onHandBack={(ending) => void screen.handBack(ending, step)}
        onOpen={() => pane.open(sessionId, SCREEN_ITEM)}
      />
    );
  }
  return null;
}

/** A helper job (`taskId`, on `sessionId`'s computer) waiting for the user to sign in: the same
 * card, whose Take over shows that job's computer in this chat's pane. It names only the step the
 * job asked for (`request`), never the job itself, settled too. Its endings are kept by the job, so
 * while it is `waiting` it asked again: an earlier ask's ending doesn't settle it. */
export function SignInCard({
  sessionId,
  taskId,
  request,
  waiting,
}: {
  sessionId: string;
  taskId: string;
  request?: HumanControlRequest | null;
  waiting: boolean;
}) {
  const screen = useScreenStore();
  const state = useStore(screen.$screen);
  const kept = useStore(screen.$endings)[taskId];
  const ended = waiting ? undefined : kept;
  const step: AskedStep = { key: taskId, sessionId, taskId: request?.task_id };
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
      onTakeOver={() => void screen.takeOver(true, step)}
      onHandBack={(ending) => void screen.handBack(ending, step)}
      onOpen={() => screen.signIn(sessionId, request?.task_id)}
    />
  );
}

const ENDED: Record<HandBackEnding, Pick<SettledLine, "outcome" | "tone">> = {
  done: { outcome: "Done", tone: "success" },
  skipped: { outcome: "Skipped", tone: "quiet" },
  closed: { outcome: "Closed", tone: "quiet" },
};

/** The step Atlas asked the user for on a cloud computer, as a card: waiting for them, then theirs
 * once they take over, and settled to one line once handed back (`ended`). */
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
  /** What Atlas asked the user to do there, in its words. */
  instruction: string;
  ended?: HandBackEnding;
  inControl: boolean;
  /** Where Atlas browses: Atlas's Chrome has no screen to preview. */
  browser: BrowserPlace;
  problem: string | null;
  /** Whose computer the preview shows. */
  sessionId: string | null;
  taskId?: string | null;
  onTakeOver: () => void;
  onHandBack: (ending: HandBackEnding) => void;
  /** Shows the computer in the side pane, once settled. */
  onOpen: () => void;
}) {
  const title = controlWords(purpose).title;
  const words = placeWords(browser);
  const head = (
    <>
      <CardHead icon="computer" kind={words.name} />
      <CardHeading>{title}</CardHeading>
      {instruction && <CardSub>{instruction}</CardSub>}
    </>
  );
  if (ended)
    return (
      <CardFrame
        label={title}
        settled={{
          icon: "computer",
          source: words.name,
          ...ENDED[ended],
          detail: instruction || undefined,
          // Atlas's Chrome has no screen to open beside the chat.
          keys:
            browser === "cloud_computer" ? (
              <Button variant="quiet" size="sm" onClick={onOpen}>
                Open computer
              </Button>
            ) : undefined,
        }}
      >
        {head}
      </CardFrame>
    );
  // Grok Bot's hand-over card width (`questionCardWrap`): its 16:10 preview at the chat's full
  // width stood taller than most windows have room for.
  return (
    <div className="max-w-[min(80%,560px,100%_-_82px)]">
      <CardFrame label={title}>
        {head}
        {browser === "cloud_computer" ? (
          <ScreenPreview
            sessionId={sessionId}
            taskId={taskId}
            inControl={inControl}
            onTakeOver={onTakeOver}
          />
        ) : (
          <p className="m-0 text-faint text-ink-3">
            {inControl ? words.userHolds : words.atlasHolds}
          </p>
        )}
        {problem && <CardProblem>{problem}</CardProblem>}
        <CardFoot>
          <Button variant="ghost" size="sm" onClick={() => onHandBack("skipped")}>
            Skip
          </Button>
          {inControl ? (
            <CardMainKey onClick={() => onHandBack("done")}>I&apos;m done</CardMainKey>
          ) : (
            <>
              <Button variant="quiet" size="sm" onClick={() => onHandBack("done")}>
                I&apos;m done
              </Button>
              <CardMainKey onClick={onTakeOver}>{words.takeOver}</CardMainKey>
            </>
          )}
        </CardFoot>
      </CardFrame>
    </div>
  );
}
