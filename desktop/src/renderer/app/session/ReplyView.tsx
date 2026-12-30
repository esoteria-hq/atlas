// One of Atlas's replies (old Atlas `.at`): its messages, corrections and cards, never its steps
// (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
import { useQueryClient } from "@tanstack/react-query";
import { useStore } from "@nanostores/react";
import { type ReactNode, type RefObject, useEffect, useRef, useState } from "react";
import type { SeenCard } from "../../../contract/generated";
import { useCardSeen } from "../../api/card-seen";
import {
  type CardsAnswer,
  namedFile,
  type SessionFile,
  sessionFilesKey,
  useSessionFiles,
} from "../../api/session-files";
import { useFilesApi } from "../../api/published-files";
import { Icon } from "../../components/icon";
import { usePlace } from "../../components/long-list";
import { mediaPaths, withoutMedia } from "../../components/media-lines";
import { normalPath } from "../../lib/cloud-path";
import { cn } from "../../lib/utils";
import type { CardPart, Correction, Reply, ReplyPart, SentMessage } from "../../store/chat";
import { useSomethingLit } from "../../store/lit-card";
import { underReply } from "../../store/reply";
import { fileItem, useSidePane } from "../../store/side-pane";
import { ApprovalCardView, CardGroupView, ReceiptCard } from "../approvals";
import { cardGroups, groupOf } from "../../api/card-groups";
import { AskedCardsFor } from "../cards/AskedCards";
import { CodingJobCards } from "../cards/CodingJobCard";
import { InfoCards } from "../cards/InfoCards";
import { askIn } from "../screen";
import { useChatStores } from "./chat-context";
import { AiChangeNote } from "./AiChangeNote";
import { worthOf } from "../../api/worth";
import { type AskAgain, AnswerKeys, type Rating } from "./AnswerKeys";
import { Bubble, ReactionPill } from "./bubble";
import { ComebackHead, NextLook } from "./Comeback";
import { CloudComputerCard } from "./CloudComputerCard";
import { CardsAnswerContext, FileCards, SessionFileCards, useSessionId } from "./FileCards";
import { normalizeQuotedText, type QuotedReply } from "./quote-reply";
import { VoiceMemoBubble } from "./VoiceMemoBubble";
import { SideRow } from "./SideRow";
import { SentFiles } from "./RepMessageView";
import { StatusLine } from "./StatusLine";
import { stepsDone } from "./steps";
import { useToolbar } from "../../components/use-toolbar";
import { ReplyWords } from "./ReplyWords";
import { MacPermissionCard } from "./MacPermissionCard";
import { HeldOnYourKey } from "./HeldOnYourKey";
import { ReplyErrorCard } from "./ReplyErrorCard";

export function ReplyView({
  reply,
  newest,
  litGroup = null,
  onGroup,
  working = false,
  goesOn = false,
  stopping = false,
  statusLine = null,
  statusNote = null,
  rating,
  askAgain,
  onQuote,
  plan,
  asks,
  highlighted = false,
}: {
  reply: Reply;
  newest: boolean;
  litGroup?: string | null;
  onGroup?: (group: string) => void;
  working?: boolean;
  /** Its Status line stands under what the user answered, at its end. */
  goesOn?: boolean | undefined;
  stopping?: boolean;
  statusLine?: string | null;
  statusNote?: string | null;
  plan?: ReactNode;
  asks?: ReactNode;
  rating: Rating | null;
  askAgain: AskAgain | null;
  onQuote?: ((quote: QuotedReply) => void) | undefined;
  highlighted?: boolean | undefined;
}) {
  const streaming = reply.status === "streaming";
  const words = wordsOf(reply);
  const sentFiles = sentPaths(reply);
  const answer = useCardsAnswer(reply.id, streaming);
  const sessionId = useSessionId();
  useNewestFileOnceDone(streaming, words, sentFiles.join("\n"), reply.id, answer);
  const shown = reply.parts.filter(
    (part) => part.kind !== "tool" && (part.kind !== "text" || part.text.trim()),
  );
  const { callIds, infoCards, permission } = underReply(reply);
  const comeback = shown.length > 0 || callIds.length > 0 ? reply.comeback : null;
  const handsOver = askIn(reply) !== null;

  const lastMessage = shown.map((part) => part.kind).lastIndexOf("message");
  const endsOnMessage =
    lastMessage >= 0 && !shown.slice(lastMessage + 1).some((part) => part.kind === "text");
  const keysShow = !streaming && (!working || reply.status !== "complete");
  const messageRating = ratable(reply) ? rating : null;
  const replyQuote = normalizeQuotedText(withoutMedia(words));
  const place = usePlace();
  const articleRef = useRef<HTMLElement | null>(null);
  return (
    <article
      ref={articleRef}
      data-role="atlas"
      data-message={reply.id}
      data-highlighted={highlighted ? "true" : undefined}
      {...place}
      className="group/answer flex min-w-0 flex-col gap-2.5 text-[0.875rem] leading-[1.6] text-ink"
    >
      <CardsAnswerContext value={answer}>
        {comeback && <ComebackHead comeback={comeback} />}
        <ReplyParts
          replyId={reply.id}
          litGroup={litGroup}
          onGroup={onGroup}
          shown={shown}
          streaming={streaming}
          keys={keysShow}
          keysRoom
          lastMessage={lastMessage}
          newest={newest}
          rating={messageRating}
          askAgain={askAgain}
          onQuote={onQuote}
          containerRef={articleRef}
        />
        {comeback && <NextLook at={comeback.nextLook} />}
        {permission && <MacPermissionCard wait={permission} />}
        {newest && working && !goesOn && (
          <StatusLine
            line={statusLine}
            note={statusNote}
            stopping={stopping}
            done={stepsDone(reply)}
          />
        )}
        <InfoCards cards={infoCards} sessionId={sessionId} />
        <AskedCardsFor sessionId={sessionId} callIds={callIds} />
        {handsOver && !plan && <CloudComputerCard reply={reply} newest={newest} />}
        {plan}
        {handsOver && plan && <CloudComputerCard reply={reply} newest={newest} />}
        <ReplyEnding reply={reply} words={words} askAgain={askAgain} />
        {!streaming && <UnnamedFiles answer={answer} words={words} sent={sentFiles} />}
        {asks}
        {keysShow && !endsOnMessage && (
          <AnswerKeys
            text={withoutMedia(words)}
            newest={newest}
            rating={messageRating}
            askAgain={reply.error && !reply.heldOnYourKey ? null : askAgain}
            readAloudId={reply.id}
            onQuote={
              onQuote && replyQuote
                ? () => onQuote({ messageId: reply.id, role: "atlas", text: replyQuote })
                : undefined
            }
            containerRef={articleRef}
          />
        )}
      </CardsAnswerContext>
    </article>
  );
}

export const ratable = (reply: Reply) => {
  if (reply.status === "interrupted" && !wordsOf(reply).trim()) return false;
  return reply.parts.some(
    (part) => part.kind === "text" || part.kind === "tool" || part.kind === "message",
  );
};

export function ReplyEnding({
  reply,
  words,
  askAgain,
}: {
  reply: Reply;
  words: string;
  askAgain: AskAgain | null;
}) {
  return (
    <>
      {reply.status === "interrupted" && (
        <p className="m-0 flex items-center gap-1.5 text-faint text-ink-3">
          <span
            aria-hidden="true"
            className="grid size-4 flex-none place-items-center rounded-[4px] bg-paper text-ink-2"
          >
            <Icon name="stop" size="xs" />
          </span>
          <span>
            {words.trim()
              ? "You stopped this response."
              : "You stopped this before Atlas answered."}
          </span>
        </p>
      )}
      {reply.error &&
        (reply.heldOnYourKey ? (
          <HeldOnYourKey error={reply.error} />
        ) : (
          <ReplyErrorCard error={reply.error} askAgain={askAgain} />
        ))}
    </>
  );
}

/** The reply's parts in order, a card group made in it drawn once, where its first card was. */
function ReplyParts({
  replyId,
  litGroup,
  onGroup,
  shown,
  streaming,
  keys,
  keysRoom,
  lastMessage,
  newest,
  rating,
  askAgain,
  onQuote,
  containerRef,
}: {
  replyId: string;
  litGroup: string | null;
  onGroup?: ((group: string) => void) | undefined;
  shown: Reply["parts"];
  streaming: boolean;
  keys: boolean;
  keysRoom: boolean;
  lastMessage: number;
  newest: boolean;
  rating: Rating | null;
  askAgain: AskAgain | null;
  onQuote?: ((quote: QuotedReply) => void) | undefined;
  containerRef: RefObject<HTMLElement | null>;
}) {
  const groups = cardGroups(shown.filter((part) => part.kind === "approval"));
  const otherLit = useSomethingLit();
  return shown.map((part, index) => {
    switch (part.kind) {
      case "message": {
        const messageText = withoutMedia(part.content);
        const messageQuote = normalizeQuotedText(messageText);
        return (
          <SentMessageView
            key={part.callId ?? `m${index}`}
            message={part}
            keysRoom={keysRoom}
            ends={index === lastMessage}
            newest={newest}
            keys={
              !keys ? null : (
                <AnswerKeys
                  beside
                  text={messageText}
                  newest={false}
                  rating={index === lastMessage ? rating : null}
                  askAgain={index === lastMessage ? askAgain : null}
                  readAloudId={index === lastMessage ? replyId : undefined}
                  onQuote={
                    onQuote && messageQuote
                      ? () => onQuote({ messageId: replyId, role: "atlas", text: messageQuote })
                      : undefined
                  }
                  containerRef={containerRef}
                />
              )
            }
          />
        );
      }
      case "text":
        return <ReplyWords key={index} text={part.text} streaming={streaming} />;
      case "ai_change":
        return <AiChangeNote key={index} change={part} />;
      case "correction":
        return <CorrectionView key={part.id} correction={part} />;
      case "approval": {
        const group = groupOf(groups, part);
        if (group)
          return group[0] === part ? (
            <div
              key={part.card.id}
              className="contents"
              onFocusCapture={() => part.card.group && onGroup?.(part.card.group)}
              onPointerDownCapture={() => part.card.group && onGroup?.(part.card.group)}
            >
              <SeenInChat
                cards={group.map((each) => ({ card_id: each.card.id, card: "approval" }))}
              >
                <CardGroupView parts={group} lit={part.card.group === litGroup && !otherLit} />
              </SeenInChat>
            </div>
          ) : null;
        const run = draftsFrom(shown, index, groups);
        return run && <Drafts key={part.card.id} parts={run} />;
      }
      case "screen_request":
      case "info_cards":
        return null;
      case "tool":
        return null;
    }
  });
}

export function wordsOf(reply: Reply): string {
  return reply.parts
    .flatMap((part) =>
      part.kind === "text" ? [part.text] : part.kind === "message" ? [part.content] : [],
    )
    .filter((text) => text.trim())
    .join("\n\n");
}

export function sentPaths(reply: Reply): string[] {
  return reply.parts.flatMap((part) =>
    part.kind === "message"
      ? [...part.images, ...(part.attachment ? [part.attachment] : [])].map((file) =>
          normalPath(file.path),
        )
      : [],
  );
}

function SentMessageView({
  message,
  keysRoom,
  ends,
  newest,
  keys,
}: {
  message: SentMessage;
  keysRoom: boolean;
  /** The reply's last message, whose keys are the reply's and stand under it. */
  ends: boolean;
  /** In the newest reply, where they show without a pointer. */
  newest: boolean;
  keys: ReactNode;
}) {
  const sessionId = useSessionId();
  const { ref: barRef, onKeyDown: barKeys, onFocus: barFocus } = useToolbar<HTMLDivElement>();
  const files = [...message.images, ...(message.attachment ? [message.attachment] : [])];
  const said =
    message.voiceMemo && message.callId && sessionId ? (
      <VoiceMemoBubble sessionId={sessionId} callId={message.callId} content={message.content} />
    ) : message.content ? (
      <ReplyWords text={message.content} streaming={Boolean(message.streaming)} />
    ) : null;
  return (
    <div className="group/msg relative flex w-full min-w-0 flex-col gap-1" data-msgrow="">
      <div
        className={cn(
          "flex min-w-0 flex-col gap-2",
          (files.length > 0 || message.codingJobs.length > 0) && "min-w-[340px]",
        )}
      >
        {said && (
          <div
            data-message="atlas"
            className="-mx-2.5 flex min-w-0 flex-col gap-2 rounded-[10px] px-2.5 text-ink transition-colors duration-[220ms] group-data-[highlighted=true]/answer:bg-paper-3"
          >
            {said}
          </div>
        )}
        {files.length > 0 && <FileCards paths={files.map((file) => normalPath(file.path))} />}
        {message.codingJobs.length > 0 && (
          <CodingJobCards sessionId={sessionId} ids={message.codingJobs} />
        )}
      </div>
      {keysRoom && !message.streaming && (
        <div className="flex-none">
          {keys && (
            <div
              ref={barRef}
              role="toolbar"
              aria-label="Message actions"
              onKeyDown={barKeys}
              onFocus={barFocus}
              className={cn(
                "w-fit transition-opacity duration-[220ms] group-focus-within/msg:opacity-100 group-hover/msg:opacity-100",
                ends
                  ? cn("-ml-1.5", !newest && "opacity-0")
                  : "absolute -top-1 right-0 rounded-[10px] bg-paper-2 opacity-0 shadow-(--shadow-card)",
              )}
            >
              {keys}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function CorrectionView({ correction }: { correction: Correction }) {
  const queued = correction.messageId === null && !correction.problem;
  return (
    <div className="flex max-w-[90%] flex-col items-end gap-1 self-end">
      <SentFiles files={correction.files ?? []} />
      <div className={cn("contents", queued && "block opacity-80 transition-opacity duration-200")}>
        <Bubble>{correction.text}</Bubble>
      </div>
      {correction.reaction && <ReactionPill emoji={correction.reaction} />}
      {queued && (
        <p role="status" className="m-0 flex items-center gap-1.5 text-faint text-ink-3">
          <span
            aria-hidden="true"
            className="size-1.5 flex-none rounded-full bg-ink-3 animate-[working-dot_1.2s_ease-in-out_infinite] motion-reduce:animate-none"
          />
          Atlas will read this next
        </p>
      )}
      {correction.problem && (
        <p
          role={correction.problem.kind === "uncertain" ? "status" : "alert"}
          className="m-0 text-faint text-ink-3"
        >
          {correction.problem.message}
        </p>
      )}
    </div>
  );
}

const standsAlone = (part: ReplyPart | undefined, groups: Map<string, CardPart[]>) =>
  part?.kind === "approval" && !groupOf(groups, part) ? part : null;

/** The cards to approve that follow each other from `index`, none grouped as one; null for one that
 * goes on from the card before it. */
export function draftsFrom(
  parts: readonly (ReplyPart | undefined)[],
  index: number,
  groups: Map<string, CardPart[]>,
): readonly CardPart[] | null {
  if (standsAlone(parts[index - 1], groups)) return null;
  const run: CardPart[] = [];
  for (let at = index; ; at++) {
    const next = standsAlone(parts[at], groups);
    if (!next) return run;
    run.push(next);
  }
}

/** Drafts side by side while any of them waits on the user; decided before the chat was opened,
 * each is its settled line, one under another. */
export function Drafts({ parts }: { parts: readonly CardPart[] }) {
  const waits = parts.some((part) => part.card.status === "pending");
  const [beside, setBeside] = useState(waits);
  if (waits && !beside) setBeside(true);
  if (!beside) return parts.map((part) => <ChatCard key={part.card.id} part={part} />);
  return (
    <SideRow pulls={false} wide={parts.length > 1}>
      {parts.map((part) => (
        <div
          key={part.card.id}
          data-alone={parts.length === 1 ? "" : undefined}
          className="flex flex-col gap-2.5"
        >
          <ChatCard part={part} />
        </div>
      ))}
    </SideRow>
  );
}

export function ChatCard({ part }: { part: CardPart }) {
  return (
    <>
      <SeenInChat cards={[{ card_id: part.card.id, card: "approval" }]}>
        <ApprovalCardView part={part} worth={worthOf(part.card)} settles />
      </SeenInChat>
      <ReceiptCard card={part.card} />
    </>
  );
}

export function SeenInChat({
  cards,
  children,
}: {
  cards: readonly SeenCard[];
  children: ReactNode;
}) {
  const at = useRef<HTMLDivElement>(null);
  useCardSeen(at, cards);
  return <div ref={at}>{children}</div>;
}

const storedReplyId = (replyId: string) => (/^s\d+$/.test(replyId) ? replyId : null);

const answerNumber = (replyId: string) => Number(replyId.slice(1));

export function useCardsAnswer(replyId: string, going: boolean): CardsAnswer {
  const claims = useStore(useChatStores().madeFiles.$claims);
  const stored = storedReplyId(replyId);
  if (stored === null) {
    const mine = new Set(claims[replyId] ?? []);
    return { made: (file) => mine.has(file.id), before: () => true, going };
  }
  return {
    made: (file) => file.replyId === stored,
    before: (file) => file.replyId === null || answerNumber(file.replyId) < answerNumber(stored),
    going,
  };
}

export function UnnamedFiles({
  answer,
  words,
  sent,
}: {
  answer: CardsAnswer;
  words: string;
  sent: string[];
}) {
  const sessionId = useSessionId();
  const files = useSessionFiles(sessionId).data ?? [];
  const named = new Set<string>();
  const namedNames = new Set<string>();
  for (const path of [...sent, ...mediaPaths(words)]) {
    const file = namedFile(files, path, answer);
    if (!file) continue;
    named.add(file.id);
    namedNames.add(file.name);
  }
  const unnamed = newestOfEachName(files.filter((f) => answer.made(f))).filter(
    (f) => !named.has(f.id) && !namedNames.has(f.name),
  );
  return unnamed.length > 0 && <SessionFileCards files={unnamed} />;
}

function newestOfEachName(files: SessionFile[]): SessionFile[] {
  const seen = new Set<string>();
  return files.filter((file) => !seen.has(file.name) && Boolean(seen.add(file.name)));
}

export function useNewestFileOnceDone(
  streaming: boolean,
  words: string,
  sent: string,
  replyId: string,
  answer: CardsAnswer,
) {
  const { chat, madeFiles } = useChatStores();
  const queries = useQueryClient();
  const filesApi = useFilesApi();
  const sessionId = useSessionId();
  const pane = useSidePane();
  const wasStreaming = useRef(streaming);
  useEffect(() => {
    const finished = wasStreaming.current && !streaming;
    wasStreaming.current = streaming;
    if (!finished || sessionId === null) return;
    void queries
      .fetchQuery({
        queryKey: sessionFilesKey(sessionId),
        queryFn: () => filesApi.sessionFiles(sessionId),
      })
      .then(({ files }) => {
        const made = storedReplyId(replyId)
          ? files.filter(answer.made)
          : madeFiles.claim(replyId, files, storedAnswers(chat.$chat.get().messages));
        const named = [...sent.split("\n").filter(Boolean), ...mediaPaths(words)].flatMap(
          (path) => namedFile(files, path, answer) ?? [],
        );
        const sentHere = named.filter((file) => file.kind !== "image");
        for (const file of sentHere) pane.follow(sessionId, fileItem(file));
        const newest = sentHere.at(-1) ?? made.find((file) => file.kind !== "image");
        if (newest) pane.offer(sessionId, fileItem(newest));
      });
  }, [
    streaming,
    words,
    sent,
    replyId,
    answer,
    sessionId,
    queries,
    filesApi,
    pane,
    chat,
    madeFiles,
  ]);
}

function storedAnswers(messages: readonly { id: string; role: string }[]): Set<string> {
  return new Set(
    messages.filter((m) => m.role === "atlas" && storedReplyId(m.id)).map((m) => m.id),
  );
}
