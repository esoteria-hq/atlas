// A direct-chat Atlas reply: bubble-free full-width prose on the canvas with an expandable thinking
// block, its runs of steps as one line each (plain words only), and all shared Atlas cards.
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
import { AiChangeNote } from "./AiChangeNote";
import { askIn } from "../screen";
import { type AskAgain, AnswerKeys, type Rating } from "./AnswerKeys";
import { Bubble, ReactionPill } from "./bubble";
import { CloudComputerCard } from "./CloudComputerCard";
import { ComebackHead, NextLook } from "./Comeback";
import { CardsAnswerContext, FileCards, useSessionId } from "./FileCards";
import { MacPermissionCard } from "./MacPermissionCard";
import {
  Drafts,
  draftsFrom,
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
import { Lands } from "./Lands";
import { StatusLine } from "./StatusLine";
import { isChore, stepsDone } from "./steps";
import { WorkMark } from "./WorkMark";
import { VoiceMemoBubble } from "./VoiceMemoBubble";

export function DirectReplyView({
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
  plan,
  asks,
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
  const place = usePlace();
  const articleRef = useRef<HTMLElement | null>(null);
  const [arrives] = useState(streaming);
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
      className={cn(
        "group/answer flex min-w-0 flex-col gap-3 text-[0.875rem] leading-[1.6] text-ink",
        arrives && "lands",
      )}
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
        {newest && working && !goesOn && (
          <StatusLine
            line={statusLine}
            note={statusNote}
            stopping={stopping}
            done={stepsDone(reply)}
            heard={streaming && reply.parts.some(isRunning)}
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
        {keysShow && (
          <AnswerKeys
            text={withoutMedia(words)}
            newest={newest}
            rating={messageRating}
            askAgain={reply.error && !reply.heldOnYourKey ? null : askAgain}
            readAloudId={reply.id}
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
        {thinkingNow && <WorkMark done={0} working className="size-4" />}
        <span>{label}</span>
        <Icon name={open ? "down" : "chev"} size="xs" />
      </button>
      {open && lines.length > 0 && (
        <div
          data-thinking-lines=""
          className="mt-1.5 flex flex-col gap-1.5 border-l border-hair pl-4 text-meta leading-[1.55] text-ink-3"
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

  const drawn = chunks.map((chunk) => (chunk.kind === "part" ? chunk.part : undefined));

  return chunks.map((chunk, index) => {
    if (chunk.kind === "tool_group") {
      return (
        <Lands key={chunk.key} when={streaming}>
          <DirectToolSteps steps={chunk.steps} streaming={streaming} />
        </Lands>
      );
    }
    const { part } = chunk;
    switch (part.kind) {
      case "text":
        return (
          <Lands key={chunk.key} when={streaming} className="min-w-0">
            <ReplyWords text={part.text} streaming={streaming} />
          </Lands>
        );
      case "message":
        return <DirectSentMessage key={chunk.key} message={part} />;
      case "ai_change":
        return <AiChangeNote key={chunk.key} change={part} />;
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
        const run = draftsFrom(drawn, index, groups);
        return run && <Drafts key={part.card.id} parts={run} />;
      }
      case "screen_request":
      case "info_cards":
        return null;
    }
  });
}

const isRunning = (part: ReplyPart) => part.kind === "tool" && part.state === "running";

/** What a finished run of steps came to, in the words of its last one that did something; a run in
 * which nothing worked says so, never what it would have done. */
function endedWords(steps: readonly ToolStep[]): string {
  const missed = steps.at(-1)?.doing.trim();
  if (steps.every((step) => step.state === "failed"))
    return missed
      ? `Didn't work: ${missed.charAt(0).toLowerCase()}${missed.slice(1)}`
      : "Didn't work";
  const did = steps.filter((step) => step.state === "done");
  const last = did.filter((step) => !isChore(step)).at(-1) ?? did.at(-1) ?? steps.at(-1);
  return last?.did.trim() || (steps.length === 1 ? "Took a step" : "Worked on it");
}

/** A run of steps as one line: Atlas's mark filling as they finish, with the step it is on; once
 * they have, the whole mark and what came of them, quiet, and open to every step. */
function DirectToolSteps({ steps, streaming }: { steps: ToolStep[]; streaming: boolean }) {
  const [open, setOpen] = useState(false);
  const running = streaming ? (steps.find((step) => step.state === "running") ?? null) : null;
  // One step that failed on the way is in the opened list; the closed line is about the work.
  const allFailed = steps.every((step) => step.state === "failed");
  const finished = steps.filter((step) => step.state !== "running").length;
  return (
    <div data-tool-steps="" className="flex min-w-0 flex-col">
      <button
        type="button"
        data-raw="word"
        aria-expanded={open}
        onClick={() => setOpen((was) => !was)}
        className={cn(
          "group/steps inline-flex min-h-6 max-w-full min-w-0 items-center gap-2.5 self-start rounded-[6px] pr-1.5 text-left transition-colors duration-[220ms] hover:text-ink",
          running ? "text-body text-ink-2" : "text-meta text-ink-3",
        )}
      >
        {!running && allFailed ? (
          <span className="grid size-[18px] flex-none place-items-center">
            <StepCross />
          </span>
        ) : (
          <WorkMark done={finished} working={!!running} />
        )}
        <span className="min-w-0 truncate">
          {running ? running.doing || "Working" : endedWords(steps)}
          {!running && steps.length > 1 && ` · ${steps.length} steps`}
        </span>
        <Icon
          name={open ? "down" : "chev"}
          size="xs"
          className={cn(
            "opacity-60 transition-opacity group-hover/steps:opacity-100",
            running && !open && "opacity-0",
          )}
        />
      </button>
      {open && (
        <ol className="lands mt-2 mb-1 ml-[9px] flex list-none flex-col gap-2.5 border-l border-hair pl-[19.5px] text-meta">
          {steps.map((step) => {
            const now = streaming && step.state === "running";
            const summary = step.summary.trim();
            return (
              <li key={step.callId} className="relative flex min-w-0 flex-col gap-0.5">
                <StepDot state={now ? "now" : step.state === "done" ? "done" : "failed"} />
                <span className={now ? "text-ink" : "text-ink-2"}>
                  {now ? step.doing : step.did}
                </span>
                {!now && summary !== "" && summary !== step.did.trim() && (
                  <span className="text-faint text-ink-3">{summary}</span>
                )}
              </li>
            );
          })}
        </ol>
      )}
    </div>
  );
}

/** A step's place on the line its list hangs from: a printed dot, one still printing, a cross. */
function StepDot({ state }: { state: "now" | "done" | "failed" }) {
  return (
    <span className="absolute top-[3px] left-[-27px] grid size-3.5 place-items-center bg-paper-2">
      {state === "failed" ? (
        <StepCross />
      ) : (
        <span
          aria-hidden="true"
          data-mark={state}
          className={cn(
            "size-1.5 rounded-full bg-ink",
            state === "now" &&
              "animate-[prints_1.4s_ease-in-out_infinite_alternate] motion-reduce:animate-none motion-reduce:opacity-55",
          )}
        />
      )}
      <span className="sr-only">
        {state === "now" ? "Running" : state === "done" ? "Done" : "Failed"}:{" "}
      </span>
    </span>
  );
}

function StepCross() {
  return (
    <span
      aria-hidden="true"
      data-mark="failed"
      className="grid size-3.5 flex-none place-items-center rounded-full bg-paper-2 text-ink-3 shadow-[inset_0_0_0_1.2px_var(--color-ink-4)]"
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
