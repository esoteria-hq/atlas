// A direct-chat Atlas reply: bubble-free full-width prose on the canvas with an expandable thinking
// block, collapsible grouped tool steps (plain words only), and all shared Atlas cards.
import { type ReactNode, useRef, useState } from "react";
import { cardGroups, groupOf } from "../../api/card-groups";
import { Icon } from "../../components/icon";
import { usePlace } from "../../components/long-list";
import { withoutMedia } from "../../components/media-lines";
import { normalPath } from "../../lib/cloud-path";
import { cn } from "../../lib/utils";
import type { Correction, Reply, ReplyPart, SentMessage, ToolStep } from "../../store/chat";
import { useSomethingLit } from "../../store/lit-card";
import { underReply } from "../../store/reply";
import { CardGroupView } from "../approvals";
import { AskedCardsFor } from "../cards/AskedCards";
import { CodingJobCards } from "../cards/CodingJobCard";
import { InfoCards } from "../cards/InfoCards";
import { askIn } from "../screen";
import { type AskAgain, AnswerKeys, type Rating } from "./AnswerKeys";
import { ReactionPill } from "./bubble";
import { CloudComputerCard } from "./CloudComputerCard";
import { ComebackHead, NextLook } from "./Comeback";
import { DirectPromptBox } from "./DirectPromptView";
import { CardsAnswerContext, FileCards, useSessionId } from "./FileCards";
import { MacPermissionCard } from "./MacPermissionCard";
import { normalizeQuotedText, type QuotedReply } from "./quote-reply";
import {
  ChatCard,
  ratable,
  ReplyEnding,
  SeenInChat,
  sentPaths,
  UnnamedFiles,
  useCardsAnswer,
  useNewestFileOnceDone,
  wordsOf,
} from "./ReplyView";
import { ReplyWords } from "./ReplyWords";
import { SentFiles } from "./RepMessageView";
import { StatusLine } from "./StatusLine";
import { VoiceMemoBubble } from "./VoiceMemoBubble";

export function DirectReplyView({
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
}) {
  const streaming = reply.status === "streaming";
  const words = wordsOf(reply);
  const sentFiles = sentPaths(reply);
  const answer = useCardsAnswer(reply.id, streaming);
  const sessionId = useSessionId();
  useNewestFileOnceDone(streaming, words, sentFiles.join("\n"), reply.id, answer);
  const { callIds, infoCards, permission } = underReply(reply);
  const hasVisibleParts = reply.parts.some(
    (part) =>
      part.kind === "tool" ||
      part.kind === "message" ||
      part.kind === "approval" ||
      part.kind === "correction" ||
      (part.kind === "text" && part.text.trim() !== ""),
  );
  const comeback = hasVisibleParts || callIds.length > 0 ? reply.comeback : null;
  const handsOver = askIn(reply) !== null;
  const keysShow = !streaming && (!working || reply.status !== "complete");
  const messageRating = ratable(reply) ? rating : null;
  const replyQuote = normalizeQuotedText(withoutMedia(words));
  const place = usePlace();
  const articleRef = useRef<HTMLElement | null>(null);
  const hasThoughts = reply.thoughts.length > 0 || (streaming && reply.thought !== null);
  const hasOutput = reply.parts.some(
    (part) =>
      part.kind === "tool" ||
      part.kind === "message" ||
      (part.kind === "text" && part.text.trim() !== ""),
  );

  return (
    <article
      ref={articleRef}
      data-role="atlas"
      data-message={reply.id}
      data-direct-reply=""
      {...place}
      className="group/answer flex min-w-0 flex-col gap-3 text-[0.875rem] leading-[1.6] text-ink"
    >
      <CardsAnswerContext value={answer}>
        {comeback && <ComebackHead comeback={comeback} />}
        {hasThoughts && (
          <ThinkingBlock
            thoughts={reply.thoughts}
            activeThought={reply.thought}
            thoughtSeconds={reply.thoughtSeconds}
            thinkingNow={
              streaming && (reply.thought !== null || (!hasOutput && reply.thoughts.length > 0))
            }
          />
        )}
        <DirectParts
          parts={reply.parts}
          streaming={streaming}
          litGroup={litGroup}
          onGroup={onGroup}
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
        {keysShow && (
          <AnswerKeys
            text={withoutMedia(words)}
            newest={newest}
            rating={messageRating}
            askAgain={reply.error && !reply.heldOnYourKey ? null : askAgain}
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

function ThinkingBlock({
  thoughts,
  activeThought,
  thoughtSeconds,
  thinkingNow,
}: {
  thoughts: string[];
  activeThought: string | null;
  thoughtSeconds: number | null;
  thinkingNow: boolean;
}) {
  const phase = thinkingNow ? "thinking" : "done";
  const [toggle, setToggle] = useState<{ phase: "thinking" | "done"; open: boolean } | null>(null);
  const open = toggle?.phase === phase ? toggle.open : thinkingNow;
  const lines = thoughts.length > 0 ? thoughts : activeThought ? [activeThought] : [];
  const label = thinkingNow ? "Thinking…" : formatThoughtDuration(thoughtSeconds);

  return (
    <div data-thinking-block="" className="flex min-w-0 flex-col">
      <button
        type="button"
        data-raw="word"
        aria-expanded={open}
        onClick={() => setToggle({ phase, open: !open })}
        className="inline-flex max-w-full items-center gap-1.5 self-start rounded-[6px] py-0.5 pr-1.5 text-left text-meta text-ink-3 transition-colors hover:text-ink"
      >
        {thinkingNow && (
          <span aria-hidden="true" className="grid size-4 flex-none place-items-center">
            <WorkingDot />
          </span>
        )}
        <span>{label}</span>
        <Icon name={open ? "down" : "chev"} size="xs" />
      </button>
      {open && lines.length > 0 && (
        <div
          data-thinking-lines=""
          className="mt-1.5 flex flex-col gap-1.5 border-l-2 border-hair-2 pl-3 text-meta leading-[1.55] text-ink-3"
        >
          {lines.map((line, index) => (
            <p key={index} className="m-0 whitespace-pre-wrap [overflow-wrap:anywhere]">
              {line}
            </p>
          ))}
        </div>
      )}
    </div>
  );
}

function formatThoughtDuration(seconds: number | null): string {
  if (seconds === null) return "Thought";
  const whole = Math.round(seconds);
  return whole >= 1 ? `Thought for ${whole}s` : "Thought";
}

type DirectChunk =
  | { kind: "tool_group"; key: string; steps: ToolStep[] }
  | { kind: "part"; key: string; part: Exclude<ReplyPart, ToolStep> };

function groupDirectParts(parts: readonly ReplyPart[]): DirectChunk[] {
  const chunks: DirectChunk[] = [];
  for (let i = 0; i < parts.length; i += 1) {
    const part = parts[i];
    if (!part) continue;
    if (part.kind === "tool") {
      const prev = chunks.at(-1);
      if (prev?.kind === "tool_group") {
        prev.steps.push(part);
      } else {
        chunks.push({ kind: "tool_group", key: `tools:${part.callId}`, steps: [part] });
      }
      continue;
    }
    if (part.kind === "text" && !part.text.trim()) continue;
    if (part.kind === "screen_request" || part.kind === "info_cards") continue;
    const key =
      part.kind === "approval"
        ? `card:${part.card.id}`
        : part.kind === "correction"
          ? `corr:${part.id}`
          : part.kind === "message"
            ? `msg:${part.callId ?? i}`
            : `text:${i}`;
    chunks.push({ kind: "part", key, part });
  }
  return chunks;
}

function DirectParts({
  parts,
  streaming,
  litGroup,
  onGroup,
}: {
  parts: readonly ReplyPart[];
  streaming: boolean;
  litGroup: string | null;
  onGroup?: ((group: string) => void) | undefined;
}) {
  const groups = cardGroups(parts.filter((part) => part.kind === "approval"));
  const otherLit = useSomethingLit();
  const chunks = groupDirectParts(parts);

  return chunks.map((chunk) => {
    if (chunk.kind === "tool_group") {
      return <DirectToolSteps key={chunk.key} steps={chunk.steps} streaming={streaming} />;
    }
    const { part } = chunk;
    switch (part.kind) {
      case "text":
        return (
          <div key={chunk.key} className="min-w-0">
            <ReplyWords text={part.text} streaming={streaming} />
          </div>
        );
      case "message":
        return <DirectSentMessage key={chunk.key} message={part} />;
      case "correction":
        return <DirectCorrectionView key={chunk.key} correction={part} />;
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
    }
  });
}

function DirectToolSteps({ steps, streaming }: { steps: ToolStep[]; streaming: boolean }) {
  const [open, setOpen] = useState(false);
  const runningStep = streaming ? (steps.find((step) => step.state === "running") ?? null) : null;
  const anyFailed = steps.some((step) => step.state === "failed");
  const summaryLabel = runningStep
    ? runningStep.doing || "Working…"
    : steps.length === 1
      ? steps[0]?.did || "Used 1 step"
      : `Used ${steps.length} steps`;

  return (
    <div data-tool-steps="" className="flex min-w-0 flex-col">
      <button
        type="button"
        data-raw="word"
        aria-expanded={open}
        onClick={() => setOpen((was) => !was)}
        className="inline-flex max-w-full min-w-0 items-center gap-1.5 self-start rounded-[6px] py-0.5 pr-1.5 text-left text-meta text-ink-3 transition-colors hover:text-ink"
      >
        <span aria-hidden="true" className="grid size-4 flex-none place-items-center">
          {runningStep ? <WorkingDot /> : anyFailed ? <StepCross /> : <StepCheck />}
        </span>
        <span className="min-w-0 truncate">{summaryLabel}</span>
        <Icon name={open ? "down" : "chev"} size="xs" />
      </button>
      {open && (
        <ol className="mt-1.5 mb-0.5 flex list-none flex-col gap-1.5 border-l-2 border-hair-2 pl-3 text-meta">
          {steps.map((step) => {
            const running = streaming && step.state === "running";
            const headline = running ? step.doing : step.did;
            const summary = step.summary.trim();
            const showSummary = !running && summary !== "" && summary !== step.did.trim();
            return (
              <li key={step.callId} className="flex items-start gap-2 text-ink-2">
                <span
                  aria-hidden="true"
                  className="mt-0.5 grid size-4 flex-none place-items-center"
                >
                  {running ? <WorkingDot /> : step.state === "done" ? <StepCheck /> : <StepCross />}
                </span>
                <div className="flex min-w-0 flex-col gap-0.5">
                  <span className={cn(running ? "text-ink" : "text-ink-2")}>{headline}</span>
                  {showSummary && <span className="text-faint text-ink-3">{summary}</span>}
                </div>
              </li>
            );
          })}
        </ol>
      )}
    </div>
  );
}

function WorkingDot() {
  return (
    <span className="size-1.5 flex-none rounded-full bg-ink-3 animate-[working-dot_1.2s_ease-in-out_infinite] motion-reduce:animate-none" />
  );
}

function StepCheck() {
  return (
    <span
      data-mark="done"
      className="grid size-3.5 flex-none place-items-center rounded-full bg-ink text-paper-2"
    >
      <Icon name="check" size="xs" />
    </span>
  );
}

function StepCross() {
  return (
    <span
      data-mark="failed"
      className="grid size-3.5 flex-none place-items-center rounded-full text-ink-3 shadow-[inset_0_0_0_1.2px_var(--color-ink-4)]"
    >
      <Icon name="x" size="xs" />
    </span>
  );
}

function DirectSentMessage({ message }: { message: SentMessage }) {
  const sessionId = useSessionId();
  const files = [...message.images, ...(message.attachment ? [message.attachment] : [])];
  const said =
    message.voiceMemo && message.callId && sessionId ? (
      <VoiceMemoBubble sessionId={sessionId} callId={message.callId} content={message.content} />
    ) : message.content ? (
      <ReplyWords text={message.content} streaming={Boolean(message.streaming)} />
    ) : null;
  return (
    <div data-msgrow="" className="flex min-w-0 flex-col gap-2">
      {said && <div className="min-w-0">{said}</div>}
      {files.length > 0 && <FileCards paths={files.map((file) => normalPath(file.path))} />}
      {message.codingJobs.length > 0 && (
        <CodingJobCards sessionId={sessionId} ids={message.codingJobs} />
      )}
    </div>
  );
}

function DirectCorrectionView({ correction }: { correction: Correction }) {
  const queued = correction.messageId === null && !correction.problem;
  return (
    <div className="flex max-w-[85%] flex-col items-end gap-1 self-end">
      <SentFiles files={correction.files ?? []} />
      <div className={cn("contents", queued && "block opacity-80 transition-opacity duration-200")}>
        <DirectPromptBox text={correction.text} />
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
