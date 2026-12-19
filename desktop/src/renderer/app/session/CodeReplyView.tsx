// One of Atlas's replies in an Atlas Code session: full width, no bubbles, every step in the order
// it happened (its thinking, grouped reads, inline diffs, live shell output, the reviewer's check),
// with Atlas's words as plain prose between them. Approvals stay Atlas's own cards.
import { type ReactNode, useContext, useRef } from "react";
import type {
  ActionLine,
  ApprovalCard,
  CodeGrantScope,
  SeenCard,
} from "../../../contract/generated";
import { cardGroups, groupOf } from "../../api/card-groups";
import { useCardSeen } from "../../api/card-seen";
import { useCodeSessionGrant } from "../../api/code-sessions";
import { worthOf } from "../../api/worth";
import { Icon } from "../../components/icon";
import { usePlace } from "../../components/long-list";
import { withoutMedia } from "../../components/media-lines";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { normalPath } from "../../lib/cloud-path";
import { cn } from "../../lib/utils";
import type { CardPart, Correction, Reply, ReplyPart, ToolStep } from "../../store/chat";
import { useSomethingLit } from "../../store/lit-card";
import { underReply } from "../../store/reply";
import { ApprovalCardView, CardGroupView, DecideContext, ReceiptCard } from "../approvals";
import { AskedCardsFor } from "../cards/AskedCards";
import { CodingJobCards } from "../cards/CodingJobCard";
import { InfoCards } from "../cards/InfoCards";
import { type AskAgain, AnswerKeys, type Rating } from "./AnswerKeys";
import { ReactionPill } from "./bubble";
import {
  ADVISOR_TOOL,
  CodeAdvisorCard,
  CodeDiffCard,
  CodeGenericStep,
  CodeReadGroup,
  CodeScriptCard,
  CodeShellCard,
  CodeThinkingBlock,
  CodeWorktreeTaskCard,
  EDIT_TOOLS,
  isWorktreeTaskStep,
  READ_TOOLS,
  SCRIPT_TOOL,
  SHELL_TOOLS,
} from "./CodeStepCards";
import { FileCards, useSessionId } from "./FileCards";
import { HeldOnYourKey } from "./HeldOnYourKey";
import { MacPermissionCard } from "./MacPermissionCard";
import { normalizeQuotedText, type QuotedReply } from "./quote-reply";
import { ReplyErrorCard } from "./ReplyErrorCard";
import { ReplyWords } from "./ReplyWords";
import { SentFiles } from "./RepMessageView";
import { StatusLine } from "./StatusLine";

/** A reply's parts as the thread draws them: reads and searches in a row become one group. */
type Drawn = { kind: "reads"; steps: ToolStep[] } | { kind: "part"; part: ReplyPart; at: number };

function drawnParts(parts: readonly ReplyPart[]): Drawn[] {
  const drawn: Drawn[] = [];
  parts.forEach((part, at) => {
    if (part.kind === "text" && !part.text.trim()) return;
    if (part.kind === "tool" && READ_TOOLS.has(part.name)) {
      const last = drawn.at(-1);
      if (last?.kind === "reads") last.steps.push(part);
      else drawn.push({ kind: "reads", steps: [part] });
      return;
    }
    drawn.push({ kind: "part", part, at });
  });
  return drawn;
}

export function CodeReplyView({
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
  onGroup?: ((group: string) => void) | undefined;
  working?: boolean;
  stopping?: boolean;
  statusLine?: string | null;
  statusNote?: string | null;
  rating: Rating | null;
  askAgain: AskAgain | null;
  onQuote?: ((quote: QuotedReply) => void) | undefined;
  plan?: ReactNode;
  asks?: ReactNode;
}) {
  const streaming = reply.status === "streaming";
  const hasPendingApproval = reply.parts.some(
    (part) => part.kind === "approval" && part.card.status === "pending",
  );
  const thinkingStreaming = streaming && working && !hasPendingApproval;
  const words = wordsOf(reply);
  const sessionId = useSessionId();
  const { callIds, infoCards, permission } = underReply(reply);
  const place = usePlace();
  const articleRef = useRef<HTMLElement | null>(null);
  const keysShow = !streaming && (!working || reply.status !== "complete");
  const quote = normalizeQuotedText(withoutMedia(words));
  const thoughtEntries = reply.thoughtDetails?.length
    ? reply.thoughtDetails
    : reply.thoughts.length > 0
      ? reply.thoughts.map((text) => ({ text }))
      : undefined;
  return (
    <article
      ref={articleRef}
      data-role="atlas"
      data-message={reply.id}
      data-code-reply=""
      {...place}
      className="group/answer flex min-w-0 flex-col gap-2.5 self-stretch text-body leading-[1.55] text-ink"
    >
      <CodeThinkingBlock
        thoughts={thoughtEntries}
        thought={reply.thought}
        streaming={thinkingStreaming}
      />
      <CodeParts parts={reply.parts} streaming={streaming} litGroup={litGroup} onGroup={onGroup} />
      {permission && <MacPermissionCard wait={permission} />}
      {newest && working && <StatusLine line={statusLine} note={statusNote} stopping={stopping} />}
      <InfoCards cards={infoCards} sessionId={sessionId} />
      <AskedCardsFor sessionId={sessionId} callIds={callIds} />
      {plan}
      {reply.status === "interrupted" && (
        <p className="m-0 flex items-center gap-1.5 text-faint text-ink-3">
          <Icon name="stop" size="xs" />
          {words.trim() ? "You stopped this response." : "You stopped this before Atlas answered."}
        </p>
      )}
      {reply.error &&
        (reply.heldOnYourKey ? (
          <HeldOnYourKey error={reply.error} />
        ) : (
          <ReplyErrorCard error={reply.error} askAgain={askAgain} />
        ))}
      {asks}
      {keysShow && (
        <AnswerKeys
          text={withoutMedia(words)}
          newest={newest}
          rating={rated(reply) ? rating : null}
          askAgain={reply.error && !reply.heldOnYourKey ? null : askAgain}
          onQuote={
            onQuote && quote
              ? () => onQuote({ messageId: reply.id, role: "atlas", text: quote })
              : undefined
          }
          containerRef={articleRef}
        />
      )}
    </article>
  );
}

function CodeParts({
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
  const sessionId = useSessionId();
  return drawnParts(parts).map((drawn, index) => {
    if (drawn.kind === "reads")
      return <CodeReadGroup key={`reads:${drawn.steps[0]?.callId ?? index}`} steps={drawn.steps} />;
    const { part, at } = drawn;
    switch (part.kind) {
      case "tool":
        return <CodeStep key={part.callId} step={part} />;
      case "text":
        return (
          <div key={`text:${at}`} data-code-prose="" className="min-w-0 text-body text-ink">
            <ReplyWords text={part.text} streaming={streaming} />
          </div>
        );
      case "message": {
        const files = [...part.images, ...(part.attachment ? [part.attachment] : [])];
        return (
          <div
            key={part.callId ?? `message:${at}`}
            data-code-prose=""
            className="flex min-w-0 flex-col gap-2 text-body text-ink"
          >
            {part.content && <ReplyWords text={part.content} streaming={Boolean(part.streaming)} />}
            {files.length > 0 && <FileCards paths={files.map((file) => normalPath(file.path))} />}
            {part.codingJobs.length > 0 && (
              <CodingJobCards sessionId={sessionId} ids={part.codingJobs} />
            )}
          </div>
        );
      }
      case "correction":
        return <CodeCorrection key={part.id} correction={part} />;
      case "approval": {
        const group = groupOf(groups, part);
        if (!group) return <ChatCard key={part.card.id} part={part} />;
        if (group[0] !== part) return null;
        const lit = part.card.group === litGroup && !otherLit;
        return (
          <div
            key={part.card.id}
            className="contents"
            onFocusCapture={() => part.card.group && onGroup?.(part.card.group)}
            onPointerDownCapture={() => part.card.group && onGroup?.(part.card.group)}
          >
            <SeenInChat cards={group.map((each) => ({ card_id: each.card.id, card: "approval" }))}>
              <CardGroupView parts={group} lit={lit} />
            </SeenInChat>
          </div>
        );
      }
      case "info_cards":
      case "screen_request":
        return null;
    }
  });
}

function CodeStep({ step }: { step: ToolStep }) {
  if (EDIT_TOOLS.has(step.name)) return <CodeDiffCard step={step} />;
  if (SHELL_TOOLS.has(step.name)) return <CodeShellCard step={step} />;
  if (step.name === SCRIPT_TOOL || step.detail?.kind === "script") {
    return <CodeScriptCard step={step} />;
  }
  if (step.name === ADVISOR_TOOL) return <CodeAdvisorCard step={step} />;
  if (isWorktreeTaskStep(step)) return <CodeWorktreeTaskCard step={step} />;
  return <CodeGenericStep step={step} />;
}

/** A message the user sent while Atlas worked, as a quiet note where the run took it in. */
function CodeCorrection({ correction }: { correction: Correction }) {
  const queued = correction.messageId === null && !correction.problem;
  return (
    <div
      data-code-correction=""
      className={cn(
        "flex min-w-0 flex-col gap-1 border-l-2 border-l-ink-3 py-0.5 pl-3",
        queued && "opacity-80",
      )}
    >
      <span className="text-label text-ink-3">You added</span>
      <SentFiles files={correction.files ?? []} />
      <p className="m-0 text-body whitespace-pre-wrap text-ink [overflow-wrap:anywhere]">
        {correction.text}
      </p>
      {correction.reaction && <ReactionPill emoji={correction.reaction} />}
      {queued && (
        <p role="status" className="m-0 text-faint text-ink-3">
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

interface CodeGrantTarget {
  scope: CodeGrantScope;
  pattern: string;
}

function shellCommandToken(command: string): string {
  for (const raw of command.trim().split(/\s+/)) {
    if (!raw) continue;
    if (/^[A-Za-z_][A-Za-z0-9_]*=/.test(raw)) continue;
    const cleaned = raw.replace(/^['"]|['"]$/g, "");
    return cleaned.split("/").filter(Boolean).at(-1) ?? cleaned;
  }
  return "";
}

function codeCardSource(card: ApprovalCard): { app: string; lines: readonly ActionLine[] } | null {
  if (card.body.kind === "tool.action") {
    return { app: card.body.tool_action.app, lines: card.body.tool_action.lines };
  }
  if (card.body.kind === "auto_review.action") {
    return { app: card.body.auto_review.app, lines: card.body.auto_review.lines };
  }
  return null;
}

function codeGrantTargetOf(card: ApprovalCard): CodeGrantTarget | null {
  if (card.status !== "pending") return null;
  const source = codeCardSource(card);
  if (!source || source.app !== "Atlas Code") return null;
  const { lines } = source;
  if (
    lines.some((line) => line.label === "Unsandboxed" && /^(true|yes)$/i.test(line.value.trim()))
  ) {
    return null;
  }
  const commandLine = lines.find((line) => line.label === "Command" && line.value.trim());
  if (commandLine) {
    const token = shellCommandToken(commandLine.value);
    return token
      ? { scope: "shell_prefix", pattern: token }
      : { scope: "tool", pattern: "CodeShell" };
  }
  if (card.yes_word === "Edit" || card.summary.startsWith("Edit ")) {
    return { scope: "tool", pattern: "CodeEdit" };
  }
  if (card.yes_word === "Write" || card.summary.startsWith("Write ")) {
    return { scope: "tool", pattern: "CodeWrite" };
  }
  if (
    lines.some((line) => line.label === "Allow mutations") ||
    card.summary.toLowerCase().includes("script")
  ) {
    return { scope: "tool", pattern: "CodeScript" };
  }
  if (card.yes_word === "Run" && card.summary.toLowerCase().includes("command")) {
    return { scope: "tool", pattern: "CodeShell" };
  }
  return null;
}

function CodeAllowForSession({
  card,
  target,
  deciding,
}: {
  card: ApprovalCard;
  target: CodeGrantTarget;
  deciding: boolean;
}) {
  const sessionId = useSessionId();
  const onDecide = useContext(DecideContext);
  const grant = useCodeSessionGrant();
  const targetSession = sessionId || card.session_id;

  const allow = async () => {
    const res = await attempt(
      grant.mutateAsync({
        session_id: targetSession,
        scope: target.scope,
        pattern: target.pattern,
      }),
    );
    if (!res.ok) {
      toast(
        res.error instanceof Error && res.error.message
          ? res.error.message
          : "Atlas couldn't save that session grant.",
      );
      return;
    }
    onDecide(card.id, "approve", "pressed", undefined, card.state_revision ?? 1);
  };

  return (
    <div data-code-allow-session="" className="mt-1 flex items-center">
      <Button
        type="button"
        variant="ghost"
        size="sm"
        disabled={deciding || grant.isPending}
        onClick={() => void allow()}
      >
        Allow for session
      </Button>
    </div>
  );
}

function ChatCard({ part }: { part: CardPart }) {
  const grantTarget = codeGrantTargetOf(part.card);
  return (
    <>
      <SeenInChat cards={[{ card_id: part.card.id, card: "approval" }]}>
        <ApprovalCardView part={part} worth={worthOf(part.card)} settles />
      </SeenInChat>
      {grantTarget && (
        <CodeAllowForSession card={part.card} target={grantTarget} deciding={part.deciding} />
      )}
      <ReceiptCard card={part.card} />
    </>
  );
}

function SeenInChat({ cards, children }: { cards: readonly SeenCard[]; children: ReactNode }) {
  const at = useRef<HTMLDivElement>(null);
  useCardSeen(at, cards);
  return <div ref={at}>{children}</div>;
}

function wordsOf(reply: Reply): string {
  return reply.parts
    .flatMap((part) =>
      part.kind === "text" ? [part.text] : part.kind === "message" ? [part.content] : [],
    )
    .filter((text) => text.trim())
    .join("\n\n");
}

function rated(reply: Reply): boolean {
  if (reply.status === "interrupted" && !wordsOf(reply).trim()) return false;
  return reply.parts.some(
    (part) => part.kind === "text" || part.kind === "tool" || part.kind === "message",
  );
}
