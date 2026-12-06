// One of Atlas's replies (old Atlas `.at`): its messages, corrections and cards, never its steps
// (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
import { useQueryClient } from "@tanstack/react-query";
import { useStore } from "@nanostores/react";
import { type ReactNode, useEffect, useRef } from "react";
import type { SeenCard } from "../../../contract/generated";
import { useCardSeen } from "../../api/card-seen";
import {
  type CardsAnswer,
  namedFile,
  type SessionFile,
  sessionFilesKey,
  useSessionFiles,
} from "../../api/session-files";
import { useSources } from "../../api/sources";
import { usePlace } from "../../components/long-list";
import { mediaPaths, withoutMedia } from "../../components/media-lines";
import { normalPath } from "../../lib/cloud-path";
import { cn } from "../../lib/utils";
import type { CardPart, Correction, Reply, SentMessage } from "../../store/chat";
import { useSomethingLit } from "../../store/lit-card";
import { underReply } from "../../store/reply";
import { fileItem, usePaneShowing, useSidePane } from "../../store/side-pane";
import { ApprovalCardView, CardGroupView, ReceiptCard } from "../approvals";
import { cardGroups, groupOf } from "../../api/card-groups";
import { AskedCardsFor } from "../cards/AskedCards";
import { CodingJobCards } from "../cards/CodingJobCard";
import { InfoCards } from "../cards/InfoCards";
import { askIn } from "../screen";
import { useChatStores } from "./chat-context";
import { worthOf } from "../../api/worth";
import { type AskAgain, AnswerKeys, type Rating } from "./AnswerKeys";
import { Bubble, ReactionPill } from "./bubble";
import { ComebackHead, NextLook } from "./Comeback";
import { CloudComputerCard } from "./CloudComputerCard";
import { CardsAnswerContext, FileCards, SessionFileCards, useSessionId } from "./FileCards";
import { VoiceMemoBubble } from "./VoiceMemoBubble";
import { SentFiles } from "./RepMessageView";
import { StatusLine } from "./StatusLine";
import { useToolbar } from "../../components/use-toolbar";
import { ReplyWords } from "./ReplyWords";
import { MacPermissionCard } from "./MacPermissionCard";
import { HeldOnYourKey } from "./HeldOnYourKey";

export function ReplyView({
  reply,
  newest,
  litGroup = null,
  onGroup,
  working = false,
  jobLine = null,
  rating,
  askAgain,
  plan,
  asks,
}: {
  reply: Reply;
  newest: boolean;
  litGroup?: string | null;
  onGroup?: (group: string) => void;
  working?: boolean;
  jobLine?: string | null;
  plan?: ReactNode;
  asks?: ReactNode;
  rating: Rating | null;
  askAgain: AskAgain | null;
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
  const note = streaming ? reply.note : null;

  const lastMessage = shown.map((part) => part.kind).lastIndexOf("message");
  const endsOnMessage =
    lastMessage >= 0 && !shown.slice(lastMessage + 1).some((part) => part.kind === "text");
  const keysShow = !streaming && (!working || reply.status !== "complete");
  const paneShowing = usePaneShowing(sessionId);
  const messageRating = ratable(reply) ? rating : null;
  const place = usePlace();
  return (
    <article
      data-role="atlas"
      data-message={reply.id}
      {...place}
      className="group/answer flex min-w-0 flex-col gap-2.5 text-[0.875rem] leading-[1.55]"
    >
      <CardsAnswerContext value={answer}>
        {comeback && <ComebackHead comeback={comeback} />}
        <ReplyParts
          litGroup={litGroup}
          onGroup={onGroup}
          shown={shown}
          streaming={streaming}
          keys={keysShow}
          // Beside a message its keys take the narrow chat's width while the pane shows (the
          // user, 2026-11-06): they and their room step aside until it closes.
          room={!paneShowing}
          lastMessage={lastMessage}
          rating={messageRating}
          askAgain={askAgain}
        />
        {comeback && <NextLook at={comeback.nextLook} />}
        {permission && <MacPermissionCard wait={permission} />}
        {newest && working && (
          <StatusLine line={streaming ? (reply.statusLine ?? null) : jobLine} note={note} />
        )}
        <InfoCards cards={infoCards} />
        <AskedCardsFor sessionId={sessionId} callIds={callIds} />
        {handsOver && !plan && <CloudComputerCard reply={reply} newest={newest} />}
        {plan}
        {handsOver && plan && <CloudComputerCard reply={reply} newest={newest} />}
        <ReplyEnding reply={reply} words={words} />
        {!streaming && <UnnamedFiles answer={answer} words={words} sent={sentFiles} />}
        {asks}
        {keysShow && !endsOnMessage && (
          <AnswerKeys
            text={withoutMedia(words)}
            newest={newest}
            rating={messageRating}
            askAgain={askAgain}
          />
        )}
      </CardsAnswerContext>
    </article>
  );
}

const ratable = (reply: Reply) =>
  reply.parts.some(
    (part) => part.kind === "text" || part.kind === "tool" || part.kind === "message",
  );

function ReplyEnding({ reply, words }: { reply: Reply; words: string }) {
  return (
    <>
      {reply.status === "interrupted" && (
        <p className="m-0 text-faint text-ink-3">
          {words.trim() ? "Stopped." : "Stopped before it answered."}
        </p>
      )}
      {reply.error &&
        (reply.heldOnYourKey ? (
          <HeldOnYourKey error={reply.error} />
        ) : (
          <p role="alert" className="m-0 text-faint text-ink-3">
            {reply.error}
          </p>
        ))}
    </>
  );
}

/** The reply's parts in order: its messages (the keys beside each, while `keys`, in their room
 * while `room`), words, corrections and cards, a card group made in it drawn once, where its
 * first card was. */
function ReplyParts({
  litGroup,
  onGroup,
  shown,
  streaming,
  keys,
  room,
  lastMessage,
  rating,
  askAgain,
}: {
  litGroup: string | null;
  onGroup?: (group: string) => void;
  shown: Reply["parts"];
  streaming: boolean;
  keys: boolean;
  room: boolean;
  lastMessage: number;
  rating: Rating | null;
  askAgain: AskAgain | null;
}) {
  const groups = cardGroups(shown.filter((part) => part.kind === "approval"));
  const otherLit = useSomethingLit();
  return shown.map((part, index) => {
    switch (part.kind) {
      case "message":
        return (
          <SentMessageView
            key={part.callId ?? `m${index}`}
            message={part}
            room={room}
            keys={
              !keys ? null : (
                <AnswerKeys
                  beside
                  text={withoutMedia(part.content)}
                  newest={false}
                  rating={index === lastMessage ? rating : null}
                  askAgain={index === lastMessage ? askAgain : null}
                />
              )
            }
          />
        );
      case "text":
        return <ReplyWords key={index} text={part.text} streaming={streaming} />;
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

function wordsOf(reply: Reply): string {
  return reply.parts
    .flatMap((part) =>
      part.kind === "text" ? [part.text] : part.kind === "message" ? [part.content] : [],
    )
    .filter((text) => text.trim())
    .join("\n\n");
}

function sentPaths(reply: Reply): string[] {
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
  room,
  keys,
}: {
  message: SentMessage;
  /** Room beside the box for its keys, kept from Atlas's first word. */
  room: boolean;
  keys: ReactNode;
}) {
  const sessionId = useSessionId();
  const { ref: barRef, onKeyDown: barKeys, onFocus: barFocus } = useToolbar<HTMLDivElement>();
  const files = [...message.images, ...(message.attachment ? [message.attachment] : [])];
  const said =
    message.voiceMemo && message.callId && sessionId ? (
      <VoiceMemoBubble sessionId={sessionId} callId={message.callId} content={message.content} />
    ) : message.content ? (
      <ReplyWords text={message.content} streaming={false} />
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
            className="flex min-w-0 flex-col gap-2 rounded-[16px_16px_16px_6px] bg-paper-3 px-3.5 py-2.5"
          >
            {said}
          </div>
        )}
        {files.length > 0 && <FileCards paths={files.map((file) => normalPath(file.path))} />}
        {message.codingJobs.length > 0 && (
          <CodingJobCards sessionId={sessionId} ids={message.codingJobs} />
        )}
      </div>
      {room && (
        // As wide as the most keys a message has (Copy, the thumbs, Ask it again), so the box
        // keeps its width as they come once Atlas is done, and whichever of them show: added
        // later, they narrowed the box and its words jumped (desktop-v0.1.11, 2026-12-07).
        <div className="w-[118px] flex-none">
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
  return (
    <div className="flex max-w-[90%] flex-col items-end gap-1 self-end">
      <SentFiles files={correction.files ?? []} />
      <Bubble>{correction.text}</Bubble>
      {correction.reaction && <ReactionPill emoji={correction.reaction} />}
      {correction.messageId === null && !correction.problem && (
        <p role="status" className="m-0 text-faint text-ink-3">
          Waiting for Atlas to read this message.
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

function ChatCard({ part }: { part: CardPart }) {
  return (
    <>
      <SeenInChat cards={[{ card_id: part.card.id, card: "approval" }]}>
        <ApprovalCardView part={part} worth={worthOf(part.card)} settles />
      </SeenInChat>
      <ReceiptCard card={part.card} />
    </>
  );
}

function SeenInChat({ cards, children }: { cards: readonly SeenCard[]; children: ReactNode }) {
  const at = useRef<HTMLDivElement>(null);
  useCardSeen(at, cards);
  return <div ref={at}>{children}</div>;
}

const storedReplyId = (replyId: string) => (/^s\d+$/.test(replyId) ? replyId : null);

const answerNumber = (replyId: string) => Number(replyId.slice(1));

function useCardsAnswer(replyId: string, going: boolean): CardsAnswer {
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

function UnnamedFiles({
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
  const named = new Set(
    [...sent, ...mediaPaths(words)].map((path) => namedFile(files, path, answer)?.id),
  );
  const unnamed = newestOfEachName(files.filter((f) => answer.made(f) && !named.has(f.id)));
  return unnamed.length > 0 && <SessionFileCards files={unnamed} />;
}

function newestOfEachName(files: SessionFile[]): SessionFile[] {
  const seen = new Set<string>();
  return files.filter((file) => !seen.has(file.name) && Boolean(seen.add(file.name)));
}

function useNewestFileOnceDone(
  streaming: boolean,
  words: string,
  sent: string,
  replyId: string,
  answer: CardsAnswer,
) {
  const { chat, madeFiles } = useChatStores();
  const queries = useQueryClient();
  const sources = useSources();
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
        queryFn: () => sources.sessionFiles(sessionId),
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
  }, [streaming, words, sent, replyId, answer, sessionId, queries, sources, pane, chat, madeFiles]);
}

function storedAnswers(messages: readonly { id: string; role: string }[]): Set<string> {
  return new Set(
    messages.filter((m) => m.role === "atlas" && storedReplyId(m.id)).map((m) => m.id),
  );
}
