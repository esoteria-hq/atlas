// Needs you's minimal filter bar, safe batch send for everyday drafts, queue stepper, and
// inline Done today list.
import { useState } from "react";
import { MOST_IN_A_PRESS } from "../../api/card-groups";
import { useEngine } from "../../api/engine-context";
import { type Need, needCounts } from "../../api/needs";
import { useTodayActivity } from "../../api/today-activity";
import { Icon } from "../../components/icon";
import { UndoBar } from "../../components/say";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { clockOf } from "../../lib/time";
import { useUndoWait } from "../../store/use-undo-wait";
import { cn } from "../../lib/utils";
import { useApprovals } from "../../store/approvals";
import { draftSubmission } from "../../store/card-drafts";
import type { CardPart } from "../../store/chat";
import { useNavigator } from "../../store/nav";
import { pressUndoMs } from "../../store/voice";
import { iconOf } from "../trail";

export type NeedsTab = "all" | "stopping" | "questions" | "approvals" | "aside" | "done";

const SAFE_BATCH_KINDS = new Set(["email.send", "slack.send"]);

/** Filter the Needs you queue by the chosen tab. */
export function filterNeeds(items: readonly Need[], tab: NeedsTab): Need[] {
  if (tab === "all") return [...items];
  if (tab === "stopping") return items.filter((need) => need.when === "now");
  if (tab === "questions") return items.filter((need) => need.kind === "answer");
  if (tab === "approvals")
    return items.filter((need) => need.from === "approval" && need.kind === "yes");
  return [];
}

/** Everyday non-click-only pending drafts safe to send together through `approval.decide_all`. */
function safeDraftParts(items: readonly Need[]): CardPart[] {
  return items.flatMap((need) => {
    if (need.from !== "approval" || need.kind !== "yes" || need.heldBy || need.leaving) return [];
    const parts = need.group ?? [need.part];
    return parts.filter((part) => {
      const card = part.card;
      return (
        card.status === "pending" &&
        !part.deciding &&
        SAFE_BATCH_KINDS.has(card.kind) &&
        !card.click_only &&
        !card.review_problem &&
        !card.paused_by_rule &&
        !draftSubmission({ id: card.id, revision: card.content_revision ?? 1 }).snapshot
      );
    });
  });
}

export function QueueStepper({
  index,
  total,
  onStep,
}: {
  index: number;
  total: number;
  onStep: (delta: -1 | 1) => void;
}) {
  if (total < 2) return null;
  const shown = index >= 0 ? index + 1 : 1;
  return (
    <div
      role="group"
      aria-label="Queue navigation"
      className="inline-flex h-7 items-center overflow-hidden rounded-full border border-hair bg-paper-2 text-faint text-ink-2"
    >
      <button
        type="button"
        data-raw="chip"
        aria-label="Previous item"
        onClick={() => onStep(-1)}
        className="inline-flex h-full w-7 items-center justify-center text-ink-3 transition-colors hover:bg-paper hover:text-ink"
      >
        <Icon name="chevl" size="xs" />
      </button>
      <span className="px-1.5 font-medium text-ink tabular-nums">
        {shown} / {total}
      </span>
      <button
        type="button"
        data-raw="chip"
        aria-label="Next item"
        onClick={() => onStep(1)}
        className="inline-flex h-full w-7 items-center justify-center text-ink-3 transition-colors hover:bg-paper hover:text-ink"
      >
        <Icon name="chev" size="xs" />
      </button>
    </div>
  );
}

export function NeedsToolbar({
  items,
  tab,
  setAsideCount,
  doneCount,
  onTab,
}: {
  items: readonly Need[];
  tab: NeedsTab;
  setAsideCount: number;
  doneCount: number;
  onTab: (next: NeedsTab) => void;
}) {
  const engine = useEngine();
  const approvals = useApprovals();
  const [sending, setSending] = useState(false);
  const batchUndo = useUndoWait();

  const counts = needCounts(items);
  const questionCount = items.filter(
    (need) => !need.heldBy && !need.leaving && need.kind === "answer",
  ).length;
  const approvalCount = items.filter(
    (need) => !need.heldBy && !need.leaving && need.from === "approval" && need.kind === "yes",
  ).length;

  const hasAny = counts.all > 0 || setAsideCount > 0 || doneCount > 0;
  if (!hasAny) return null;

  const drafts = safeDraftParts(items).slice(0, MOST_IN_A_PRESS);
  const showBatch = (tab === "all" || tab === "approvals") && drafts.length > 1;

  const commitDrafts = (target: readonly CardPart[]) => {
    setSending(true);
    engine
      .request("approval.decide_all", {
        cards: target.map((part) => ({
          approval_id: part.card.id,
          ...(part.card.content_revision !== undefined
            ? { expected_revision: part.card.content_revision }
            : {}),
        })),
        decision: "approve",
        decision_id: crypto.randomUUID(),
      })
      .then(
        ({ cards, left }) => {
          approvals.apply(cards);
          if (left.length) {
            toast(
              `${left.length} ${left.length === 1 ? "draft" : "drafts"} still waiting: ${left[0]?.problem ?? ""}`,
            );
          }
        },
        (error: unknown) =>
          toast(error instanceof Error ? error.message : "Atlas couldn't send those drafts."),
      )
      .finally(() => setSending(false));
  };

  const sendDrafts = () => {
    if (sending || batchUndo.pending || drafts.length < 2) return;
    const snapshot = [...drafts];
    batchUndo.start({
      count: snapshot.length,
      label: `Send ${snapshot.length} drafts`,
      waitMs: pressUndoMs(),
      commit: () => commitDrafts(snapshot),
    });
  };

  const tabs: readonly { id: NeedsTab; label: string; count: number; show: boolean }[] = [
    { id: "all", label: "All", count: counts.all, show: true },
    { id: "stopping", label: "Stopping", count: counts.stops, show: counts.stops > 0 },
    { id: "questions", label: "Questions", count: questionCount, show: questionCount > 0 },
    { id: "approvals", label: "Approvals", count: approvalCount, show: approvalCount > 0 },
    {
      id: "aside",
      label: "Set aside",
      count: setAsideCount,
      show: setAsideCount > 0 || tab === "aside",
    },
    { id: "done", label: "Done", count: doneCount, show: doneCount > 0 || tab === "done" },
  ];

  return (
    <div className="-mt-3 flex flex-col gap-2 border-b border-hair-2 pb-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div
          role="tablist"
          aria-label="Filter Needs you"
          className="flex flex-wrap items-center gap-1"
        >
          {tabs
            .filter((entry) => entry.show)
            .map((entry) => {
              const active = tab === entry.id;
              return (
                <button
                  key={entry.id}
                  type="button"
                  role="tab"
                  data-raw="chip"
                  aria-selected={active}
                  onClick={() => onTab(entry.id)}
                  className={cn(
                    "inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-meta font-medium transition-colors",
                    active ? "bg-ink text-paper-2" : "text-ink-3 hover:bg-paper hover:text-ink",
                  )}
                >
                  <span>{entry.label}</span>
                  <span
                    className={cn("text-faint tabular-nums", active ? "opacity-75" : "text-ink-3")}
                  >
                    {entry.count}
                  </span>
                </button>
              );
            })}
        </div>
        {showBatch && !batchUndo.pending && (
          <Button size="sm" variant="quiet" disabled={sending} onClick={sendDrafts}>
            {sending ? "Sending…" : `Send ${drafts.length} drafts`}
          </Button>
        )}
      </div>
      {batchUndo.pending && (
        <UndoBar
          said={null}
          doing={`Sending ${batchUndo.pending.count}`}
          at={batchUndo.pending.at}
          wait={batchUndo.pending.waitMs}
          onUndo={batchUndo.cancel}
        />
      )}
    </div>
  );
}

export function DoneTodayList() {
  const navigator = useNavigator();
  const acted = useTodayActivity().acted;
  if (!acted.length) {
    return (
      <section
        aria-label="Done today"
        className="flex flex-col items-center gap-1.5 py-10 text-center"
      >
        <p className="m-0 text-body font-medium text-ink">Nothing finished yet today.</p>
        <p className="m-0 text-meta text-ink-3">
          Sent drafts, answered questions, and resolved blockers appear here.
        </p>
      </section>
    );
  }
  return (
    <section aria-label="Done today" className="flex flex-col gap-2">
      <ul className="m-0 flex list-none flex-col p-0 [&>li+li>button>div]:border-t [&>li+li>button>div]:border-hair-2">
        {acted.map((record) => {
          const time = record.at ? clockOf(Date.parse(record.at)) : "";
          return (
            <li key={record.id}>
              <button
                type="button"
                data-raw="row"
                onClick={() => navigator.go("trail", { id: record.id })}
                className="flex w-full items-center gap-3 rounded-[10px] px-3 text-left transition-colors hover:bg-paper/70"
              >
                <span className="grid size-6 flex-none place-items-center text-ink-3">
                  <Icon name={iconOf(record)} size="s" />
                </span>
                <div className="flex min-h-11 min-w-0 flex-1 items-center gap-3 py-2">
                  <span className="min-w-0 flex-1 truncate text-row font-medium text-ink">
                    {record.text}
                  </span>
                  <span className="inline-flex flex-none items-center gap-1 rounded-full bg-done-soft px-2 py-0.5 text-faint font-medium text-done">
                    <Icon name="check" size="xs" />
                    {record.flags?.out && !record.flags?.wentWithoutCard
                      ? "Sent on your yes"
                      : "Done"}
                  </span>
                  {time && (
                    <span className="flex-none text-meta text-ink-3 tabular-nums">{time}</span>
                  )}
                </div>
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
