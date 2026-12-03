// One of Atlas's replies (old Atlas `.at`), the full column. A Comeback's opens with its divider and
// what it is watching, and says its next look under its parts (`Comeback.tsx`), once it shows the
// user something. In the order they happened: each message
// Atlas sent (SendToUser) in a grey box of its own, back-to-back ones close together, its words with
// the images below them or the file it sent alone, and the answer's keys beside the box the user
// points at; words of a reply from before Atlas talked through SendToUser (markdown, repaired
// while streaming); the user's corrections in their ink bubble; and the approval cards Atlas made
// (what would go out, with its yes, Edit and Dismiss). Its tool steps and thoughts never show
// (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md): while it works, the orb moves under
// it with the Status line beside it, and a Mac permission it waits on is a card. Then its info
// cards and the asked cards its calls asked for (`AskedCards.tsx`), as the Reply module gives them
// (`store/reply.ts`); on an earlier reply, the cloud computer card when a step used the cloud
// computer's screen; on the newest reply, its job's standing line, with its cloud computer card
// under it. Then what
// ended it, the files it made without sending them, what of its job needs the user and its
// questions and proposed routine on the newest reply, and, for a reply that doesn't end on a message
// (one from before SendToUser), the keys under it once its job is done or waits on the user.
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
  /** The chat's lit card group (R171, R189): the newest waiting thing, or the group the user moved
   * the light to; null while a single card holds it. */
  litGroup?: string | null;
  /** The user moved into a group (focus or a click): it takes the light (R189). */
  onGroup?: (group: string) => void;
  /** The chat's turn is Atlas at work, on the newest reply (between its runs too; `turns.ts`): the
   * orb moves under it with the Status line, and its keys wait, so they come once, under the whole
   * answer, when the turn is over or waits on the user. A reply that failed or was stopped shows
   * them anyway. */
  working?: boolean;
  /** The Status line while that turn works between runs ("is running background tasks" while
   * its helpers work), shown on the newest reply when no run streams. */
  jobLine?: string | null;
  /** Where Atlas's job stands, inside the newest reply under what it said; the cloud computer card
   * goes under it. */
  plan?: ReactNode;
  /** What of Atlas's job needs the user, its questions and proposed routine, inside the newest
   * reply under its words, above its keys. */
  asks?: ReactNode;
  /** Set once the engine has stored the question the reply answers. */
  rating: Rating | null;
  /** Set on the last reply while there is a question to ask again. */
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
  // A Comeback still at work, or one that stays silent, shows nothing yet: no marks either.
  const comeback = shown.length > 0 || callIds.length > 0 ? reply.comeback : null;
  // Atlas asked the user for a step on the cloud computer: its hand-over card goes under what it
  // said, and the newest reply's under its job's standing line. Nothing else of the computer is a
  // card in the reply; the chat's Cloud computer entry opens it.
  const handsOver = askIn(reply) !== null;
  const note = streaming ? reply.note : null;

  // The keys sit beside the last message Atlas sent when the reply ends on one.
  const lastMessage = shown.map((part) => part.kind).lastIndexOf("message");
  const endsOnMessage =
    lastMessage >= 0 && !shown.slice(lastMessage + 1).some((part) => part.kind === "text");
  // A finished answer's keys wait while the chat's job is still Atlas at work (between its runs too).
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
          keys={keysShow && !paneShowing}
          lastMessage={lastMessage}
          rating={messageRating}
          askAgain={askAgain}
        />
        {comeback && <NextLook at={comeback.nextLook} />}
        {permission && <MacPermissionCard wait={permission} />}
        {/* While the chat's turn is Atlas at work, its run going or its job between runs (on its
          helpers, after a reload), so a working job never looks dead; never while it waits. */}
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

/** A reply that failed before Atlas wrote or did anything has nothing to rate. */
const ratable = (reply: Reply) =>
  reply.parts.some(
    (part) => part.kind === "text" || part.kind === "tool" || part.kind === "message",
  );

/** How the reply ended when it didn't finish: stopped, or the error it ended on. */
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

/** The reply's parts in order: its messages (the keys beside each, while `keys`), words,
 * corrections and cards, a card group made in it drawn once, where its first card was (GLOSSARY:
 * Card group). */
function ReplyParts({
  litGroup,
  onGroup,
  shown,
  streaming,
  keys,
  lastMessage,
  rating,
  askAgain,
}: {
  litGroup: string | null;
  onGroup?: (group: string) => void;
  shown: Reply["parts"];
  streaming: boolean;
  keys: boolean;
  lastMessage: number;
  rating: Rating | null;
  askAgain: AskAgain | null;
}) {
  const groups = cardGroups(shown.filter((part) => part.kind === "approval"));
  // R171 (H3), R189: the chat's lit group (SessionMessages decides which waiting thing holds the
  // light). A letter opened in it takes the light (R148).
  const otherLit = useSomethingLit();
  return shown.map((part, index) => {
    switch (part.kind) {
      case "message":
        return (
          <SentMessageView
            key={part.callId ?? `m${index}`}
            message={part}
            keys={
              // Beside a message its keys take the narrow chat's width while the pane shows
              // (the user, 2026-11-06): they step aside until it closes.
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
        // A card Atlas made in this chat lives in the chat, priced like on
        // Approvals; showing it makes it what a spoken "approve" acts on, so it is lit until
        // the user lights another.
        const group = groupOf(groups, part);
        if (group)
          return group[0] === part ? (
            // R189: focus or a click inside the group gives it the light.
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
        // Atlas's steps stay in its Trace (`shown` leaves them out).
        return null;
    }
  });
}

/** What Atlas said in the reply: its messages' words, and words of a reply from before. */
function wordsOf(reply: Reply): string {
  return reply.parts
    .flatMap((part) =>
      part.kind === "text" ? [part.text] : part.kind === "message" ? [part.content] : [],
    )
    .filter((text) => text.trim())
    .join("\n\n");
}

/** The paths of the files Atlas's messages in the reply carry, in order. */
function sentPaths(reply: Reply): string[] {
  return reply.parts.flatMap((part) =>
    part.kind === "message"
      ? [...part.images, ...(part.attachment ? [part.attachment] : [])].map((file) =>
          normalPath(file.path),
        )
      : [],
  );
}

/** One message Atlas sent, on the left: its words in a grey box of their own (a voice memo's words
 * are its memo, played there), and under the box the images and the file it sent as their cards (a
 * cloud computer file's, or a Mac file's), with no box of their own. */
function SentMessageView({ message, keys }: { message: SentMessage; keys: ReactNode }) {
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
    // Back-to-back messages sit close, as one sender's do; a message's keys show beside it while
    // the user points at or tabs into it.
    <div
      className="group/msg flex max-w-[90%] min-w-0 items-center gap-1.5 self-start [[data-msgrow]+&]:-mt-1.5"
      data-msgrow=""
    >
      <div
        className={cn(
          "flex min-w-0 flex-col gap-2",
          // A file's card keeps room for its name and keys: beside a narrow chat (a preview open)
          // a short message shrank to its words and the card to nothing (live 2026-11-06).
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
        {/* Its files stand under the words' box, as an answer's own file cards do (the user,
            2026-11-06: a card in a grey box beside cards without one read as two designs). */}
        {files.length > 0 && <FileCards paths={files.map((file) => normalPath(file.path))} />}
        {/* The coding jobs it names, their cards under its words, which they never replace. */}
        {message.codingJobs.length > 0 && (
          <CodingJobCards sessionId={sessionId} ids={message.codingJobs} />
        )}
      </div>
      {keys && (
        <div
          ref={barRef}
          role="toolbar"
          aria-label="Message actions"
          onKeyDown={barKeys}
          onFocus={barFocus}
          className="flex-none opacity-0 transition-opacity duration-150 group-focus-within/msg:opacity-100 group-hover/msg:opacity-100"
        >
          {keys}
        </div>
      )}
    </div>
  );
}

/** The rep's words, sent while Atlas worked, inside the reply where the run took them in. */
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

/** A card in the reply; once a purchase or a paid quote settled, its receipt card follows it. */
function ChatCard({ part }: { part: CardPart }) {
  return (
    <>
      {/* Not aimed as it shows (R189): the chat lights its newest waiting thing itself
          (SessionMessages), a group included, so a card drawn later never takes the light from a
          newer group. */}
      <SeenInChat cards={[{ card_id: part.card.id, card: "approval" }]}>
        <ApprovalCardView part={part} worth={worthOf(part.card)} settles />
      </SeenInChat>
      <ReceiptCard card={part.card} />
    </>
  );
}

/** A card in the chat is told seen by the rule Needs you's are (Seen): the Cards log reads a
 * Comeback's card, which lives in the chat, and no other card a chat holds. */
function SeenInChat({ cards, children }: { cards: readonly SeenCard[]; children: ReactNode }) {
  const at = useRef<HTMLDivElement>(null);
  useCardSeen(at, cards);
  return <div ref={at}>{children}</div>;
}

/** The answer's id as the engine stored it (`s<message id>`, chat-history.ts), or null for a live
 * one whose id is still the window's. */
const storedReplyId = (replyId: string) => (/^s\d+$/.test(replyId) ? replyId : null);

/** The stored answer's number (`s<n>`'s n). */
const answerNumber = (replyId: string) => Number(replyId.slice(1));

/** The answer as its file cards stand in it (`CardsAnswer`): whether a published file was made in
 * it (a stored answer knows its own id; a live one, the files it claimed as it finished,
 * `store/made-files.ts`), and whether one was made before it (an earlier stored answer's, or one
 * whose answer isn't known). */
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

/** The files an answer made but neither sent nor named on a MEDIA: line, so none goes missing from
 * the chat: cards at its end. */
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

/** The first of each name in `files`, which the engine lists newest first: a file made again
 * under its name stands for the versions it replaced, as the engine's own lists keep it. */
function newestOfEachName(files: SessionFile[]): SessionFile[] {
  const seen = new Set<string>();
  return files.filter((file) => !seen.has(file.name) && Boolean(seen.add(file.name)));
}

/** When an answer finishes here, the engine has published every file it named: read them again,
 * claim for a live answer the files no other answer has, move the side pane to each file it sent
 * that is a newer version of the one the pane shows (`follow`), and offer its newest file other
 * than a picture to the pane, which takes it only while empty and not closed by the user in this
 * session. An answer read back from history offers nothing. */
function useNewestFileOnceDone(
  streaming: boolean,
  words: string,
  /** The paths its messages carry, one per line. */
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
        // A picture shows small in the answer and opens large, never in the pane.
        const sentHere = named.filter((file) => file.kind !== "image");
        for (const file of sentHere) pane.follow(sessionId, fileItem(file));
        const newest = sentHere.at(-1) ?? made.find((file) => file.kind !== "image");
        if (newest) pane.offer(sessionId, fileItem(newest));
      });
  }, [streaming, words, sent, replyId, answer, sessionId, queries, sources, pane, chat, madeFiles]);
}

/** The ids of the answers the engine has stored, which own their files by id. */
function storedAnswers(messages: readonly { id: string; role: string }[]): Set<string> {
  return new Set(
    messages.filter((m) => m.role === "atlas" && storedReplyId(m.id)).map((m) => m.id),
  );
}
