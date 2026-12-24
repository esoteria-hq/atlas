// Calm 2-pane split cockpit for driving a second Atlas Code thread alongside the active thread:
// independent live Chat store, transcript, approvals, composer, and Swap / Focus / Close controls.
import { useStore } from "@nanostores/react";
import { atom, type WritableAtom } from "nanostores";
import { useState } from "react";
import { reason, type EngineClient } from "../../api";
import { useCodeSession, useCodeSessionDetach } from "../../api/code-sessions";
import { useEngine } from "../../api/engine-context";
import { Icon } from "../../components/icon";
import { OutOfDateNote } from "../../components/out-of-date";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { WorkingDots } from "../../components/working-dots";
import { cn } from "../../lib/utils";
import { createChat } from "../../store/chat";
import { isStreaming } from "../../store/chat-transcript";
import { useShownReach } from "../../store/reach";
import { useNavigator } from "../../store/nav";
import { atWork, fallbackTurn, turnOf } from "../../store/turns";
import { type Decide, DecideContext } from "../approvals";
import { AtlasAsks, SettledAsks, type ShownReply } from "./AtlasAsks";
import { BoxHandlesContext, createBoxHandles } from "./box-handle";
import { ChatContext, type ChatStores, useChatStores } from "./chat-context";
import { ChatTaskCards, ChatTaskPlan } from "./ChatTaskProgress";
import { repoShortName } from "./CodeWorktreeBar";
import { Composer } from "./Composer";
import { HandOverCards, waitingHandOverCalls } from "./HandOverCards";
import type { QuotedReply } from "./quote-reply";
import { SessionMessages } from "./SessionMessages";
import { useChatJob, useHandOvers } from "./use-tasks";
import { useWaitingCardsRead } from "./waiting-cards";

/** Per-engine split target so each window and test engine stays isolated. */
const splitByEngine = new WeakMap<EngineClient, WritableAtom<string | null>>();

function splitAtomOf(engine: EngineClient): WritableAtom<string | null> {
  let current = splitByEngine.get(engine);
  if (!current) {
    current = atom<string | null>(null);
    splitByEngine.set(engine, current);
  }
  return current;
}

/** Subscribe to and control the active split-pane Code session for the current engine. */
export function useSplitSession(): {
  splitSessionId: string | null;
  openSplit: (sessionId: string) => void;
  closeSplit: () => void;
} {
  const engine = useEngine();
  const $split = splitAtomOf(engine);
  const splitSessionId = useStore($split);
  return {
    splitSessionId,
    openSplit: (sessionId: string) => $split.set(sessionId),
    closeSplit: () => $split.set(null),
  };
}

/** Split-pane state, swap/focus navigation, and narrow-viewport fallback for SessionPage. */
export function useCodeSplitHost({
  primaryId,
  isCodeSession,
  known,
}: {
  primaryId: string | null;
  isCodeSession: boolean;
  known: readonly { id: string; title?: string }[];
}) {
  const navigator = useNavigator();
  const { splitSessionId, openSplit, closeSplit } = useSplitSession();
  const [narrowPane, setNarrowPane] = useState<"primary" | "split">("primary");
  const active =
    isCodeSession && Boolean(primaryId && splitSessionId && splitSessionId !== primaryId);
  const splitTitle =
    (splitSessionId && known.find((entry) => entry.id === splitSessionId)?.title) || "Split thread";
  return {
    active,
    splitSessionId,
    splitTitle,
    narrowPane,
    setNarrowPane,
    closeSplit,
    swap: () => {
      if (!primaryId || !splitSessionId) return;
      openSplit(primaryId);
      navigator.go("session", { id: splitSessionId });
    },
    focus: () => {
      if (!splitSessionId) return;
      closeSplit();
      navigator.go("session", { id: splitSessionId });
    },
  };
}

/** Narrow-viewport switcher bar letting single-pane viewports toggle between split threads. */
export function CodeSplitNarrowBar({
  primaryTitle,
  splitTitle,
  pane,
  onSelect,
}: {
  primaryTitle: string;
  splitTitle: string;
  pane: "primary" | "split";
  onSelect: (pane: "primary" | "split") => void;
}) {
  return (
    <div
      data-code-split-narrow-bar=""
      className="hidden h-9 flex-none items-center gap-1 border-b border-hair bg-paper px-3 max-[959px]:flex"
    >
      <button
        data-raw="tab"
        type="button"
        aria-pressed={pane === "primary"}
        onClick={() => onSelect("primary")}
        className={cn(
          "min-w-0 flex-1 truncate rounded-[6px] px-2 py-1 text-left text-faint",
          pane === "primary"
            ? "bg-paper-2 font-medium text-ink shadow-(--shadow-line)"
            : "text-ink-3 hover:text-ink",
        )}
      >
        {primaryTitle}
      </button>
      <button
        data-raw="tab"
        type="button"
        aria-pressed={pane === "split"}
        onClick={() => onSelect("split")}
        className={cn(
          "min-w-0 flex-1 truncate rounded-[6px] px-2 py-1 text-left text-faint",
          pane === "split"
            ? "bg-paper-2 font-medium text-ink shadow-(--shadow-line)"
            : "text-ink-3 hover:text-ink",
        )}
      >
        {splitTitle}
      </button>
    </div>
  );
}

const HARNESS_LABELS: Readonly<Record<string, string>> = {
  atlas: "Atlas",
  claude_code: "Claude Code",
  codex: "Codex",
  antigravity: "Antigravity",
  pi: "Pi",
};

function harnessLabel(harness?: string | null): string {
  const raw = (harness ?? "").trim();
  if (!raw) return "Atlas";
  if (raw in HARNESS_LABELS) return HARNESS_LABELS[raw] ?? raw;
  if (raw.startsWith("acp:")) return raw.slice(4);
  return raw;
}

export function CodeSplitPane({
  sessionId,
  hiddenOnNarrow = false,
  onSwap,
  onFocus,
  onClose,
}: {
  sessionId: string;
  hiddenOnNarrow?: boolean;
  onSwap: () => void;
  onFocus: () => void;
  onClose: () => void;
}) {
  const engine = useEngine();
  const parentStores = useChatStores();
  const [splitChat] = useState(() => {
    const instance = createChat(engine, {
      onActivity: () => parentStores.sessions.refresh(),
      sessions: parentStores.sessions,
    });
    instance.open(sessionId);
    return instance;
  });
  const [boxHandles] = useState(createBoxHandles);
  const [quotedIn, setQuotedIn] = useState<{ in: string; at: QuotedReply } | null>(null);
  const quoted = quotedIn?.in === sessionId ? quotedIn.at : null;

  const state = useStore(splitChat.$chat);
  const said = useStore(splitChat.$turns).get(sessionId);
  const list = useStore(parentStores.sessions.$sessions);
  const shownReach = useShownReach();
  const codeSession = useCodeSession(sessionId).data ?? null;
  const detachRepo = useCodeSessionDetach();

  const known = [...list.sessions, ...(list.found ?? [])];
  const sessionTitle =
    known.find((entry) => entry.id === sessionId)?.title ?? codeSession?.title ?? "";
  const hasTitle = sessionTitle.trim().length > 0;
  const heading = hasTitle
    ? sessionTitle.trim()
    : codeSession
      ? repoShortName(codeSession)
      : "New thread";

  const streamingReply = state.messages.find(isStreaming) ?? null;
  const streaming = streamingReply !== null;
  const job = useChatJob({
    sessionId,
    running: streaming || (!!said?.said && atWork(said.said)),
  });
  const turn = turnOf(said, fallbackTurn({ streaming, job }));
  const working = atWork(turn);
  const statusLine = streamingReply
    ? (streamingReply.statusLine ?? state.statusLine)
    : (state.statusLine ?? job.line);
  const statusNote = streamingReply?.note ?? null;
  const canSend = state.connection === "open" && !state.opening;
  const canCompose = !state.opening && (state.connection === "open" || !streaming);
  const canAct = canSend && !streaming && !working;
  const started = state.messages.some((message) => message.role === "rep");
  const handOvers = useHandOvers({ sessionId, working: job.working });

  useWaitingCardsRead({
    sessionId,
    messages: state.messages,
    older: state.older,
    handOverCalls: waitingHandOverCalls(handOvers),
    idle: !state.opening && !streaming && !working,
    readEarlierFor: (cards) => void splitChat.readEarlierFor(cards),
  });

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

  const stopWork = () => {
    const asked = splitChat.stop();
    if (!asked) return;
    void asked.then((stopped) => {
      if (stopped) job.refresh();
      else toast("Atlas couldn't stop this work. Try again.");
    });
  };

  const handleDetachRepo = () => {
    detachRepo.mutate(sessionId, {
      onSuccess: () => {
        parentStores.sessions.refresh();
        onClose();
      },
      onError: (error) => toast(`Atlas couldn't detach that repo: ${reason(error)}`),
    });
  };

  const splitStores: ChatStores = {
    ...parentStores,
    chat: splitChat,
  };
  const splitDecide: Decide = (...decision) => {
    void splitChat.decide(...decision);
  };

  return (
    <ChatContext value={splitStores}>
      <DecideContext.Provider value={splitDecide}>
        <BoxHandlesContext value={boxHandles}>
          <section
            data-code-split-pane=""
            data-split-session-id={sessionId}
            aria-label={`Split thread: ${heading}`}
            className={cn(
              "flex h-full min-h-0 min-w-0 flex-1 flex-col border-l border-hair bg-paper-2",
              hiddenOnNarrow && "max-[959px]:hidden",
            )}
          >
            <header
              data-code-split-header=""
              className="flex h-10 flex-none items-center gap-2 border-b border-hair bg-paper-2 px-3"
            >
              <span
                title={heading}
                className={cn(
                  "min-w-0 truncate text-meta",
                  hasTitle ? "font-medium text-ink" : "text-ink-3",
                )}
              >
                {heading}
              </span>
              {codeSession?.branch && (
                <span
                  data-split-branch={codeSession.branch}
                  title={codeSession.branch}
                  className="max-w-[120px] shrink-0 truncate rounded-[4px] border border-hair bg-paper px-1.5 py-0.5 font-mono text-faint text-ink-3"
                >
                  {codeSession.branch}
                </span>
              )}
              {codeSession && (
                <span
                  data-split-harness={codeSession.harness ?? "atlas"}
                  className="shrink-0 text-faint text-ink-3"
                >
                  {harnessLabel(codeSession.harness)}
                </span>
              )}
              {working && <WorkingDots />}
              <div className="ml-auto flex shrink-0 items-center gap-0.5">
                <Button
                  variant="ghost"
                  size="icon-xs"
                  aria-label="Swap split panes"
                  title="Swap panes"
                  onClick={onSwap}
                >
                  <Icon name="repeat" size="xs" />
                </Button>
                <Button
                  variant="ghost"
                  size="icon-xs"
                  aria-label="Focus split thread"
                  title="Focus this thread"
                  onClick={onFocus}
                >
                  <Icon name="expand" size="xs" />
                </Button>
                <Button
                  variant="ghost"
                  size="icon-xs"
                  aria-label="Close split view"
                  title="Close split"
                  onClick={onClose}
                >
                  <Icon name="x" size="xs" />
                </Button>
              </div>
            </header>
            {(state.refreshWhenBack || job.outOfDate) && shownReach !== "offline" && (
              <OutOfDateNote className="px-4 pt-2 pb-1" />
            )}
            <div className="flex min-h-0 min-w-0 flex-1 flex-col">
              <SessionMessages
                sessionId={sessionId}
                chatMode={state.chatMode}
                codeSession={codeSession}
                messages={state.messages}
                opening={state.opening || state.sessionId !== sessionId}
                hasOlder={state.older !== null}
                onShowOlder={() => void splitChat.showOlder()}
                canAct={canAct}
                onEdit={splitChat.edit}
                onAskAgain={splitChat.regenerate}
                onRate={(request) => void splitChat.rate(request)}
                onQuote={(quote) => setQuotedIn({ in: sessionId, at: quote })}
                onResend={splitChat.resendMessage}
                onDelete={splitChat.deleteUnsentMessage}
                working={working}
                stopping={turn.state === "stopping"}
                statusLine={statusLine}
                statusNote={statusNote}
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
                      sessionId={sessionId}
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
                      sessionId={sessionId}
                      running={streaming}
                      canSend={canSend}
                      under={askingReply}
                    />
                  </>
                }
              >
                <AtlasAsks
                  optional
                  sessionId={sessionId}
                  running={streaming}
                  canSend={canSend}
                  under={askingReply}
                />
              </SessionMessages>
              <div className="w-full flex-none">
                <Composer
                  sessionId={sessionId}
                  opened={0}
                  unsent={parentStores.unsent}
                  started={started}
                  canSend={canCompose}
                  turn={turn}
                  onSend={(text, sentWith) => splitChat.send(text, sentWith)}
                  handles={boxHandles}
                  onSendFiles={splitChat.sendFiles}
                  onStop={stopWork}
                  quoted={quoted}
                  onClearQuote={() => setQuotedIn(null)}
                  codeSession={codeSession}
                  onDetachRepo={handleDetachRepo}
                  modelOverride={state.modelOverride ?? null}
                  effortOverride={state.effortOverride ?? null}
                  onModelChange={(model, effort) => {
                    void splitChat.setModel(model, effort);
                  }}
                />
              </div>
            </div>
          </section>
        </BoxHandlesContext>
      </DecideContext.Provider>
    </ChatContext>
  );
}
