// The Session page: its title, its messages in one column, the composer, and the side pane beside.
// Ported from old Atlas apps/desktop/src/renderer/views/atlas/SessionFrame.tsx.
import { useStore } from "@nanostores/react";
import { useQuery } from "@tanstack/react-query";
import { cn } from "../../lib/utils";
import { attempt } from "../../lib/attempt";
import { prefersReducedMotion } from "../../lib/reduced-motion";
import { nextFrame } from "../../lib/timers";
import { useCodeShortcuts } from "../../lib/use-custom-shortcut";
import { useMessageJump } from "../../lib/use-message-jump";
import { READ_COLUMN } from "../../components/page";
import { OutOfDateNote } from "../../components/out-of-date";
import { useShownReach } from "../../store/reach";
import { useEffect, useRef, useState } from "react";
import type { CanvasSelection } from "../../../contract/generated";
import { type CanvasHost, CanvasHostContext } from "../files/canvas-host";
import { toast } from "../../components/toast";
import { useScreenStore } from "../../store/screen";
import { buildCodeWorkspaceShortcuts } from "../../store/code-shortcuts";
import { codeWorkspaceItem, type CodeWorkspaceTab, useSidePane } from "../../store/side-pane";
import { reason } from "../../api";
import { useCodeSession, useCodeSessionDetach } from "../../api/code-sessions";
import { SidePane } from "../side-pane/SidePane";
import "../screen/screen.css";
import { TopBarEnd, useScreenMeta } from "../shell/screen-meta";
import { useSpokenChat } from "../../store/spoken-reply";
import { useNavigator } from "../../store/nav";
import { $openedUnreadMark, clearOpenedUnreadMark } from "../../store/seen";
import { useChatStores } from "./chat-context";
import { isStreaming, type TranscriptMessage } from "../../store/chat-transcript";
import { atWork, fallbackTurn, turnOf } from "../../store/turns";
import { cloudComputerUse } from "../screen";
import { ChatInspectorToggle } from "./ChatInspectorToggle";
import { CloudComputerEntry } from "./CloudComputerEntry";
import { TeammateHeader } from "./TeammateHeader";
import {
  useKickstartPrimaryOnOpen,
  useTeammateBySession,
  useUpdateTeammate,
} from "../../api/teammates";
import { CodeSplitNarrowBar, CodeSplitPane, useCodeSplitHost } from "./CodeSplitPane";
import { CodeWorktreeBar, repoShortName } from "./CodeWorktreeBar";
import { Composer } from "./Composer";
import { estimateContextUsage } from "./context-usage";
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
import { modelKeyQuery } from "../../api/model-key";
import { useSessionCart } from "../../store/cart";
import { useChatViews } from "../views/use-chat-views";
import { ViewKeeperContext } from "../views/view-keeper";
import { CartModal } from "./CartModal";
import { CartHeaderButton } from "./CartHeaderButton";
import { useCodeHome } from "./CodeHome";
import { CodeHomeHero, CodeStarters, DirectNewChatFrame } from "./new-chat-invite";
import { useSessionVoiceAction, VoiceCallComposerDock } from "../voice/VoiceCallDock";
import { forwardTypedNoteToVoiceCall } from "../../store/voice-call";

export function SessionPage() {
  const { chat, sessions, unsent } = useChatStores();
  const openedUnread = useStore($openedUnreadMark);
  const navigator = useNavigator();
  const nav = useStore(navigator.$nav);
  const named = nav.id;
  const state = useStore(chat.$chat);
  const sessionId = state.sessionId;
  const screen = useScreenStore();
  useEffect(() => screen.follow(sessionId), [screen, sessionId]);
  const opened = nav.opened;
  useEffect(() => {
    if (named) chat.open(named);
  }, [named, opened, chat]);
  useEffect(() => {
    if (!named && sessionId) navigator.settle(sessionId);
  }, [named, sessionId, navigator]);
  const list = useStore(sessions.$sessions);
  const known = [...list.sessions, ...(list.found ?? [])];
  const codeSession = useCodeSession(sessionId).data ?? null;
  const isCodeSession = Boolean(codeSession && sessionId);
  const rawTeammate = useTeammateBySession(state.sessionId);
  const teammate = isCodeSession ? null : rawTeammate;
  const updateTeammate = useUpdateTeammate();
  const sessionTitle = known.find((s) => s.id === sessionId)?.title ?? nav.view?.title ?? "";
  const title = teammate?.name ?? sessionTitle;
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
  const engine = useEngine();
  const modelKey = useQuery(modelKeyQuery(engine)).data;
  const defaultModel = modelKey?.subscription?.model ?? modelKey?.model ?? null;
  const activeModel =
    codeSession?.model_override || state.modelOverride || teammate?.model_override || defaultModel;
  const contextUsage = estimateContextUsage(state.messages, activeModel, state.lastInputTokens);
  const detachRepo = useCodeSessionDetach();
  const detachRepoMutate = detachRepo.mutate;
  const handleDetachRepo = () => {
    if (!sessionId) return;
    detachRepoMutate(sessionId, {
      onSuccess: () => sessions.refresh(),
      onError: (error) => toast(`Atlas couldn't detach that repo: ${reason(error)}`),
    });
  };
  const split = useCodeSplitHost({ primaryId: named ?? sessionId, isCodeSession, known });
  const paneCodeTab = here.showing?.kind === "code_workspace" ? here.showing.tab : null;
  const handleToggleCodeTab = (tab: CodeWorkspaceTab) => {
    if (!sessionId) return;
    if (paneCodeTab === tab) sidePane.close(sessionId);
    else {
      if (split.splitSessionId) split.closeSplit();
      sidePane.open(sessionId, codeWorkspaceItem(sessionId, tab));
    }
  };
  useCodeShortcuts(
    buildCodeWorkspaceShortcuts({
      sessionId,
      paneCodeTab,
      lastCodeTab: here.lastCodeTab,
      sidePane,
      splitActive: split.active,
      closeSplit: split.closeSplit,
    }),
    isCodeSession,
  );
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
    engine,
    pane: sidePane,
    offer: (card, text) => boxHandles.put(text, fromView(card.server)),
  });
  const working = atWork(turn);
  useKickstartPrimaryOnOpen(
    teammate,
    !state.opening &&
      state.connection === "open" &&
      state.messages.length === 0 &&
      !streaming &&
      !working,
  );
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
  useSpokenChat(chat);
  const cartCount = useSessionCart(sessionId).cart.total_count;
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
  const highlightedMessageId = useMessageJump({
    containerRef: messagesColumn,
    targetMessage: nav.message,
    sessionId: state.sessionId,
    namedSessionId: named,
    opened,
    opening: state.opening,
    messageCount: state.messages.length,
    hasOlder: state.older !== null,
    showOlder: () => void chat.showOlder(),
  });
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

  const centeredNewChat =
    !isCodeSession &&
    !teammate &&
    (!named || state.sessionId === named) &&
    state.chatMode === "direct" &&
    !started &&
    state.messages.length === 0 &&
    !state.opening &&
    !state.attachedCard &&
    !chatHidden;
  const codeHome = useCodeHome(centeredNewChat, boxHandles);
  const emptyCodeHome =
    isCodeSession && !state.opening && state.messages.length === 0 && !chatHidden;
  useScreenMeta(
    codeSession && sessionId
      ? { crumbs: [["Code"], [sessionTitle || repoShortName(codeSession)]], hideBar: true }
      : codeHome
        ? { crumbs: [["Code"], ["New thread"]] }
        : teammate
          ? { crumbs: [["Team"], [teammate.name]] }
          : { crumbs: [["Chats"], [title || NEW_CHAT]] },
  );
  const browserLive = onComputerNow || hasLocalServerUrl(state.messages);

  const ensureVoiceSession = async (): Promise<string | null> => {
    if (sessionId) return sessionId;
    const res = await attempt(
      engine.once(
        "session.create",
        {
          chat_mode: state.chatMode,
          ...(state.modelOverride ? { model_override: state.modelOverride } : {}),
          ...(state.effortOverride ? { effort_override: state.effortOverride } : {}),
        },
        { fresh: true },
      ),
    );
    if (!res.ok) {
      toast(reason(res.error));
      return null;
    }
    sessions.refresh();
    chat.attach(res.value.session_id);
    navigator.settle(res.value.session_id);
    return res.value.session_id;
  };

  const voiceAction = useSessionVoiceAction({
    sessionId,
    teammate,
    ensureSession: ensureVoiceSession,
  });

  const voiceDock = !isCodeSession ? (
    <VoiceCallComposerDock sessionId={sessionId} centered={centeredNewChat} />
  ) : null;

  const composer = (
    <Composer
      sessionId={sessionId}
      opened={opened}
      unsent={unsent}
      started={started}
      canSend={canCompose}
      turn={turn}
      onSend={(text, sentWith) => {
        const holding = screen.$screen.get();
        if (holding.holder === "user" && !holding.asked && holding.sessionId === sessionId)
          void screen.handBack("done");
        const sent = (codeHome ?? chat).send(text, sentWith);
        if (sent) {
          clearOpenedUnreadMark(sessionId);
          views.clearFoot();
          if (sessionId && text.trim()) forwardTypedNoteToVoiceCall(sessionId, text);
        }
        return sent;
      }}
      handles={boxHandles}
      onSendFiles={(codeHome ?? chat).sendFiles}
      onStop={stopWork}
      picked={picked}
      onUnpick={() => setPickedIn(null)}
      attachedCard={state.attachedCard}
      onDetachCard={chat.detachCard}
      quoted={quoted}
      onClearQuote={() => setQuotedIn(null)}
      onJumpToQuote={jumpToQuote}
      quiet={waiting > 0}
      placeholder={
        codeHome
          ? "Describe a change, a bug or a question"
          : holdsWork
            ? SAY_WHAT_TO_CHANGE
            : voiceAction.active
              ? teammate
                ? `Type a note while talking to ${teammate.name}…`
                : "Type a note while talking live…"
              : teammate
                ? `Message ${teammate.name}…`
                : undefined
      }
      voiceCall={isCodeSession || codeHome ? undefined : voiceAction}
      codeSession={codeSession}
      contextUsage={contextUsage}
      onDetachRepo={handleDetachRepo}
      centered={emptyCodeHome || centeredNewChat}
      modelOverride={state.modelOverride ?? teammate?.model_override ?? null}
      effortOverride={state.effortOverride ?? teammate?.effort_override ?? null}
      {...(codeHome
        ? { picker: codeHome.picker }
        : {
            onModelChange: (model, effort) => {
              void chat.setModel(model, effort);
              if (teammate) {
                updateTeammate.mutate({
                  id: teammate.id,
                  model_override: model,
                  effort_override: effort,
                });
              }
            },
          })}
    />
  );
  return (
    <ViewKeeperContext value={views}>
      <BoxHandlesContext value={boxHandles}>
        {!isCodeSession && (teammate || state.chatMode === "direct") && !centeredNewChat && (
          <TopBarEnd>
            <ChatInspectorToggle sessionId={sessionId} browsingNow={onComputerNow} />
          </TopBarEnd>
        )}
        <div className="flex h-full min-h-0 min-w-0 flex-col">
          {codeSession && state.sessionId && (
            <CodeWorktreeBar
              sessionId={state.sessionId}
              title={sessionTitle}
              teammateId={codeSession.teammate?.id}
              teammateName={codeSession.teammate?.name}
              lined={state.messages.length > 0 || paneShowing || split.active}
              paneTab={paneCodeTab}
              browserLive={browserLive}
              onToggleTab={handleToggleCodeTab}
            />
          )}
          {split.active && (
            <CodeSplitNarrowBar
              primaryTitle={
                sessionTitle || (codeSession ? repoShortName(codeSession) : "Active thread")
              }
              splitTitle={split.splitTitle}
              pane={split.narrowPane}
              onSelect={split.setNarrowPane}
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
                split.active && split.narrowPane === "split" && "max-[959px]:hidden",
              )}
            >
              {!isCodeSession && (
                <header
                  className={
                    centeredNewChat ? "sr-only" : cn(READ_COLUMN, "flex flex-col gap-0.5 pt-2 pb-5")
                  }
                >
                  <div className="flex min-w-0 items-start gap-3">
                    {teammate ? (
                      <TeammateHeader teammate={teammate} working={working} />
                    ) : (
                      <ChatHeading key={sessionId ?? ""} title={title} />
                    )}
                    <CartHeaderButton
                      totalCount={cartCount}
                      open={cartOpen}
                      onClick={() =>
                        setCartOpenFor((was) => (was === sessionId ? null : sessionId))
                      }
                    />
                    {!teammate && state.chatMode !== "direct" && (
                      <CloudComputerEntry
                        key={`computer-${sessionId ?? ""}`}
                        sessionId={sessionId}
                        now={onComputerNow}
                        used={usedComputer}
                      />
                    )}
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
                  <div className="flex w-full max-w-[720px] flex-col items-center gap-7">
                    <CodeHomeHero />
                    <div className="w-full">{composer}</div>
                    <CodeStarters />
                  </div>
                </div>
              ) : (
                <DirectNewChatFrame
                  centered={centeredNewChat}
                  code={codeHome}
                  messages={
                    <SessionMessages
                      sessionId={state.sessionId}
                      chatMode={state.chatMode}
                      codeSession={codeSession}
                      teammate={teammate}
                      highlightedMessageId={highlightedMessageId}
                      unreadAfterMs={
                        openedUnread?.sessionId === state.sessionId ? openedUnread.afterMs : null
                      }
                      messages={state.messages}
                      opening={state.opening || Boolean(named && state.sessionId !== named)}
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
                      goesOn={working && !streaming && said?.asked === "send"}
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
                  }
                  announcer={<Announcer messages={state.messages} />}
                  composer={
                    !chatHidden && (
                      // A narrow window scrolls the whole chat; its box stays at the foot.
                      <div className={cn("w-full", !centeredNewChat && COMPOSER_FOOT)}>
                        {voiceDock}
                        {composer}
                      </div>
                    )
                  }
                />
              )}
              <CartModal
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
            {split.active && split.splitSessionId && !chatHidden && (
              <CodeSplitPane
                key={split.splitSessionId}
                sessionId={split.splitSessionId}
                hiddenOnNarrow={split.narrowPane !== "split"}
                onSwap={split.swap}
                onFocus={split.focus}
                onClose={split.closeSplit}
              />
            )}
            <CanvasHostContext value={canvasHost}>
              <SidePane
                sessionId={state.sessionId}
                light={paneLight({ chatHidden, waiting, working, holdsWork, somethingLit })}
                browsingNow={onComputerNow}
                chatMode={isCodeSession ? undefined : state.chatMode}
                teammate={teammate}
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

/** The box at a chat's foot: words going under it fade over its last 32 px. A narrow window scrolls
 * the whole page, so there the box itself stays at the foot. */
const COMPOSER_FOOT =
  "relative z-[2] bg-paper-2 before:pointer-events-none before:absolute before:inset-x-5 before:bottom-full before:h-8 before:bg-linear-to-t before:from-paper-2 before:to-transparent max-[900px]:sticky max-[900px]:bottom-0";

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
