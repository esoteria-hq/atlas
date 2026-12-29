// Needs you's lifecycle tabs (All, Set aside, Done), safe batch send for everyday drafts, queue
// stepper, and inline Done today list.
import { useStore } from "@nanostores/react";
import { Tabs } from "../../components/page";
import { MOST_IN_A_PRESS } from "../../api/card-groups";
import { $openNeedKey, type Need, needCounts } from "../../api/needs";
import { useTodayActivity } from "../../api/today-activity";
import { Icon } from "../../components/icon";
import { UndoBar } from "../../components/say";
import { Button } from "../../components/ui/button";
import { clockOf } from "../../lib/time";
import { cn } from "../../lib/utils";
import { useApprovals } from "../../store/approvals";
import { nameOfAddress } from "../../../shared/address-name";
import type { CardPart } from "../../store/chat";
import { useNavigator } from "../../store/nav";
import { $heard, pressUndoMs } from "../../store/voice";
import { $groupPresses, hasOwnEdits, useGroupPress } from "../../store/group-press";
import { iconOf } from "../trail";

export type NeedsTab = "all" | "aside" | "done";

const SAFE_BATCH_KINDS = new Set(["email.send", "slack.send"]);

/** The first card group with two or more everyday drafts to send, and those drafts: one group, as
 * one press decides one (`approval.decide_all`). The open card has its own key, and drafts of other
 * work are other decisions (docs/adr/2026-11-09-one-card-for-many-approvals.md). */
function draftsToSend(
  items: readonly Need[],
  open: string | null,
  going: Readonly<Record<string, unknown>>,
): CardPart[] {
  for (const need of items) {
    if (need.key === open) continue;
    if (need.from !== "approval" || need.kind !== "yes" || need.heldBy || need.leaving) continue;
    const safe = (need.group ?? []).filter(
      (part) =>
        part.card.status === "pending" &&
        !part.deciding &&
        !going[part.card.id] &&
        SAFE_BATCH_KINDS.has(part.card.kind) &&
        !part.card.click_only &&
        !part.card.review_problem &&
        !part.card.paused_by_rule &&
        !hasOwnEdits(part.card),
    );
    if (safe.length > 1) return safe.slice(0, MOST_IN_A_PRESS);
  }
  return [];
}

/** Everyone a draft reaches: their address, and the name it goes by. */
function reaches({ card: { body } }: CardPart): [address: string, name: string][] {
  if (body.kind === "slack.send") {
    const place = body.slack.destination.label ?? "";
    return [[place, place.replace(/^DM with /, "")]];
  }
  if (body.kind !== "email.send") return [];
  const { to, cc, bcc } = body.email;
  return [...to, ...cc, ...bcc].map((written) => {
    const named = /^\s*"?([^"<]*?)"?\s*<([^>]+)>/.exec(written);
    const address = (named?.[2] ?? written).trim().toLowerCase();
    return [address, named?.[1] || nameOfAddress(address)];
  });
}

/** The key's words, which say who it reaches: "Send 3 drafts to Jordan, Kai and 2 more". Two people
 * of one name go by their addresses. */
function sendWords(drafts: readonly CardPart[]): string {
  const everyone = [...new Map(drafts.flatMap(reaches))].filter(([address]) => address);
  const names = everyone.map(([address, name]) =>
    everyone.some(([other, same]) => other !== address && same === name) ? address : name,
  );
  const shown = names.length > 3 ? names.slice(0, 2) : names;
  const list = names.length > shown.length ? [...shown, `${names.length - 2} more`] : shown;
  const who = list.length > 1 ? `${list.slice(0, -1).join(", ")} and ${list.at(-1)}` : list[0];
  return `Send ${drafts.length} drafts${who ? ` to ${who}` : ""}`;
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
      <span className="px-1.5 font-medium text-ink">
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
  const approvals = useApprovals();
  const presses = useStore($groupPresses);
  const open = useStore($openNeedKey);
  const drafts = draftsToSend(items, open, useStore($heard));
  // A press under way keeps the toolbar's place until it ends, whatever comes first meanwhile.
  const under = items.find(
    (need) =>
      need.key !== open &&
      need.from === "approval" &&
      presses[need.part.card.group ?? ""]?.decision === "approve",
  );
  const group =
    (under?.from === "approval" ? under.part.card.group : drafts[0]?.card.group) ?? null;
  const { press, going: pressing, held, undo } = useGroupPress(group);

  const counts = needCounts(items);
  const showTabs = setAsideCount > 0 || doneCount > 0 || tab !== "all";
  const showBatch = tab === "all" && drafts.length > 1;
  if (!showTabs && !showBatch && !held && !pressing) return null;

  const words = sendWords(drafts);
  const sendDrafts = () =>
    press({
      decision: "approve",
      cards: drafts.map((part) => part.card),
      label: words,
      waitMs: pressUndoMs(),
      onDecided: (cards) => approvals.apply(cards),
    });

  const tabs: readonly { key: NeedsTab; label: string; count: number; show: boolean }[] = [
    { key: "all", label: "All", count: counts.all, show: true },
    {
      key: "aside",
      label: "Set aside",
      count: setAsideCount,
      show: setAsideCount > 0 || tab === "aside",
    },
    { key: "done", label: "Done", count: doneCount, show: doneCount > 0 || tab === "done" },
  ];

  return (
    <div className="-mt-1 flex flex-col gap-2">
      <div
        className={cn(
          "flex flex-wrap items-center gap-2",
          showTabs ? "justify-between" : "justify-end",
        )}
      >
        {showTabs && (
          <Tabs
            tabs={tabs.filter((entry) => entry.show)}
            current={tab}
            onPick={onTab}
            label="Filter Needs you"
          />
        )}
        {(showBatch || pressing) && !held && (
          <Button size="sm" variant="quiet" disabled={pressing} onClick={sendDrafts}>
            {pressing ? "Sending…" : words}
          </Button>
        )}
      </div>
      {held && (
        <UndoBar
          said={null}
          doing={`Sending ${held.count}`}
          at={held.at}
          wait={held.waitMs}
          onUndo={undo}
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
                  {time && <span className="flex-none text-meta text-ink-3">{time}</span>}
                </div>
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
