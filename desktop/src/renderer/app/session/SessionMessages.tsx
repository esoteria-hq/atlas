// The open session's messages (old Atlas `.msgs`): "You asked …" centred above them, then each of
// the rep's messages and Atlas's replies, 14px apart in a 760px column. They follow the newest
// words while the rep reads at the bottom, and a new question always brings them down. A long
// session opens at its newest messages, with a button for the earlier ones that keeps the rep's
// place. An empty session says what to do; a session still loading says so. A chat of more than
// `LONG_LIST` messages draws only those in view (`LongChat.tsx`), which follows its newest words
// itself; one that grows long opens where the user was reading.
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
import { isLong, scrollerOf } from "../../components/long-list";
import { whenOf } from "../../lib/time";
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
  /** The open session: another one's long chat opens at its own newest words. */
  sessionId?: string | null;
  messages: TranscriptMessage[];
  /** The session's history is loading. */
  opening: boolean;
  /** The session has earlier messages than those shown, which `onShowOlder` loads. */
  hasOlder?: boolean;
  onShowOlder?: () => void;
  /** Edit and ask again can go now: connected, the session loaded and no run going. */
  canAct: boolean;
  /** False when the edit couldn't go; the editor then stays open. */
  onEdit: (id: string, text: string) => boolean;
  onAskAgain: () => void;
  /** The rep's thumbs on a reply, the answer to their stored message `messageId`. */
  onRate: (request: RateRequest) => void;
  /** Where Atlas's job stands and its plan: inside its last reply under the step line, or after
   * the thread when the user's message is last. */
  plan?: ReactNode;
  /** What of Atlas's job needs the user, its questions and the routine it proposes: inside its
   * last reply under its words, above the keys, or after the thread when the user's message is
   * last. */
  asks?: ReactNode;
  /** The cards settled in reply `replyId` (null: after the thread), which stay where they were
   * asked: an answered or dismissed question's settled line. */
  settledIn?: (replyId: string | null) => ReactNode;
  /** The chat's turn is Atlas at work (`turns.ts`): its last reply shows the moving orb and has no
   * keys yet. */
  working?: boolean;
  /** The Status line while the job works between runs (on its helpers). */
  jobLine?: string | null;
  /** What follows the last message in the thread: the task's progress. */
  children?: ReactNode;
}) {
  const [editing, setEditing] = useState<string | null>(null);
  const messages = jobCardsUnderLatest(transcript);
  const questions = messages.filter((message) => message.role === "rep");
  // A long chat draws only the messages in view, and follows its newest words itself.
  const long = isLong(messages.length);
  const scroller = useFollowNewest(messages, questions.at(-1)?.id, { long, working, jobLine });
  const reading = useReadingPlace(scroller, { messages, long });

  // Ask it again asks the user's last question again, so the engine must have it, not compacted;
  // never under a Comeback's reply, which nobody asked for (the engine refuses it too).
  const lastAsked = questions.at(-1);
  const last = messages.at(-1);
  const canAskAgain =
    !!lastAsked &&
    lastAsked.messageId !== null &&
    !lastAsked.compacted &&
    !(last?.role === "atlas" && last.comeback);
  const first = questions[0];
  // R189 (after R171): the chat's newest waiting thing, a single card or a group, takes the light
  // as it arrives; every other waiting thing is unlit, its main key drawn quiet and its say line
  // not printed. The light moves with the user: a single card takes it by the voice layer's aim
  // (click, Tab, an arrow, as CardFrame aims), a group when focus or a click lands in it.
  const { newest, singles, groups } = chatWaiting(
    messages.map((message) =>
      message.role === "rep"
        ? []
        : message.parts.flatMap((part) => (part.kind === "approval" ? [part] : [])),
    ),
  );
  const target = useStore($target);
  // Each aim the user makes, the same card again included: a chat opened again finds the aim left
  // from before, and a press on that card is still a pick (VERIFY-FIX-R205).
  const aims = useStore($aims);
  // A group the user moved the light to, with the aim it found then and the aims made by then: it
  // holds the light until the user aims at something, or the light is moved to a card.
  const [pickedGroup, setPickedGroup] = useState<{
    group: string;
    at: string | null;
    aims: number;
  } | null>(null);
  // The newest thing arriving takes the light whatever was picked before it: a pick counts only
  // once made after it (the light moved, an aim since, or a group picked since).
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
  // R205: the chat arrives with its lit thing in view, its heading and its main key inside the
  // window, nearest its newest turn.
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
  // Every waiting single card but the one holding the light is unlit, so the voice layer lights
  // only that one (`litNow`). A card the user aims at (click, Tab, an arrow) takes the light:
  // `owner` follows `$target`, and a group they had picked lets it go.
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
          {/* R53: the day and time; "You asked" is said, not drawn. */}
          <span className="sr-only">You asked </span>
          {askedWhen(first.sentAt)}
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
      // A long chat draws its messages again as the user scrolls back to them: no news, so its log
      // says nothing, and the chat's live region says Atlas's new words (`Announcer`).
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
      {/* R63: the page's reading column, the same string; the log scrolls at the pane's edge. A
          long chat's header, messages and footer sit in it too (merge B1, test pair P6). */}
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

/** The messages' scroller: it follows the newest words while the user reads at the bottom, a new
 * question brings it down, and earlier messages put above keep the user's place. Only what the chat
 * says moves it: drawn again for the light moving (a press on a card's key aims at that card), it
 * stays put, or a card grown since (its question's line) would carry the key from under the
 * pointer before the press lets go. */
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

/** Where the user reads in the chat drawn whole in `log`, noted as it changes and as they scroll,
 * for the long chat it may grow into (more messages, or earlier ones shown). Nothing while long. */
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

/** The message at the top of what the user sees of a chat drawn whole, by its id, and how far
 * down the screen it starts; or that they read its end. */
function readingPlace(log: HTMLElement): ReadingPlace | null {
  // Its messages sit in the reading column (R63), the log's one child (merge B1).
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

/** The thumbs on the reply at `index`, once the engine has stored the rep's message it answers:
 * the one just before it. A reply still being written, or with no message of the rep's before it,
 * has none. */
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

/** When the first question was asked: "Today 9:58 am", "Yesterday 4:10 pm" or "Sep 18". */
function askedWhen(sentAt: number): string {
  const when = whenOf(sentAt);
  return when.charAt(0).toUpperCase() + when.slice(1);
}

function Opening() {
  return <p className="m-0 self-center text-faint text-ink-3">Opening the session</p>;
}

/** Says each finished answer's words to a screen reader, once, as old Atlas's status line did. */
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
