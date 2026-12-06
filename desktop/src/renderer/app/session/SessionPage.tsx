// The Session page (old Atlas apps/desktop/src/renderer/views/atlas/SessionFrame.tsx): the
// session's title (none to see until it is named, then fading in) and "Atlas · You asked" over a
// rule, its messages in one 760px column with the task's plan under Atlas's step line and its questions and Routine cards after its words, and
// the composer at their foot, and the side pane beside them: a file's preview, or the Screen while
// Atlas works on the cloud computer. The page is on the session its navigation names; a new session
// names itself once the engine gives it an id, so Back returns to it. Words said over the window
// that are no phrase and no card word go into the open chat (store/conversation.ts), unless a
// question of Atlas's waits under its answer, which takes them first (AtlasAsks). A chat that
// couldn't be read for want of a connection says it may be out of date until Atlas is back.
import { useStore } from "@nanostores/react";
import { cn } from "../../lib/utils";
import { nextFrame } from "../../lib/timers";
import { READ_COLUMN } from "../../components/page";
import { useShownReach } from "../../store/reach";
import { useEffect, useState } from "react";
import type { CanvasSelection } from "../../../contract/generated";
import { type CanvasHost, CanvasHostContext } from "../files/canvas-host";
import { toast } from "../../components/toast";
import { useScreenStore } from "../../store/screen";
import { useSidePane } from "../../store/side-pane";
import { SidePane } from "../side-pane/SidePane";
import "../screen/screen.css";
import { useScreenMeta } from "../shell/screen-meta";
import { useConversationTarget } from "../../store/conversation";
import { useNavigator } from "../../store/nav";
import { useChatStores } from "./chat-context";
import { aReplyStreams } from "../../store/chat-transcript";
import { atWork, fallbackTurn, turnOf } from "../../store/turns";
import { cloudComputerUse } from "../screen";
import { CloudComputerEntry } from "./CloudComputerEntry";
import { Composer } from "./Composer";
import { Announcer, SessionMessages } from "./SessionMessages";
import { ChatTaskCards, ChatTaskPlan } from "./ChatTaskProgress";
import { AtlasAsks, SettledAsks, type ShownReply } from "./AtlasAsks";
import { useChatJob, useHandOvers } from "./use-tasks";
import { HandOverCards, waitingHandOverCalls } from "./HandOverCards";
import { NAME_LANDED, NEW_CHAT, useNameLanded } from "./session-name";
import { useAskingCalls, useWaitingCardsRead } from "./waiting-cards";
import { underReply } from "../../store/reply";
import { useAskedCards } from "../../api/asked-cards";
import { FullBox } from "./FullBox";
import { usePaneHoldsWork } from "../side-pane/pane-holds";
import { fromView, SAY_WHAT_TO_CHANGE } from "../views/view-words";
import { BoxHandlesContext, createBoxHandles } from "./box-handle";
import { useSomethingLit } from "../../store/lit-card";
import { useEngine } from "../../api/engine-context";
import { useChatViews } from "../views/use-chat-views";
import { ViewKeeperContext } from "../views/view-keeper";

export function SessionPage() {
  const { chat, sessions, unsent } = useChatStores();
  const navigator = useNavigator();
  const nav = useStore(navigator.$nav);
  const named = nav.id;
  const state = useStore(chat.$chat);
  const screen = useScreenStore();
  useEffect(() => screen.follow(state.sessionId, "chat"), [screen, state.sessionId]);
  // Every time the user opens a chat (`nav.opened`; arriving anew mounts the page), the one already
  // open included: opened again while Atlas is out of reach, it says it may be out of date.
  const opened = nav.opened;
  useEffect(() => {
    if (named) chat.open(named);
  }, [named, opened, chat]);
  useEffect(() => {
    if (!named && state.sessionId) navigator.settle(state.sessionId);
  }, [named, state.sessionId, navigator]);
  const list = useStore(sessions.$sessions);
  const known = [...list.sessions, ...(list.found ?? [])];
  const title = known.find((s) => s.id === state.sessionId)?.title ?? "";
  // A chat lives under Chats (the rail's group), not under Home.
  useScreenMeta({ crumbs: [["Chats"], [title || NEW_CHAT]] });
  const started = state.messages.some((message) => message.role === "rep");
  const shownReach = useShownReach();
  const sidePane = useSidePane();
  const pane = useStore(sidePane.$pane);
  const here = sidePane.of(pane, state.sessionId);
  const paneShowing = here.showing !== null;
  const chatHidden = here.expanded && paneShowing;
  // A view or a Canvas beside: the box asks what to change, and while Atlas works on it with
  // nothing lit, the pane wears the working light (S31).
  const holdsWork = usePaneHoldsWork(state.sessionId);
  const somethingLit = useSomethingLit();
  // What waits on the user in this chat: an approval not yet decided, or an asked card that asks.
  // A view asks nothing of the user: it is its step's, so it is no waiting card here.
  const viewCalls = new Set(
    useAskedCards("mcp_app", state.sessionId).map((card) => card.tool_call_id),
  );
  const asking = new Set(
    [...useAskingCalls(state.sessionId)].filter((call) => !viewCalls.has(call)),
  );
  const waiting = state.messages.reduce(
    (sum, message) =>
      message.role !== "atlas"
        ? sum
        : sum +
          message.parts.filter((part) => part.kind === "approval" && part.card.status === "pending")
            .length +
          underReply(message).callIds.filter((call) => asking.has(call)).length,
    0,
  );
  // A message can go while Atlas works (a correction); edits wait for the run to end.
  const canSend = state.connection === "open" && !state.opening;
  const streaming = aReplyStreams(state.messages);
  // The chat's turn, as the engine says it (an older engine's: as the transcript and the job's
  // reads say it), which the composer, the Stop key, the Status line and the replies read alone.
  const said = useStore(chat.$turns).get(state.sessionId ?? "");
  // The chat's job, read once: its plan and cards show it; read every second while Atlas works.
  const job = useChatJob({
    sessionId: state.sessionId,
    running: streaming || (!!said?.said && atWork(said.said)),
  });
  const turn = turnOf(said, fallbackTurn({ streaming, job }));
  // Every helper's Take over card, each kept under the reply that started it.
  const handOvers = useHandOvers({ sessionId: state.sessionId, working: job.working });
  // The chat's views and their frames (app/views/), which move beside the chat unreloaded.
  const [boxHandles] = useState(createBoxHandles);
  const views = useChatViews(state.sessionId, {
    engine: useEngine(),
    pane: sidePane,
    // Words a view offers go into the box unsent, under one line saying whose they are (S33).
    offer: (card, text) => boxHandles.put(text, fromView(card.server)),
  });
  // Two answers, not the transcript, so the Cloud computer entry stays still as words stream in.
  const { now: onComputerNow, used: usedComputer } = cloudComputerUse(state.messages, job.helpers);
  const working = atWork(turn);
  const canAct = canSend && !streaming && !working;
  // A chat opens on its newest page: a card still waiting further up is read in, so it is reached.
  useWaitingCardsRead({
    sessionId: state.sessionId,
    messages: state.messages,
    older: state.older,
    handOverCalls: waitingHandOverCalls(handOvers),
    idle: !state.opening && !streaming && !working,
    readEarlierFor: (cards) => void chat.readEarlierFor(cards),
  });
  // Escape and the stop square stop the turn, including an uncertain cloud effect, without
  // answering its reconciliation question. The engine stops the whole job, then it is read again.
  const { refresh: refreshJob } = job;
  const stopWork = () => {
    const asked = chat.stop();
    if (!asked) return;
    // Refused or unreachable, Atlas is still at work: the key goes back to Stop and the user is told.
    void asked.then((stopped) => {
      if (stopped) refreshJob();
      else toast("Atlas couldn't stop this work. Try again.");
    });
  };
  // Words said over the window that are no phrase and no card word are the rep's next message.
  useConversationTarget("chat", (words, onScreen) => chat.send(words, { onScreen }));
  // A Canvas beside the chat names the part the user points at for their next message, and its
  // reply buttons send their words as one.
  // Kept with the session it was picked in, so another session's box never shows it.
  const sessionId = state.sessionId;
  const [pickedIn, setPickedIn] = useState<{ in: string | null; at: CanvasSelection } | null>(null);
  const picked = pickedIn?.in === sessionId ? pickedIn.at : null;
  const canvasHost: CanvasHost = {
    pick: (at) => setPickedIn({ in: sessionId, at }),
    reply: (text) => {
      if (!chat.send(text)) toast("Atlas can't take that yet. Press it again in a moment.");
    },
  };

  // Atlas's questions sit in its newest reply (after the thread while the user's message is last),
  // and stay there once settled.
  const newest = state.messages.at(-1);
  const askingReply = newest?.role === "atlas" ? newest.id : null;
  const replies: ShownReply[] = state.messages.flatMap((message) =>
    message.role === "atlas"
      ? [
          {
            id: message.id,
            callIds: [
              ...message.callIds,
              ...message.parts.flatMap((part) => (part.kind === "tool" ? [part.callId] : [])),
            ],
          },
        ]
      : [],
  );

  const composer = (
    <Composer
      sessionId={state.sessionId}
      opened={opened}
      unsent={unsent}
      started={started}
      canSend={canSend}
      turn={turn}
      onSend={(text, sentWith) => {
        const sent = chat.send(text, sentWith);
        // A message sent takes Atlas's line under a view away (S32).
        if (sent) views.clearFoot();
        return sent;
      }}
      handles={boxHandles}
      onSendFiles={chat.sendFiles}
      onStop={stopWork}
      picked={picked}
      onUnpick={() => setPickedIn(null)}
      quiet={chatHidden && waiting > 0}
      placeholder={holdsWork ? SAY_WHAT_TO_CHANGE : undefined}
    />
  );
  return (
    <ViewKeeperContext value={views}>
      <BoxHandlesContext value={boxHandles}>
        <div
          className={cn(
            "relative flex h-full min-h-0 min-w-0",
            chatHidden && "flex-col overflow-x-clip",
          )}
        >
          <div
            hidden={chatHidden}
            className={cn(
              "flex h-full min-h-0 min-w-0 flex-1 flex-col max-[900px]:h-auto max-[900px]:min-h-full",
              // A small window shows the side pane in the chat's place.
              paneShowing && "max-[900px]:hidden",
            )}
          >
            {/* Brand v5: the title over the conversation's own column; no icon tile, no "Atlas" under
            it (true of every chat). Beside it, the Cloud computer entry once the chat used it. */}
            {/* R63: the page's reading column, the same string, so the title sits where every
            reading page's does. */}
            <header className={cn(READ_COLUMN, "flex flex-col gap-0.5 pt-2 pb-5")}>
              <div className="flex min-w-0 items-start gap-3">
                <ChatHeading key={state.sessionId ?? ""} title={title} />
                <CloudComputerEntry
                  key={`computer-${state.sessionId ?? ""}`}
                  sessionId={state.sessionId}
                  now={onComputerNow}
                  used={usedComputer}
                />
              </div>
              {started && <span className="sr-only">You asked Atlas</span>}
            </header>
            {/* R192: R147's words, quiet, and never beside the top bar's offline line (a loss is said
            once a page); it goes once the chat is read again, with no press. */}
            {state.refreshWhenBack && shownReach !== "offline" && (
              <p
                role="status"
                aria-label="Out of date"
                className={cn(READ_COLUMN, "m-0 pb-3 text-meta text-ink-3")}
              >
                This may be out of date.
              </p>
            )}
            <SessionMessages
              sessionId={state.sessionId}
              messages={state.messages}
              opening={state.opening}
              hasOlder={state.older !== null}
              onShowOlder={() => void chat.showOlder()}
              canAct={canAct}
              onEdit={chat.edit}
              onAskAgain={chat.regenerate}
              onRate={(request) => void chat.rate(request)}
              working={working}
              jobLine={job.line}
              plan={
                <ChatTaskPlan
                  job={job}
                  newest={newest}
                  connected={state.connection === "open" && !state.refreshWhenBack}
                />
              }
              settledIn={(replyId) => (
                <>
                  <SettledAsks
                    sessionId={state.sessionId}
                    replyId={replyId}
                    home={askingReply}
                    replies={replies}
                  />
                  {handOvers.length > 0 && (
                    <HandOverCards
                      handOvers={handOvers}
                      replyId={replyId}
                      home={askingReply}
                      replies={replies}
                    />
                  )}
                </>
              )}
              asks={
                <>
                  <ChatTaskCards job={job} />
                  <AtlasAsks
                    sessionId={state.sessionId}
                    running={streaming}
                    canSend={canSend}
                    under={askingReply}
                  />
                </>
              }
            >
              {/* Optional answers survive new replies and task status changes while research runs. */}
              <AtlasAsks
                optional
                sessionId={state.sessionId}
                running={streaming}
                canSend={canSend}
                under={askingReply}
              />
            </SessionMessages>
            <Announcer messages={state.messages} />
            {!chatHidden && composer}
          </div>
          <CanvasHostContext value={canvasHost}>
            <SidePane
              sessionId={state.sessionId}
              light={paneLight({ chatHidden, waiting, working, holdsWork, somethingLit })}
            />
          </CanvasHostContext>
          {chatHidden && (
            <FullBox
              waiting={waiting}
              working={working}
              jobLine={job.line}
              onShow={() => sidePane.toggleExpanded(state.sessionId)}
              onBeside={() => {
                sidePane.toggleExpanded(state.sessionId);
                nextFrame(() => document.querySelector<HTMLElement>("aside[data-pane]")?.focus());
              }}
            >
              {composer}
            </FullBox>
          )}
        </div>
      </BoxHandlesContext>
    </ViewKeeperContext>
  );
}

/** The pane's light (S30, S31): plum while Atlas works on the view or Canvas it shows and nothing
 * is lit; in Full with nothing waiting, the one light; else none. Never two on the page. */
function paneLight({
  chatHidden,
  waiting,
  working,
  holdsWork,
  somethingLit,
}: {
  chatHidden: boolean;
  waiting: number;
  working: boolean;
  holdsWork: boolean;
  somethingLit: boolean;
}): "working" | "rest" | null {
  if (working && holdsWork && !somethingLit && waiting === 0) return "working";
  return chatHidden && waiting === 0 ? "rest" : null;
}

/** The chat's name as its page's heading, whole: nothing to see until it is named (a screen reader
 * hears "New chat"), as in Claude, and then the name fades in. Keyed by the chat, so opening
 * another one never fades its name. */
function ChatHeading({ title }: { title: string }) {
  const landed = useNameLanded(title);
  return (
    <h1
      tabIndex={-1}
      className="m-0 min-h-[1.2em] min-w-0 flex-1 font-display text-[22px] leading-[1.2] [overflow-wrap:anywhere] outline-none max-[900px]:text-[20px]"
    >
      {title ? (
        <span className={cn(landed && NAME_LANDED)}>{title}</span>
      ) : (
        <span className="sr-only">{NEW_CHAT}</span>
      )}
    </h1>
  );
}
