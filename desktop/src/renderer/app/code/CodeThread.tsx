// One coding session as a single calm thread: the user's turns as bubbles, the agent's tool calls
// folded into activity lines, its words as prose, a permission ask in place, and what it changed.
import { useState } from "react";
import type {
  CodingJobPermissionDecision,
  CodingJobStep,
  CodingJobWorkResult,
  CodingPendingPermission,
} from "../../../contract/generated";
import { UNDER_WAY, useCodingDirectActions, useCodingJobDiff } from "../../api/coding-jobs";
import { Icon } from "../../components/icon";
import { Markdown } from "../../components/markdown";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { CodeActivityGroup } from "./CodeActivityGroup";
import { splitPath } from "./diff-parse";

type Block =
  | { kind: "user"; text: string }
  | { kind: "activity"; steps: CodingJobStep[] }
  | { kind: "prose"; text: string };

/** The job's conversation as the thread shows it: consecutive tool calls folded into one group. */
function threadBlocks(read: Pick<CodingJobWorkResult, "entries">): Block[] {
  const blocks: Block[] = [];
  for (const entry of read.entries) {
    const text = entry.text.trim();
    if (entry.role === "user") {
      if (text) blocks.push({ kind: "user", text });
      continue;
    }
    const steps = entry.steps ?? [];
    if (steps.length > 0) {
      const last = blocks.at(-1);
      if (last?.kind === "activity") last.steps = [...last.steps, ...steps];
      else blocks.push({ kind: "activity", steps: [...steps] });
    }
    if (text) blocks.push({ kind: "prose", text });
  }
  return blocks;
}

function lastIndexOf<T>(items: readonly T[], test: (item: T) => boolean): number {
  for (let at = items.length - 1; at >= 0; at--) {
    const item = items[at];
    if (item !== undefined && test(item)) return at;
  }
  return -1;
}

const scrollToEnd = (element: HTMLElement | null) => element?.scrollIntoView?.({ block: "end" });

export function CodeThread({
  read,
  revision,
  echo,
  onOpenFile,
}: {
  read: CodingJobWorkResult;
  revision: string;
  /** A follow-up the user just sent that the job's conversation doesn't show yet. */
  echo: string | null;
  onOpenFile: (path: string) => void;
}) {
  const { card } = read;
  const going = UNDER_WAY.has(card.state);
  const blocks = threadBlocks(read);
  const summary = read.summary?.trim();
  // The job's summary stands in for its words only when it said none in the thread.
  if (!going && summary && !blocks.some((block) => block.kind === "prose"))
    blocks.push({ kind: "prose", text: summary });
  const showEcho =
    echo !== null && !blocks.some((block) => block.kind === "user" && block.text === echo.trim());
  if (showEcho) blocks.push({ kind: "user", text: echo });
  const lastActivity = lastIndexOf(blocks, (block) => block.kind === "activity");
  const endsInActivity = blocks.at(-1)?.kind === "activity";
  const lastAgent = lastIndexOf(blocks, (block) => block.kind !== "user");
  const changed = (card.changes?.files ?? 0) > 0;
  const pending = read.pending_permission ?? null;

  return (
    <div className="mx-auto flex w-full max-w-[780px] flex-col gap-4 px-6 pt-6 pb-4">
      {read.cut && (
        <p className="m-0 text-center text-faint text-ink-3">Only its latest work is shown.</p>
      )}
      <ol aria-label="Coding thread" className="m-0 flex list-none flex-col gap-4 p-0">
        {blocks.map((block, at) => (
          <li key={at} className="flex flex-col gap-3">
            {block.kind === "user" ? (
              <div className="max-w-[82%] self-end rounded-[16px_16px_6px_16px] bg-bubble-user px-3.5 py-2.5 text-body whitespace-pre-wrap text-bubble-user-ink shadow-[inset_0_0_0_1px_var(--color-bubble-user-edge)] [overflow-wrap:anywhere]">
                {block.text}
              </div>
            ) : block.kind === "activity" ? (
              <CodeActivityGroup
                steps={block.steps}
                running={going && at === lastActivity && endsInActivity}
              />
            ) : (
              <div className="text-body text-ink [overflow-wrap:anywhere]">
                <Markdown text={block.text} />
              </div>
            )}
            {changed && at === lastAgent && !going && (
              <ChangeStrip
                jobId={card.id}
                revision={revision}
                files={card.changes?.files ?? 0}
                onOpenFile={onOpenFile}
              />
            )}
          </li>
        ))}
      </ol>
      {going && !endsInActivity && !pending && (
        <CodeActivityGroup steps={[]} running fresh={lastAgent < 0} />
      )}
      {blocks.length === 0 && !going && !read.unavailable && (
        <p className="m-0 text-meta text-ink-3">This session has nothing to show yet.</p>
      )}
      {read.unavailable && <p className="m-0 text-meta text-ink-3">{read.unavailable}</p>}
      {card.state === "failed" && card.error && (
        <p
          role="alert"
          className="m-0 flex items-start gap-2 rounded-inset border border-hair-2 bg-paper px-3 py-2 text-meta text-ink-2"
        >
          <Icon name="alert" size="s" className="mt-0.5 flex-none text-ink" />
          <span className="min-w-0 flex-1">{card.error}</span>
        </p>
      )}
      {changed && (going || lastAgent < 0) && (
        <ChangeStrip
          jobId={card.id}
          revision={revision}
          files={card.changes?.files ?? 0}
          onOpenFile={onOpenFile}
        />
      )}
      {pending && <PermissionAsk jobId={card.id} permission={pending} />}
      <div
        key={`${read.entries.length}:${showEcho ? 1 : 0}:${pending ? 1 : 0}`}
        ref={scrollToEnd}
      />
    </div>
  );
}

function ChangeStrip({
  jobId,
  revision,
  files,
  onOpenFile,
}: {
  jobId: string;
  revision: string;
  files: number;
  onOpenFile: (path: string) => void;
}) {
  const read = useCodingJobDiff(jobId, true, revision);
  const listed = read.data?.files ?? [];
  return (
    <div
      role="group"
      aria-label="Changed files"
      className="flex flex-wrap items-center gap-1.5 text-faint text-ink-3"
    >
      <span className="mr-0.5">
        {files} {files === 1 ? "file" : "files"} changed
      </span>
      {listed.map((file) => (
        <button
          key={file.path}
          data-raw="chip"
          type="button"
          title={file.path}
          onClick={() => onOpenFile(file.path)}
          className="inline-flex max-w-[260px] items-center gap-1.5 rounded-full border border-hair bg-paper px-2.5 py-0.5 font-mono text-faint text-ink transition-colors hover:border-ink-4 hover:bg-paper-2"
        >
          <span className="truncate">{splitPath(file.path).name}</span>
          {file.binary ? (
            <span className="flex-none text-ink-3">bin</span>
          ) : (
            <span className="flex-none tabular-nums">
              {(file.added ?? 0) > 0 && <span className="text-ink">+{file.added}</span>}
              {(file.added ?? 0) > 0 && (file.removed ?? 0) > 0 && " "}
              {(file.removed ?? 0) > 0 && <span className="text-ink-3">−{file.removed}</span>}
            </span>
          )}
        </button>
      ))}
    </div>
  );
}

const DECISIONS: readonly {
  decision: CodingJobPermissionDecision;
  label: string;
  variant: "primary" | "quiet" | "deny";
}[] = [
  { decision: "allow_once", label: "Allow once", variant: "primary" },
  { decision: "allow_always", label: "Allow for session", variant: "quiet" },
  { decision: "deny", label: "Deny", variant: "deny" },
];

function PermissionAsk({
  jobId,
  permission,
}: {
  jobId: string;
  permission: CodingPendingPermission;
}) {
  const { replyPermission } = useCodingDirectActions();
  const [busy, setBusy] = useState(false);
  const answer = async (decision: CodingJobPermissionDecision) => {
    if (busy) return;
    setBusy(true);
    const res = await attempt(
      replyPermission({ job_id: jobId, request_id: permission.request_id, decision }),
    );
    setBusy(false);
    if (!res.ok)
      toast(res.error instanceof Error ? res.error.message : "Atlas couldn't send that answer.");
  };
  return (
    <section
      role="region"
      aria-label="Permission required"
      className="flex flex-col gap-2.5 rounded-paper border border-hair bg-paper p-3.5 shadow-(--shadow-card)"
    >
      <div className="flex items-center gap-2">
        <Icon name="shield" size="s" className="flex-none text-ink-2" />
        <span className="min-w-0 flex-1 text-meta font-medium text-ink">
          {permission.title || "The agent asks to go on"}
        </span>
        <span className="flex-none rounded-full border border-hair-2 bg-paper-2 px-2 py-0.5 font-mono text-label text-ink-3">
          {permission.tool}
        </span>
      </div>
      {permission.command && (
        <pre className="m-0 overflow-x-auto rounded-inset border border-hair-2 bg-paper-2 px-2.5 py-2 font-mono text-faint whitespace-pre-wrap text-ink-2">
          {permission.command}
        </pre>
      )}
      <div className="flex flex-wrap items-center gap-1.5">
        {DECISIONS.map(({ decision, label, variant }) => (
          <Button
            key={decision}
            type="button"
            size="sm"
            variant={variant}
            disabled={busy}
            onClick={() => void answer(decision)}
          >
            {label}
          </Button>
        ))}
      </div>
    </section>
  );
}
