// The open session's messages (old Atlas `.msgs`): the user's and Atlas's, in one column.
import type { LegendListRef } from "@legendapp/list/react";
import {
  Fragment,
  type ReactNode,
  type RefObject,
  memo,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { chatWaiting, type LightMoves, lightOwner } from "../../api/card-groups";
import { useTeammateCodeSessions } from "../../api/teammates";
import { useStore } from "@nanostores/react";
import type { ChatMode, CodeSessionView, TeammateView } from "../../../contract/generated";
import { $aims, $inView, $target, unlight } from "../../store/voice";
import { useNavigator } from "../../store/nav";
import { useChatArrivesLit } from "../shell/lit-in-view";
import { AttachedCardInvite } from "./AttachedCardView";
import { CodeReplyView } from "./CodeReplyView";
import { ChatMark } from "./WorkMark";
import { NewChatSky } from "./NewChatSky";
import { NewChatInvite } from "./new-chat-invite";
import { CardsTakeTurns } from "../../components/card-frame";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { isLong } from "../../components/long-list";
import { prefersReducedMotion } from "../../lib/reduced-motion";
import { scrollerOf } from "../../lib/scroll-into-view";
import { useScrollAway } from "../../lib/use-scroll-away";
import { useRepZone } from "../../api/settings";
import { pastWhenOf } from "../../lib/time";
import { useMinute } from "../../lib/use-now";
import { cap } from "../../lib/words";
import { READ_COLUMN } from "../../components/page";
import { cn } from "../../lib/utils";
import type { RateRequest } from "../../store/chat-rating";
import type { ReplyText, TranscriptMessage } from "../../store/chat";
import { jobCardsUnderLatest } from "../../store/chat-transcript";
import type { Rating } from "./AnswerKeys";
import { DirectReplyView } from "./DirectReplyView";
import { HandoffWhisper } from "./HandoffWhisper";
import { LongChat, type ReadingPlace, showsEnd } from "./LongChat";
import { messageDividers } from "./message-dividers";
import { MessageErrorBoundary } from "./MessageErrorBoundary";
import type { QuotedReply } from "./quote-reply";
import { RepMessageView } from "./RepMessageView";
import { ReplyView } from "./ReplyView";
import { SelectionQuoteBar } from "./SelectionQuoteBar";
import { StatusLine } from "./StatusLine";
import { placeTeammateCodeCards, TeammateCodeCards } from "../cards/TeammateCodeCard";

/** Said while Atlas is at work and nothing has said on what. */
const ON_IT = "is working on it";

export function SessionMessages({
  sessionId = null,
  chatMode = "teammate",
  messages: transcript,
  opening,
  hasOlder = false,
  onShowOlder,
  canAct,
  onEdit,
  onAskAgain,
  onRate,
  onQuote,
  onResend,
  onDelete,
  plan,
  asks,
  settledIn,
  working = false,
  goesOn = false,
  stopping = false,
  statusLine = null,
  statusNote = null,
  hasAttachedCard = false,
  codeSession = null,
  teammate = null,
  teammateId = null,
  highlightedMessageId = null,
  unreadAfterMs = null,
  children,
}: {
  sessionId?: string | null;
  chatMode?: ChatMode;
  messages: TranscriptMessage[];
  opening: boolean;
  hasOlder?: boolean;
  onShowOlder?: () => void;
  canAct: boolean;
  onEdit: (id: string, text: string) => boolean;
  onAskAgain: () => void;
  onRate: (request: RateRequest) => void;
  onQuote?: ((quote: QuotedReply) => void) | undefined;
  onResend?: ((id: string) => boolean) | undefined;
  onDelete?: ((id: string) => boolean) | undefined;
  plan?: ReactNode;
  asks?: ReactNode;
  settledIn?: (replyId: string | null) => ReactNode;
  working?: boolean;
  /** At work on the user's answer, with nothing of its next reply here yet. */
  goesOn?: boolean | undefined;
  stopping?: boolean;
  statusLine?: string | null;
  statusNote?: string | null;
  hasAttachedCard?: boolean;
  highlightedMessageId?: string | null;
  /** An Atlas Code session: its prompts and replies are drawn full width, without bubbles. */
  codeSession?: CodeSessionView | null;
  /** The persistent Teammate owning this session, when any. */
  teammate?: TeammateView | null;
  /** Persistent Teammate id when rendering a Teammate chat (null for Normal Chats and Code). */
  teammateId?: string | null;
  /** Prior read watermark (ms) when opening an unread session, for the "New messages" divider. */
  unreadAfterMs?: number | null;
  children?: ReactNode;
}) {
  const [editing, setEditing] = useState<string | null>(null);
  const messages = jobCardsUnderLatest(transcript);
  const activeTeammateId = codeSession ? null : (teammateId ?? teammate?.id ?? null);
  const { data: teammateCodeSessions = [] } = useTeammateCodeSessions(activeTeammateId);
  const placedCodeCards = placeTeammateCodeCards(messages, teammateCodeSessions, { hasOlder });
  const questions = messages.filter((message) => message.role === "rep");
  const long = isLong(messages.length);
  const lastQuestion = questions.at(-1)?.id;
  const scroller = useFollowNewest(messages, lastQuestion, { long, working, statusLine });
  const reading = useReadingPlace(scroller, { messages, long });
  const longList = useRef<LegendListRef | null>(null);
  const { away, jumpToEnd: jumpToLatest } = useScrollAway(scroller, {
    scope: `${sessionId ?? ""}:${lastQuestion ?? ""}`,
    active: messages.length > 0,
    jumpOverride: () => {
      if (!long || !longList.current) return false;
      void longList.current.scrollToEnd({ animated: !prefersReducedMotion() });
      return true;
    },
  });

  const lastAsked = questions.at(-1);
  const last = messages.at(-1);
  const canAskAgain =
    !!lastAsked &&
    lastAsked.messageId !== null &&
    !lastAsked.compacted &&
    !(last?.role === "atlas" && last.comeback);
  const dividers = messageDividers(messages, { hasOlder, unreadAfterMs });
  const waiting = chatWaiting(
    messages.map((message) =>
      message.role === "rep"
        ? []
        : message.parts.flatMap((part) => (part.kind === "approval" ? [part] : [])),
    ),
  );
  const target = useStore($target);
  const aims = useStore($aims);
  const [picked, setPicked] = useState<LightMoves["picked"]>(null);
  const chatKey = sessionId ?? "";
  // A chat opened at one of its cards (a notice, "next") was opened for that card, so it is lit.
  const opened = target !== null && $inView.get()?.card === target;
  const [arrival, setArrival] = useState({
    key: chatKey,
    target: opened ? null : target,
    aims,
  });
  if (arrival.key !== chatKey) {
    setArrival({ key: chatKey, target: opened ? null : target, aims });
    setPicked(null);
  }
  const owner = lightOwner(waiting, { target, aims, arrival, picked });
  const litGroup = owner?.kind === "group" ? owner.id : null;
  const visit = useStore(useNavigator().$nav).visit;
  useChatArrivesLit(scroller, {
    arrival: `${sessionId ?? ""}:${visit}`,
    lit: owner ? `${owner.kind}:${owner.id}` : "",
    opening,
    long,
  });
  const onGroup = (group: string) => {
    if (litGroup === group) return;
    setPicked({ group, at: target, aims });
  };
  const unlitKey = waiting.singles
    .filter((id) => id !== (owner?.kind === "card" ? owner.id : ""))
    .join(" ");
  useEffect(() => unlight(unlitKey ? unlitKey.split(" ") : []), [unlitKey]);

  const drawMessage = (message: TranscriptMessage, index: number) => {
    const divider = dividers[index];
    const header =
      divider && (divider.unread || divider.timeAt !== null) ? (
        <>
          {divider.unread && <UnreadDivider />}
          {divider.timeAt !== null && (
            <TimeDivider
              at={divider.timeAt}
              firstAsked={divider.firstAsked}
              afterUnread={divider.unread}
            />
          )}
        </>
      ) : null;
    if (message.handoff) {
      return (
        <Fragment key={message.id}>
          {header}
          <MessageErrorBoundary rawContent={rawTextOf(message)}>
            <HandoffWhisper
              messageId={message.id}
              handoff={message.handoff}
              text={rawTextOf(message)}
            />
          </MessageErrorBoundary>
        </Fragment>
      );
    }
    const turnCodeCards =
      message.role === "atlas" ? (placedCodeCards.byReplyId.get(message.id) ?? []) : [];
    const direct = !codeSession && chatMode === "direct";
    const sharedReplyProps =
      message.role === "atlas"
        ? {
            reply: message,
            newest: message === last,
            litGroup,
            onGroup,
            highlighted: highlightedMessageId === message.id,
            working: message === last && working,
            stopping: message === last && stopping,
            statusLine,
            statusNote,
            rating: ratingOf(messages, index, onRate),
            askAgain:
              message === last && canAskAgain ? { run: onAskAgain, disabled: !canAct } : null,
            plan: message === last ? plan : undefined,
            goesOn: message === last && goesOn && !codeSession,
            asks: (
              <>
                {settledIn?.(message.id)}
                {turnCodeCards.length > 0 && <TeammateCodeCards cards={turnCodeCards} />}
                {message === last && asks}
                {/* Under the answer, as under a message just sent. */}
                {message === last && goesOn && !codeSession && !stopping && (
                  <StatusLine line={statusLine ?? ON_IT} note={statusNote} dots />
                )}
              </>
            ),
          }
        : null;
    return (
      <Fragment key={message.id}>
        {header}
        <MessageErrorBoundary rawContent={rawTextOf(message)}>
          {message.role === "rep" ? (
            <RepMessageView
              message={message}
              canAct={canAct}
              editing={editing === message.id}
              onEditing={(on) => setEditing(on ? message.id : null)}
              onEdit={(text) => onEdit(message.id, text)}
              onQuote={onQuote}
              onResend={onResend ? () => void onResend(message.id) : undefined}
              onDelete={onDelete ? () => void onDelete(message.id) : undefined}
            />
          ) : sharedReplyProps && codeSession ? (
            <CodeReplyView {...sharedReplyProps} onQuote={onQuote} />
          ) : sharedReplyProps && direct ? (
            <DirectReplyView {...sharedReplyProps} />
          ) : sharedReplyProps ? (
            <ReplyView {...sharedReplyProps} onQuote={onQuote} />
          ) : null}
        </MessageErrorBoundary>
      </Fragment>
    );
  };
  const above = hasOlder ? (
    <Button variant="wash" onClick={onShowOlder} className="self-center">
      Show earlier messages
    </Button>
  ) : null;
  const after = (
    <>
      {last?.role !== "atlas" && (
        <>
          {plan}
          {settledIn?.(null)}
          {asks}
          {/* Before its first word Atlas is at work all the same, under the question. */}
          {working && messages.length > 0 && (
            <StatusLine line={statusLine ?? ON_IT} note={statusNote} stopping={stopping} dots />
          )}
        </>
      )}
      {placedCodeCards.trailing.length > 0 && (
        <TeammateCodeCards cards={placedCodeCards.trailing} />
      )}
      {children}
    </>
  );

  return (
    <ChatMark value={teammate?.avatar_color ?? null}>
      <CardsTakeTurns value>
        <div className="relative flex min-h-0 flex-1 flex-col max-[900px]:flex-[1_0_auto]">
          {teammate && (
            <NewChatSky
              shown={messages.length === 0 && !opening && !hasAttachedCard}
              stand="page"
            />
          )}
          <section
            ref={scroller}
            role="log"
            aria-label="Messages"
            // Redrawn as the user scrolls, so the log stays quiet; `Announcer` says
            // Atlas's new words.
            aria-live={long ? "off" : undefined}
            // A click in the chat focuses the log, not main, which doesn't scroll on a wide window:
            // Home, End and the Page keys scroll what holds focus. -1 adds no Tab stop.
            tabIndex={-1}
            // Relative, so what sits absolutely inside a message (a step's "(done)" for
            // screen readers) scrolls with the log: placed by the page instead, it hung
            // below the chat and gave the page a long empty scroll. The last message ends
            // 56px above the box with the composer's 12px, clear of the 32px its words
            // fade over as they go under the box (SessionPage). It scrolls up and down
            // only: a lit card's dot light reaches 38px past the card's sides, past the
            // log's 20px edge on a narrow window, and scrolled the log sideways
            // (1024x720); its outer dots, already faded there, are clipped at the edge
            // instead. Room for a scrollbar on both sides, so its column stands under the
            // title and over the box whether or not it scrolls. Under 900 px the page
            // scrolls as one (the log grows, never shrinks): a short chat's log still
            // fills the column, so the box is at the foot, not under the one message. Cards side
            // by side measure the room beside the column by it (side-row.css).
            className="@container/log relative flex min-h-0 flex-1 flex-col overflow-x-hidden overflow-y-auto [scrollbar-gutter:stable_both-edges] pt-[18px] pb-11 outline-none max-[900px]:flex-[1_0_auto] max-[900px]:overflow-visible"
          >
            {long ? (
              <div data-log-column="" className={READ_COLUMN}>
                <LongChat
                  key={sessionId ?? ""}
                  sessionId={sessionId}
                  startAt={reading}
                  listRef={longList}
                  messages={messages}
                  draw={drawMessage}
                  header={above}
                  footer={after}
                  editing={editing}
                />
              </div>
            ) : (
              <div data-log-column="" className={cn(READ_COLUMN, "flex flex-col gap-3.5")}>
                {above}
                {messages.length === 0 &&
                  (opening ? (
                    <Opening />
                  ) : hasAttachedCard ? (
                    <AttachedCardInvite />
                  ) : (
                    <NewChatInvite codeSession={codeSession} teammate={teammate} />
                  ))}
                {messages.map(drawMessage)}
                {after}
              </div>
            )}
          </section>
          {onQuote && <SelectionQuoteBar containerRef={scroller} onQuote={onQuote} />}
          {away && (
            <div className="pointer-events-none absolute inset-x-0 bottom-2 z-10 flex justify-center max-[900px]:sticky max-[900px]:bottom-[84px] max-[900px]:h-0 max-[900px]:items-end max-[900px]:overflow-visible">
              <button
                type="button"
                data-raw="chip"
                onClick={jumpToLatest}
                className="leaf pointer-events-auto inline-flex items-center gap-1.5 rounded-[10px] px-3 py-1.5 text-faint font-medium text-ink"
              >
                <Icon name="down" size="xs" className="text-ink-2" />
                Jump to latest
              </button>
            </div>
          )}
        </div>
      </CardsTakeTurns>
    </ChatMark>
  );
}

function useFollowNewest(
  messages: TranscriptMessage[],
  lastQuestion: string | undefined,
  { long, working, statusLine }: { long: boolean; working: boolean; statusLine: string | null },
) {
  const scroller = useRef<HTMLElement | null>(null);
  const asked = useRef<string | undefined>(undefined);
  const shown = useRef({ first: undefined as string | undefined, height: 0 });

  useLayoutEffect(() => {
    const element = scroller.current;
    if (!element || long) return;
    const newQuestion = lastQuestion !== asked.current;
    asked.current = lastQuestion;
    const before = shown.current;
    shown.current = { first: messages[0]?.id, height: element.scrollHeight };
    if (before.first && messages[0]?.id !== before.first && !newQuestion) {
      element.scrollTop += element.scrollHeight - before.height;
      return;
    }
    if (newQuestion || showsEnd(element)) element.scrollTop = element.scrollHeight;
  }, [messages, lastQuestion, long, working, statusLine]);
  return scroller;
}

function useReadingPlace(
  log: RefObject<HTMLElement | null>,
  { messages, long }: { messages: TranscriptMessage[]; long: boolean },
): RefObject<ReadingPlace | null> {
  const place = useRef<ReadingPlace | null>(null);
  const messageCount = messages.length;
  const firstId = messages[0]?.id;
  const lastId = messages.at(-1)?.id;
  useLayoutEffect(() => {
    place.current = !long && log.current ? readingPlace(log.current) : null;
  }, [log, messageCount, firstId, lastId, long]);
  useEffect(() => {
    const element = log.current;
    if (!element || long) return;
    const onScroll = (event: Event) => {
      if (event.target instanceof Node && event.target.contains(element))
        place.current = readingPlace(element);
    };
    document.addEventListener("scroll", onScroll, { capture: true, passive: true });
    return () => document.removeEventListener("scroll", onScroll, { capture: true });
  }, [log, long]);
  return place;
}

function readingPlace(log: HTMLElement): ReadingPlace | null {
  const column = log.firstElementChild;
  if (!(column instanceof HTMLElement) || !column.hasAttribute("data-log-column")) return null;
  const first = column.querySelector<HTMLElement>(":scope > article[data-message]");
  const scroller = first ? scrollerOf(first) : null;
  if (!scroller) return null;
  if (showsEnd(scroller)) return { kind: "end" };
  const edge = scroller.getBoundingClientRect().top;
  for (let node = column.firstElementChild; node; node = node.nextElementSibling) {
    if (!(node instanceof HTMLElement)) continue;
    const id = node.dataset.message;
    if (!id || node.tagName !== "ARTICLE") continue;
    const rect = node.getBoundingClientRect();
    if (rect.bottom > edge) return { kind: "at", id, top: rect.top - edge };
  }
  return null;
}

function ratingOf(
  messages: TranscriptMessage[],
  index: number,
  onRate: (request: RateRequest) => void,
): Rating | null {
  const reply = messages[index];
  const asked = messages[index - 1];
  if (reply?.role !== "atlas" || reply.status === "streaming") return null;
  if (asked?.role !== "rep" || asked.messageId === null) return null;
  const askedId = asked.messageId;
  return { value: reply.rating, set: (rating) => onRate({ replyId: reply.id, askedId, rating }) };
}

function UnreadDivider() {
  return (
    <div
      data-unread-divider=""
      className="mt-2 flex items-center gap-2.5 text-label font-medium text-ink-2 select-none"
    >
      <span aria-hidden="true" className="h-px flex-1 bg-hair" />
      <span>New messages</span>
      <span aria-hidden="true" className="h-px flex-1 bg-hair" />
    </div>
  );
}

const TimeDivider = memo(function TimeDivider({
  at,
  firstAsked,
  afterUnread,
}: {
  at: number;
  firstAsked: boolean;
  afterUnread: boolean;
}) {
  const when = cap(pastWhenOf(at, useMinute(), useRepZone()));
  return (
    <p
      data-time-divider=""
      className={cn(
        "m-0 self-center text-[max(10px,0.6875rem)] font-medium tracking-[0.01em] text-ink-3 select-none",
        afterUnread ? "-mt-1.5" : "mt-2 first:mt-0",
      )}
    >
      {firstAsked && <span className="sr-only">You asked </span>}
      {when}
    </p>
  );
});

function Opening() {
  return <p className="m-0 self-center text-faint text-ink-3">Opening the session</p>;
}

function rawTextOf(message: TranscriptMessage): string {
  if (message.role === "rep") return message.text;
  const texts = message.parts.flatMap((part) => {
    if (part.kind === "text") return [part.text];
    if (part.kind === "message") return [part.content];
    if (part.kind === "correction") return [part.text];
    return [];
  });
  const joined = texts.join("\n\n").trim();
  return joined || JSON.stringify(message, null, 2);
}

/** Says each finished answer's words to a screen reader, once. */
export function Announcer({ messages }: { messages: TranscriptMessage[] }) {
  const last = messages.at(-1);
  const words =
    last?.role === "atlas" && last.status === "complete"
      ? last.parts
          .filter((part): part is ReplyText => part.kind === "text")
          .map((part) => part.text)
          .join("")
          .replace(/[*_`#>|~]/g, "")
      : "";
  return (
    <div aria-live="polite" className="sr-only">
      {words}
    </div>
  );
}
