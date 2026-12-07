// The open session's messages (old Atlas `.msgs`): the user's and Atlas's, in one column.
import {
  type ReactNode,
  type RefObject,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { type ChatWaiting, chatWaiting } from "../../api/card-groups";
import { useStore } from "@nanostores/react";
import { $aims, $target, unlight } from "../../store/voice";
import { useNavigator } from "../../store/nav";
import { useChatArrivesLit } from "../shell/lit-in-view";
import { NewChatInvite } from "./new-chat-invite";
import { Button } from "../../components/ui/button";
import { isLong } from "../../components/long-list";
import { scrollerOf } from "../../lib/scroll-into-view";
import { whenOf } from "../../lib/time";
import { useMinute } from "../../lib/use-now";
import { READ_COLUMN } from "../../components/page";
import { cn } from "../../lib/utils";
import type { RateRequest } from "../../store/chat-rating";
import type { ReplyText, TranscriptMessage } from "../../store/chat";
import { jobCardsUnderLatest } from "../../store/chat-transcript";
import type { Rating } from "./AnswerKeys";
import { LongChat, type ReadingPlace, showsEnd } from "./LongChat";
import { RepMessageView } from "./RepMessageView";
import { ReplyView } from "./ReplyView";

export function SessionMessages({
  sessionId = null,
  messages: transcript,
  opening,
  hasOlder = false,
  onShowOlder,
  canAct,
  onEdit,
  onAskAgain,
  onRate,
  plan,
  asks,
  settledIn,
  working = false,
  jobLine = null,
  children,
}: {
  sessionId?: string | null;
  messages: TranscriptMessage[];
  opening: boolean;
  hasOlder?: boolean;
  onShowOlder?: () => void;
  canAct: boolean;
  onEdit: (id: string, text: string) => boolean;
  onAskAgain: () => void;
  onRate: (request: RateRequest) => void;
  plan?: ReactNode;
  asks?: ReactNode;
  settledIn?: (replyId: string | null) => ReactNode;
  working?: boolean;
  jobLine?: string | null;
  children?: ReactNode;
}) {
  const [editing, setEditing] = useState<string | null>(null);
  const messages = jobCardsUnderLatest(transcript);
  const questions = messages.filter((message) => message.role === "rep");
  const long = isLong(messages.length);
  const scroller = useFollowNewest(messages, questions.at(-1)?.id, { long, working, jobLine });
  const reading = useReadingPlace(scroller, { messages, long });

  const lastAsked = questions.at(-1);
  const last = messages.at(-1);
  const canAskAgain =
    !!lastAsked &&
    lastAsked.messageId !== null &&
    !lastAsked.compacted &&
    !(last?.role === "atlas" && last.comeback);
  const first = questions[0];
  const { newest, singles, groups } = chatWaiting(
    messages.map((message) =>
      message.role === "rep"
        ? []
        : message.parts.flatMap((part) => (part.kind === "approval" ? [part] : [])),
    ),
  );
  const target = useStore($target);
  const aims = useStore($aims);
  const [pickedGroup, setPickedGroup] = useState<{
    group: string;
    at: string | null;
    aims: number;
  } | null>(null);
  const newestKey = newest ? `${newest.kind}:${newest.id}` : "";
  const [arrival, setArrival] = useState({ key: newestKey, target, aims });
  if (arrival.key !== newestKey) {
    setArrival({ key: newestKey, target, aims });
    setPickedGroup(null);
  }
  const owner: ChatWaiting | null =
    pickedGroup &&
    pickedGroup.at === target &&
    pickedGroup.aims === aims &&
    groups.includes(pickedGroup.group)
      ? { kind: "group", id: pickedGroup.group }
      : target && (target !== arrival.target || aims !== arrival.aims) && singles.includes(target)
        ? { kind: "card", id: target }
        : newest;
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
    setPickedGroup({ group, at: target, aims });
  };
  const unlitKey = singles
    .filter((id) => id !== (owner?.kind === "card" ? owner.id : ""))
    .join(" ");
  useEffect(() => unlight(unlitKey ? unlitKey.split(" ") : []), [unlitKey]);

  const drawMessage = (message: TranscriptMessage, index: number) =>
    message.role === "rep" ? (
      <RepMessageView
        key={message.id}
        message={message}
        canAct={canAct}
        editing={editing === message.id}
        onEditing={(on) => setEditing(on ? message.id : null)}
        onEdit={(text) => onEdit(message.id, text)}
      />
    ) : (
      <ReplyView
        key={message.id}
        reply={message}
        newest={message === last}
        litGroup={litGroup}
        onGroup={onGroup}
        working={message === last && working}
        jobLine={jobLine}
        rating={ratingOf(messages, index, onRate)}
        askAgain={message === last && canAskAgain ? { run: onAskAgain, disabled: !canAct } : null}
        plan={message === last ? plan : undefined}
        asks={
          <>
            {settledIn?.(message.id)}
            {message === last && asks}
          </>
        }
      />
    );
  const above = (
    <>
      {hasOlder && (
        <Button variant="wash" onClick={onShowOlder} className="self-center">
          Show earlier messages
        </Button>
      )}
      {first && !hasOlder && (
        <p className="m-0 self-center text-[max(10px,0.6875rem)] tracking-[0.04em] text-ink-3">
          <span className="sr-only">You asked </span>
          <AskedWhen at={first.sentAt} />
        </p>
      )}
    </>
  );
  const after = (
    <>
      {last?.role !== "atlas" && (
        <>
          {plan}
          {settledIn?.(null)}
          {asks}
        </>
      )}
      {children}
    </>
  );

  return (
    <section
      ref={scroller}
      role="log"
      aria-label="Messages"
      // Redrawn as the user scrolls, so the log stays quiet; `Announcer` says Atlas's new words.
      aria-live={long ? "off" : undefined}
      // A click in the chat focuses the log, not main, which doesn't scroll on a wide window: Home,
      // End and the Page keys scroll what holds focus. -1 adds no Tab stop.
      tabIndex={-1}
      // Relative, so what sits absolutely inside a message (a step's "(done)" for screen readers)
      // scrolls with the log: placed by the page instead, it hung below the chat and gave the
      // page a long empty scroll (live 2026-10-20).
      // The last message ends 56px above the box with the composer's 12px, and
      // what scrolls under that edge fades over the last 32px instead of meeting the box.
      // It scrolls up and down only: a lit card's dot light reaches 38px past the card's sides,
      // past the log's 20px edge on a narrow window, and scrolled the log sideways (1024x720); its
      // outer dots, already faded there, are clipped at the edge instead.
      // Under 900 px the page scrolls as one (the log grows, never shrinks): a short chat's log
      // still fills the column, so the box is at the foot, not under the one message (R89).
      className="relative flex min-h-0 flex-1 flex-col overflow-x-hidden overflow-y-auto pt-[18px] pb-11 outline-none min-[901px]:[mask-image:linear-gradient(to_bottom,#000_calc(100%-32px),transparent)] max-[900px]:flex-[1_0_auto] max-[900px]:overflow-visible"
    >
      {long ? (
        <div data-log-column="" className={READ_COLUMN}>
          <LongChat
            key={sessionId ?? ""}
            sessionId={sessionId}
            startAt={reading}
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
          {messages.length === 0 && (opening ? <Opening /> : <NewChatInvite />)}
          {messages.map(drawMessage)}
          {after}
        </div>
      )}
    </section>
  );
}

function useFollowNewest(
  messages: TranscriptMessage[],
  lastQuestion: string | undefined,
  { long, working, jobLine }: { long: boolean; working: boolean; jobLine: string | null },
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
  }, [messages, lastQuestion, long, working, jobLine]);
  return scroller;
}

function useReadingPlace(
  log: RefObject<HTMLElement | null>,
  { messages, long }: { messages: TranscriptMessage[]; long: boolean },
): RefObject<ReadingPlace | null> {
  const place = useRef<ReadingPlace | null>(null);
  useLayoutEffect(() => {
    place.current = !long && log.current ? readingPlace(log.current) : null;
  }, [log, messages, long]);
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
  const shown = [
    ...log.querySelectorAll<HTMLElement>(":scope > [data-log-column] > article[data-message]"),
  ];
  const first = shown[0];
  const scroller = first ? scrollerOf(first) : null;
  if (!scroller) return null;
  if (showsEnd(scroller)) return { kind: "end" };
  const edge = scroller.getBoundingClientRect().top;
  const reading = shown.find((message) => message.getBoundingClientRect().bottom > edge);
  const id = reading?.dataset.message;
  return reading && id ? { kind: "at", id, top: reading.getBoundingClientRect().top - edge } : null;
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

function AskedWhen({ at }: { at: number }) {
  const when = whenOf(at, useMinute());
  return when.charAt(0).toUpperCase() + when.slice(1);
}

function Opening() {
  return <p className="m-0 self-center text-faint text-ink-3">Opening the session</p>;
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
