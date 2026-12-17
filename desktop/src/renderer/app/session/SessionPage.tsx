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
import type { CanvasSelection, CodingJobCard } from "../../../contract/generated";
import { AlreadyDone, reason } from "../../api";
import {
  UNDER_WAY,
  useCodingDirectActions,
  useCodingJobCards,
  useKeepCodingJob,
} from "../../api/coding-jobs";
import { type CanvasHost, CanvasHostContext } from "../files/canvas-host";
import { attempt } from "../../lib/attempt";
import { toast } from "../../components/toast";
import { useScreenStore } from "../../store/screen";
import { codingJobItem, useSidePane } from "../../store/side-pane";
import { SidePane } from "../side-pane/SidePane";
import "../screen/screen.css";
import { useScreenMeta } from "../shell/screen-meta";
import { useConversationTarget } from "../../store/conversation";
import { useNavigator } from "../../store/nav";
import { useChatStores } from "./chat-context";
import { isStreaming } from "../../store/chat-transcript";
import { atWork, fallbackTurn, turnOf } from "../../store/turns";
import { cloudComputerUse } from "../screen";
import { CloudComputerEntry } from "./CloudComputerEntry";
import {
  type CodingComposerConfig,
  type CodingTarget,
  INITIAL_CODING_CONFIG,
} from "./CodingComposerBar";
import { type CodingSubmitRequest, Composer } from "./Composer";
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
  useScreenMeta({ crumbs: [["Chats"], [title || NEW_CHAT]] });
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
  const engine = useEngine();
  const views = useChatViews(state.sessionId, {
    engine,
    pane: sidePane,
    offer: (card, text) => boxHandles.put(text, fromView(card.server)),
  });
  const codingJobs = useCodingJobCards(state.sessionId);
  const codingDirect = useCodingDirectActions();
  const keepCodingJob = useKeepCodingJob();
  const [codingBySession, setCodingBySession] = useState<Record<string, CodingComposerConfig>>({});
  const codingKey = state.sessionId ?? "__new__";
  const codingConfig = codingBySession[codingKey] ?? INITIAL_CODING_CONFIG;
  const setCodingConfig = (next: CodingComposerConfig) =>
    setCodingBySession((prev) => ({ ...prev, [codingKey]: next }));
  const activeCodingJob =
    codingConfig.target !== null
      ? ([...codingJobs.cards]
          .reverse()
          .find(
            (card) =>
              UNDER_WAY.has(card.state) &&
              codingConfig.target !== null &&
              matchesCodingTarget(card, codingConfig.target),
          ) ?? null)
      : null;

  const startOrSteerCoding = async ({ prompt, skills }: CodingSubmitRequest): Promise<boolean> => {
    const target = codingConfig.target;
    if (!target) return false;
    if (activeCodingJob) {
      const skillPrefix = skills.map((name) => `[Use skill: /${name}]`).join(" ");
      const text = skillPrefix
        ? prompt.trim()
          ? `${skillPrefix}\n${prompt}`
          : skillPrefix
        : prompt;
      const res = await attempt(
        engine.once("coding_job.reply", {
          job_id: activeCodingJob.id,
          text,
          mode: "steer",
        }),
      );
      if (!res.ok) {
        toast(reason(res.error));
        return false;
      }
      if (!(res.value instanceof AlreadyDone)) {
        keepCodingJob(res.value.card);
        sidePane.open(state.sessionId, codingJobItem(res.value.card));
      }
      toast("Sent steer to coding job.");
      return true;
    }

    const res = await attempt(
      codingDirect.startDirect({
        session_id: state.sessionId,
        prompt,
        ...(target.kind === "folder"
          ? {
              folder: target.path,
              ...(target.repo ? { repo: target.repo } : {}),
              workspace_mode: codingConfig.workspaceMode,
            }
          : {}),
        ...(target.kind === "repo" ? { repo: target.repo } : {}),
        ...(target.kind === "new_repo" ? { new_repo: true } : {}),
        ...(codingConfig.agent ? { agent: codingConfig.agent } : {}),
        mode: codingConfig.mode,
        ...(skills.length > 0 ? { skills } : {}),
      }),
    );
    if (!res.ok) {
      toast(reason(res.error));
      return false;
    }
    if (res.value instanceof AlreadyDone) return true;
    const { session_id: nextSessionId, card } = res.value;
    if (state.sessionId !== nextSessionId) {
      setCodingBySession((prev) => ({
        ...prev,
        [nextSessionId]: codingConfig,
        __new__: INITIAL_CODING_CONFIG,
      }));
    }
    sidePane.open(nextSessionId, codingJobItem(card));
    if (!state.sessionId) {
      navigator.settle(nextSessionId);
      sessions.refresh();
    }
    return true;
  };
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
      coding={codingConfig}
      onCodingChange={setCodingConfig}
      onStartCoding={startOrSteerCoding}
      activeCodingJobId={activeCodingJob?.id ?? null}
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
            ref={messagesColumn}
            hidden={chatHidden}
            className={cn(
              "flex h-full min-h-0 min-w-0 flex-1 flex-col max-[900px]:h-auto max-[900px]:min-h-full",
              paneShowing && "max-[900px]:hidden",
            )}
          >
            <header className={cn(READ_COLUMN, "flex flex-col gap-0.5 pt-2 pb-5")}>
              <div className="flex min-w-0 items-start gap-3">
                <ChatHeading key={state.sessionId ?? ""} title={title} />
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
            {/* The out-of-date words, quiet, and never beside the top bar's offline line (a loss is said
            once a page); it goes once the chat is read again, with no press. */}
            {(state.refreshWhenBack || job.outOfDate) && shownReach !== "offline" && (
              <OutOfDateNote className={cn(READ_COLUMN, "pb-3")} />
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
      </BoxHandlesContext>
    </ViewKeeperContext>
  );
}

function matchesCodingTarget(card: CodingJobCard, target: CodingTarget): boolean {
  if (target.kind === "folder") {
    return card.project === target.name || (target.repo != null && card.project === target.repo);
  }
  if (target.kind === "repo") {
    return card.project === target.repo;
  }
  return card.project === "New project";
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
