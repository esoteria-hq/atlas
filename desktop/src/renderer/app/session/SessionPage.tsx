// The Session page: its title, its messages in one column, the composer, and the side pane beside.
// Ported from old Atlas apps/desktop/src/renderer/views/atlas/SessionFrame.tsx.
import { useStore } from "@nanostores/react";
import { cn } from "../../lib/utils";
import { prefersReducedMotion } from "../../lib/reduced-motion";
import { nextFrame } from "../../lib/timers";
import { READ_COLUMN } from "../../components/page";
import { OutOfDateNote } from "../../components/out-of-date";
import { useShownReach } from "../../store/reach";
import { useEffect, useRef, useState } from "react";
import type { CanvasSelection } from "../../../contract/generated";
import { type CanvasHost, CanvasHostContext } from "../files/canvas-host";
import { toast } from "../../components/toast";
import { useScreenStore } from "../../store/screen";
import { codeWorkspaceItem, type CodeWorkspaceTab, useSidePane } from "../../store/side-pane";
import { reason } from "../../api";
import {
  useCodeSession,
  useCodeSessionCreate,
  useCodeSessionDetach,
} from "../../api/code-sessions";
import { SidePane } from "../side-pane/SidePane";
import "../screen/screen.css";
import { useScreenMeta } from "../shell/screen-meta";
import { useConversationTarget } from "../../store/conversation";
import { useNavigator } from "../../store/nav";
import { useChatStores } from "./chat-context";
import { isStreaming, type TranscriptMessage } from "../../store/chat-transcript";
import { atWork, fallbackTurn, turnOf } from "../../store/turns";
import { cloudComputerUse } from "../screen";
import { CloudComputerEntry } from "./CloudComputerEntry";
import { AttachRepoButton } from "./CodeComposerControls";
import { CodeWorktreeBar, repoShortName } from "./CodeWorktreeBar";
import { Composer } from "./Composer";
import type { QuotedReply } from "./quote-reply";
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
import { useSessionCart } from "../../store/cart";
import { useChatViews } from "../views/use-chat-views";
import { ViewKeeperContext } from "../views/view-keeper";
import { CartDrawer } from "./CartDrawer";
import { CartHeaderButton } from "./CartHeaderButton";

export function SessionPage() {
  const { chat, sessions, unsent } = useChatStores();
  const navigator = useNavigator();
  const nav = useStore(navigator.$nav);
  const named = nav.id;
  const state = useStore(chat.$chat);
  const screen = useScreenStore();
  useEffect(() => screen.follow(state.sessionId), [screen, state.sessionId]);
  const opened = nav.opened;
  useEffect(() => {
    if (named) chat.open(named);
  }, [named, opened, chat]);
  useEffect(() => {
    if (!named && state.sessionId) navigator.settle(state.sessionId);
  }, [named, state.sessionId, navigator]);
  const list = useStore(sessions.$sessions);
  const known = [...list.sessions, ...(list.found ?? [])];
  const title = known.find((s) => s.id === state.sessionId)?.title ?? nav.view?.title ?? "";
  const codeSession = useCodeSession(state.sessionId).data ?? null;
  const isCodeSession = Boolean(codeSession && state.sessionId);
  useScreenMeta(
    codeSession && state.sessionId
      ? { crumbs: [["Code"], [title || repoShortName(codeSession)]], hideBar: true }
      : { crumbs: [["Chats"], [title || NEW_CHAT]] },
  );
  const started = state.messages.some((message) => message.role === "rep");
  const shownReach = useShownReach();
  const sidePane = useSidePane();
  const pane = useStore(sidePane.$pane);
  const here = sidePane.of(pane, state.sessionId);
  const paneShowing = here.showing !== null;
  const chatHidden = here.expanded && paneShowing;
  const holdsWork = usePaneHoldsWork(state.sessionId);
  const somethingLit = useSomethingLit();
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
  const usagePercent = contextUsedPercent(state.messages);
  const attachRepo = useCodeSessionCreate();
  const detachRepo = useCodeSessionDetach();
  const handleAttachRepo = (workspaceRoot: string) => {
    const attachedTo = state.sessionId;
    attachRepo.mutate(
      { workspace_root: workspaceRoot, ...(attachedTo ? { session_id: attachedTo } : {}) },
      {
        onSuccess: (res) => {
          sessions.refresh();
          if (!attachedTo && "session" in res)
            navigator.go("session", { id: res.session.session_id });
        },
        onError: (error) => toast(`Atlas couldn't attach that repo: ${reason(error)}`),
      },
    );
  };
  const handleDetachRepo = () => {
    if (!state.sessionId) return;
    detachRepo.mutate(state.sessionId, {
      onSuccess: () => sessions.refresh(),
      onError: (error) => toast(`Atlas couldn't detach that repo: ${reason(error)}`),
    });
  };
  const paneCodeTab = here.showing?.kind === "code_workspace" ? here.showing.tab : null;
  const handleToggleCodeTab = (tab: CodeWorkspaceTab) => {
    if (!state.sessionId) return;
    if (paneCodeTab === tab) sidePane.close(state.sessionId);
    else sidePane.open(state.sessionId, codeWorkspaceItem(state.sessionId, tab));
  };
  const canSend = state.connection === "open" && !state.opening;
  const streamingReply = state.messages.find(isStreaming) ?? null;
  const streaming = streamingReply !== null;
  const canCompose = !state.opening && (state.connection === "open" || !streaming);
  const said = useStore(chat.$turns).get(state.sessionId ?? "");
  const job = useChatJob({
    sessionId: state.sessionId,
    running: streaming || (!!said?.said && atWork(said.said)),
  });
  const statusLine = streamingReply
    ? (streamingReply.statusLine ?? state.statusLine)
    : (state.statusLine ?? job.line);
  const statusNote = streamingReply?.note ?? null;
  const turn = turnOf(said, fallbackTurn({ streaming, job }));
  const handOvers = useHandOvers({ sessionId: state.sessionId, working: job.working });
  const [boxHandles] = useState(createBoxHandles);
  const views = useChatViews(state.sessionId, {
    engine: useEngine(),
    pane: sidePane,
    offer: (card, text) => boxHandles.put(text, fromView(card.server)),
  });
  const working = atWork(turn);
  const { now: onComputerNow, used: usedComputer } = cloudComputerUse(
    state.messages,
    job.helpers,
    working && state.onCloudComputer,
  );
  const canAct = canSend && !streaming && !working;
  useWaitingCardsRead({
    sessionId: state.sessionId,
    messages: state.messages,
    older: state.older,
    handOverCalls: waitingHandOverCalls(handOvers),
    idle: !state.opening && !streaming && !working,
    readEarlierFor: (cards) => void chat.readEarlierFor(cards),
  });
  const { refresh: refreshJob } = job;
  const stopWork = () => {
    const asked = chat.stop();
    if (!asked) return;
    void asked.then((stopped) => {
      if (stopped) refreshJob();
      else toast("Atlas couldn't stop this work. Try again.");
    });
  };
  useConversationTarget("chat", (words, onScreen) => chat.send(words, { onScreen }));
  const sessionId = state.sessionId;
  const cart = useSessionCart(sessionId);
  const [cartOpenFor, setCartOpenFor] = useState<string | null>(null);
  const cartOpen = sessionId !== null && cartOpenFor === sessionId;
  const messagesColumn = useRef<HTMLDivElement>(null);
  const [pickedIn, setPickedIn] = useState<{ in: string | null; at: CanvasSelection } | null>(null);
  const picked = pickedIn?.in === sessionId ? pickedIn.at : null;
  const [quotedIn, setQuotedIn] = useState<{ in: string | null; at: QuotedReply } | null>(null);
  const quoted = quotedIn?.in === sessionId ? quotedIn.at : null;
  const quoteMessage = (quote: QuotedReply) => {
    setQuotedIn({ in: sessionId, at: quote });
    boxHandles.focus();
  };
  const jumpToQuote = (messageId: string) => {
    const target = messagesColumn.current?.querySelector<HTMLElement>(
      `article[data-message="${CSS.escape(messageId)}"]`,
    );
    target?.scrollIntoView({
      behavior: prefersReducedMotion() ? "auto" : "smooth",
      block: "center",
    });
  };
  const canvasHost: CanvasHost = {
    pick: (at) => setPickedIn({ in: sessionId, at }),
    reply: (text) => {
      if (state.connection !== "open" || !chat.send(text))
        toast("Atlas can't take that yet. Press it again in a moment.");
    },
    applyComments: (summary, reviewComments) => {
      if (state.connection === "open" && chat.send(summary, { reviewComments })) return true;
      toast("Atlas can't take that yet. Press it again in a moment.");
      return false;
    },
  };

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

  const emptyCodeHome =
    isCodeSession && !state.opening && state.messages.length === 0 && !chatHidden;
  const browserLive = onComputerNow || hasLocalServerUrl(state.messages);

  const composer = (
    <Composer
      sessionId={state.sessionId}
      opened={opened}
      unsent={unsent}
      started={started}
      canSend={canCompose}
      turn={turn}
      onSend={(text, sentWith) => {
        const holding = screen.$screen.get();
        if (holding.holder === "user" && !holding.asked && holding.sessionId === state.sessionId)
          void screen.handBack("done");
        const sent = chat.send(text, sentWith);
        if (sent) views.clearFoot();
        return sent;
      }}
      handles={boxHandles}
      onSendFiles={chat.sendFiles}
      onStop={stopWork}
      picked={picked}
      onUnpick={() => setPickedIn(null)}
      attachedCard={state.attachedCard}
      onDetachCard={chat.detachCard}
      quoted={quoted}
      onClearQuote={() => setQuotedIn(null)}
      onJumpToQuote={jumpToQuote}
      quiet={chatHidden && waiting > 0}
      placeholder={holdsWork ? SAY_WHAT_TO_CHANGE : undefined}
      codeSession={codeSession}
      usagePercent={usagePercent}
      onDetachRepo={handleDetachRepo}
      centered={emptyCodeHome}
    />
  );
  return (
    <ViewKeeperContext value={views}>
      <BoxHandlesContext value={boxHandles}>
        <div className="flex h-full min-h-0 min-w-0 flex-col">
          {codeSession && state.sessionId && (
            <CodeWorktreeBar
              sessionId={state.sessionId}
              title={title}
              lined={state.messages.length > 0 || paneShowing}
              paneTab={paneCodeTab}
              browserLive={browserLive}
              onToggleTab={handleToggleCodeTab}
            />
          )}
          <div
            className={cn(
              "relative flex min-h-0 min-w-0 flex-1",
              chatHidden && "flex-col overflow-x-clip",
            )}
          >
            <div
              ref={messagesColumn}
              hidden={chatHidden}
              className={cn(
                "flex h-full min-h-0 min-w-0 flex-1 flex-col max-[900px]:h-auto max-[900px]:min-h-full",
                paneShowing && "max-[900px]:hidden",
              )}
            >
              {!isCodeSession && (
                <header className={cn(READ_COLUMN, "flex flex-col gap-0.5 pt-2 pb-5")}>
                  <div className="flex min-w-0 items-start gap-3">
                    <ChatHeading key={state.sessionId ?? ""} title={title} />
                    <AttachRepoButton onAttach={handleAttachRepo} compact />
                    <CartHeaderButton
                      totalCount={cart.cart.total_count}
                      open={cartOpen}
                      onClick={() =>
                        setCartOpenFor((was) => (was === state.sessionId ? null : state.sessionId))
                      }
                    />
                    <CloudComputerEntry
                      key={`computer-${state.sessionId ?? ""}`}
                      sessionId={state.sessionId}
                      now={onComputerNow}
                      used={usedComputer}
                    />
                  </div>
                  {started && <span className="sr-only">You asked Atlas</span>}
                </header>
              )}
              {/* The out-of-date words, quiet, and never beside the top bar's offline line (a loss is said
            once a page); it goes once the chat is read again, with no press. */}
              {(state.refreshWhenBack || job.outOfDate) && shownReach !== "offline" && (
                <OutOfDateNote className={cn(READ_COLUMN, "pb-3")} />
              )}
              {emptyCodeHome && codeSession ? (
                <div
                  data-code-home=""
                  className="flex min-h-0 flex-1 flex-col items-center justify-center px-6 pb-16"
                >
                  <div className="flex w-full max-w-[620px] flex-col items-center gap-5">
                    <h2 className="m-0 text-center font-display text-[26px] leading-8 text-ink">
                      {repoShortName(codeSession)}
                    </h2>
                    <div className="w-full">{composer}</div>
                  </div>
                </div>
              ) : (
                <>
                  <SessionMessages
                    sessionId={state.sessionId}
                    codeSession={codeSession}
                    messages={state.messages}
                    opening={state.opening}
                    hasOlder={state.older !== null}
                    onShowOlder={() => void chat.showOlder()}
                    canAct={canAct}
                    onEdit={chat.edit}
                    onAskAgain={chat.regenerate}
                    onRate={(request) => void chat.rate(request)}
                    onQuote={quoteMessage}
                    onResend={chat.resendMessage}
                    onDelete={chat.deleteUnsentMessage}
                    working={working}
                    stopping={turn.state === "stopping"}
                    statusLine={statusLine}
                    statusNote={statusNote}
                    hasAttachedCard={state.attachedCard !== null}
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
                </>
              )}
              <CartDrawer
                sessionId={state.sessionId}
                open={cartOpen}
                onClose={() => setCartOpenFor(null)}
                onCheckoutPrompt={(prompt) => {
                  setCartOpenFor(null);
                  if (!chat.send(prompt)) {
                    toast("Atlas can't take that yet. Press it again in a moment.");
                  }
                }}
              />
            </div>
            <CanvasHostContext value={canvasHost}>
              <SidePane
                sessionId={state.sessionId}
                light={paneLight({ chatHidden, waiting, working, holdsWork, somethingLit })}
                browsingNow={onComputerNow}
              />
            </CanvasHostContext>
            {chatHidden && (
              <FullBox
                waiting={waiting}
                working={working}
                stopping={turn.state === "stopping"}
                statusLine={statusLine}
                statusNote={statusNote}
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
        </div>
      </BoxHandlesContext>
    </ViewKeeperContext>
  );
}

const LOCAL_SERVER_RE = /https?:\/\/(?:localhost|127\.0\.0\.1):\d+/;

function hasLocalServerUrl(messages: readonly TranscriptMessage[]): boolean {
  for (const message of messages) {
    if (message.role !== "atlas") continue;
    for (const part of message.parts) {
      if (part.kind !== "tool" || part.name !== "CodeShell") continue;
      const shellOut = part.detail?.kind === "shell" ? (part.detail.output ?? "") : "";
      const text = part.output || shellOut;
      if (text && LOCAL_SERVER_RE.test(text)) return true;
    }
  }
  return false;
}

/** A rough share of the model's context the chat fills: its words at four characters a token
 * against a 200k window, never shown as full. */
function contextUsedPercent(messages: readonly TranscriptMessage[]): number {
  const chars = messages.reduce((sum, message) => {
    if (message.role === "rep") return sum + message.text.length;
    if (message.role !== "atlas") return sum;
    return (
      sum + message.parts.reduce((n, part) => (part.kind === "text" ? n + part.text.length : n), 0)
    );
  }, 0);
  return Math.max(0, Math.min(99, Math.round((chars / 4 / 200_000) * 100)));
}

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
