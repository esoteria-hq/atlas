// One of Atlas's replies (old Atlas `.at`): its messages, corrections and cards, never its steps
// (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
import { isCancelledError, useQueryClient } from "@tanstack/react-query";
import { useStore } from "@nanostores/react";
import { type ReactNode, type RefObject, useEffect, useEffectEvent, useRef } from "react";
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
import type { CardPart, Correction, Reply, SentMessage } from "../../store/chat";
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
import { type AskAgain, AnswerKeys, type Rating, WIDEST_KEYS } from "./AnswerKeys";
import { Bubble, ReactionPill } from "./bubble";
import { ComebackHead, NextLook } from "./Comeback";
import { CloudComputerCard } from "./CloudComputerCard";
import { CardsAnswerContext, FileCards, SessionFileCards, useSessionId } from "./FileCards";
import { normalizeQuotedText, type QuotedReply } from "./quote-reply";
import { VoiceMemoBubble } from "./VoiceMemoBubble";
import { SentFiles } from "./RepMessageView";
import { StatusLine } from "./StatusLine";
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
      className="group/answer flex min-w-0 flex-col gap-2.5 text-[0.875rem] leading-[1.55]"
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
          rating={messageRating}
          askAgain={askAgain}
          onQuote={onQuote}
          containerRef={articleRef}
        />
        {comeback && <NextLook at={comeback.nextLook} />}
        {permission && <MacPermissionCard wait={permission} />}
        {newest && working && (
          <StatusLine line={statusLine} note={statusNote} stopping={stopping} />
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
        return <ChatCard key={part.card.id} part={part} />;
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
  keys,
}: {
  message: SentMessage;
  keysRoom: boolean;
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
    <div
      className="group/msg flex max-w-[90%] min-w-0 items-center gap-1.5 self-start [[data-msgrow]+&]:-mt-1.5"
      data-msgrow=""
    >
      <div
        className={cn(
          "flex min-w-0 flex-col gap-2",
          (files.length > 0 || message.codingJobs.length > 0) && "min-w-[340px]",
        )}
      >
        {said && (
          <div
            data-message="atlas"
            className="flex min-w-0 flex-col gap-2 rounded-[16px_16px_16px_6px] bg-bubble-atlas px-3.5 py-2.5 shadow-[inset_0_0_0_1px_var(--color-bubble-atlas-edge)] transition-shadow group-data-[highlighted=true]/answer:ring-2 group-data-[highlighted=true]/answer:ring-ink/70 group-data-[highlighted=true]/answer:ring-offset-2 group-data-[highlighted=true]/answer:ring-offset-paper"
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
        <div className={cn(WIDEST_KEYS, "flex-none")}>
          {keys && (
            <div
              ref={barRef}
              role="toolbar"
              aria-label="Message actions"
              onKeyDown={barKeys}
              onFocus={barFocus}
              className="w-fit opacity-0 transition-opacity duration-150 group-focus-within/msg:opacity-100 group-hover/msg:opacity-100"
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

  const offerFrom = useEffectEvent((targetSessionId: string, files: SessionFile[]) => {
    const made = storedReplyId(replyId)
      ? files.filter(answer.made)
      : madeFiles.claim(replyId, files, storedAnswers(chat.$chat.get().messages));
    const named = [...sent.split("\n").filter(Boolean), ...mediaPaths(words)].flatMap(
      (path) => namedFile(files, path, answer) ?? [],
    );
    const sentHere = named.filter((file) => file.kind !== "image");
    for (const file of sentHere) pane.follow(targetSessionId, fileItem(file));
    const newest = sentHere.at(-1) ?? made.find((file) => file.kind !== "image");
    if (newest) pane.offer(targetSessionId, fileItem(newest));
  });

  useEffect(() => {
    const finished = wasStreaming.current && !streaming;
    wasStreaming.current = streaming;
    if (!finished || sessionId === null) return;
    let alive = true;
    const load = (retries = 0): void => {
      void queries
        .fetchQuery({
          queryKey: sessionFilesKey(sessionId),
          queryFn: () => filesApi.sessionFiles(sessionId),
        })
        .then(
          ({ files }) => {
            if (!alive || chat.$chat.get().sessionId !== sessionId) return;
            offerFrom(sessionId, files);
          },
          (error) => {
            if (
              isCancelledError(error) &&
              retries < 3 &&
              alive &&
              chat.$chat.get().sessionId === sessionId
            ) {
              load(retries + 1);
            }
          },
        );
    };
    load();
    return () => {
      alive = false;
    };
  }, [streaming, sessionId, queries, filesApi, chat]);
}

function storedAnswers(messages: readonly { id: string; role: string }[]): Set<string> {
  return new Set(
    messages.filter((m) => m.role === "atlas" && storedReplyId(m.id)).map((m) => m.id),
  );
}
