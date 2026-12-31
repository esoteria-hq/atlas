// Sales' open deals as the pipeline they are: a column a stage, each deal a card with who it is
// with, what it is worth and when it closes or that it has gone quiet. A press opens its person.
// Taken by the hand it goes to another stage, with an Undo, and then Atlas is asked to move it
// there: in the CRM that may wait on the user's yes, so the card says it is moving until the deal
// has. The keyboard and a menu on the card do the same (`M`).
import { type PointerEvent as ReactPointerEvent, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Face } from "../../../components/face";
import { Icon } from "../../../components/icon";
import { Button } from "../../../components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "../../../components/ui/dropdown-menu";
import { ROVING_ROW } from "../../../components/use-roving-list";
import { dayKeyIn, inSentence } from "../../../lib/time";
import { nextFrame } from "../../../lib/timers";
import { useCardHand } from "../../../lib/use-card-hand";
import { cn } from "../../../lib/utils";
import { dayOf, fmtAmount, initials, stageWord } from "../../rolodex";
import { askInBackground, useBackground } from "../../session";
import type { DealRow } from "./board-data";
import { toastWithUndo, UNDO_TOAST_MS } from "../../../components/toast";
import { DEALS } from "./board-words";

/** How far along a deal is, in the order a deal goes. */
const LADDER = ["contacted", "replied", "meeting", "negotiating"] as const;
const stepOf = (stage: string) => LADDER.findIndex((one) => one === stage) + 1;

/** The board's columns: the ladder when any deal is on it, then the CRM's own other stages. */
export function stagesOf(rows: readonly DealRow[]): string[] {
  const held = [...new Set(rows.map((row) => row.deal.stage.toLowerCase()))];
  const known: readonly string[] = LADDER;
  const own = held.filter((stage) => !known.includes(stage));
  return held.length > own.length ? [...LADDER, ...own] : own;
}

/** A stage's deals added up, a figure a currency, never across them. */
export function worthOf(rows: readonly DealRow[]): string {
  const sums = new Map<string, number>();
  for (const { deal } of rows)
    sums.set(deal.currency, (sums.get(deal.currency) ?? 0) + deal.amount);
  return [...sums]
    .sort(([, a], [, b]) => b - a)
    .map(([currency, amount]) => fmtAmount(amount, currency))
    .join(" + ");
}

/** A stage as a rung each, those it has reached in ink. */
function Rungs({ stage }: { stage: string }) {
  const step = stepOf(stage);
  if (step === 0) return null;
  return (
    <span aria-hidden="true" data-deal-rungs={step} className="flex flex-none items-end gap-[3px]">
      {LADDER.map((one, i) => (
        <span
          key={one}
          style={{ height: `${5 + i * 2}px` }}
          className={cn("w-[3px] rounded-full", i < step ? "bg-ink" : "bg-hair")}
        />
      ))}
    </span>
  );
}

/** When it is due to close, on the user's calendar, in words ("Closes Dec 20", "Closes today");
 * null for no close date. */
function closeWords(close: string | null, now: number, zone: string | undefined): string | null {
  if (!close) return null;
  const day = inSentence(dayOf(close, now, zone));
  return close < dayKeyIn(now, zone) ? DEALS.closed(day) : DEALS.closes(day);
}

const companyOf = ({ entry }: DealRow) => entry.company_name ?? entry.name;

export function DealsBoard({
  rows,
  now,
  zone,
  offline,
  onOpen,
}: {
  rows: readonly DealRow[];
  now: number;
  zone: string | undefined;
  offline: boolean;
  onOpen: (row: DealRow) => void;
}) {
  const background = useBackground();
  /** Where the user put each deal, until the deal itself is there. */
  const [asked, setAsked] = useState<Readonly<Record<string, string>>>({});
  const board = useRef<HTMLDivElement>(null);
  const stageNow = (row: DealRow) => asked[row.key] ?? row.deal.stage.toLowerCase();
  const stages = stagesOf(rows);
  const settle = (key: string) =>
    setAsked((was) => Object.fromEntries(Object.entries(was).filter(([one]) => one !== key)));
  /** The card goes there at once; Atlas is asked once its Undo has run out. */
  const move = (row: DealRow, stage: string) => {
    if (stage === stageNow(row) || offline) return;
    const company = companyOf(row);
    setAsked((was) => ({ ...was, [row.key]: stage }));
    toastWithUndo(
      DEALS.moved(company, stageWord(stage)),
      { label: DEALS.undo(company), run: () => settle(row.key) },
      {
        slot: `deal:${row.key}`,
        undoMs: UNDO_TOAST_MS,
        onExpire: () => {
          const went =
            stage === row.deal.stage.toLowerCase() ||
            askInBackground(
              background,
              DEALS.ask(row.deal.name, company, stageWord(stage)),
              DEALS.asked(company, stageWord(stage)),
            );
          if (!went) settle(row.key);
        },
      },
    );
    // The card stands in another column now, and the keyboard goes with it.
    nextFrame(() =>
      board.current
        ?.querySelector<HTMLElement>(`[data-deal="${CSS.escape(row.key)}"]`)
        ?.focus({ preventScroll: true }),
    );
  };
  const {
    held: heldKey,
    over: overStage,
    ghost,
    take,
    dragged,
  } = useCardHand({
    board,
    drop: (key, stage) => {
      const row = rows.find((one) => one.key === key);
      if (row) move(row, stage);
    },
  });
  const held = rows.find((row) => row.key === heldKey);
  return (
    <div ref={board} data-deals="" className="flex min-h-0 gap-2">
      {stages.map((stage) => {
        // One just put here stands last, where it was let go.
        const here = rows
          .filter((row) => stageNow(row) === stage)
          .sort((a, b) => Number(a.key in asked) - Number(b.key in asked));
        const over = overStage === stage && held !== undefined && stageNow(held) !== stage;
        return (
          <section
            key={stage}
            aria-label={`${stageWord(stage)}, ${here.length}`}
            data-stage={stage}
            data-walk-item="pine"
            data-walk-name={stageWord(stage)}
            className={cn(
              "flex w-[216px] flex-none flex-col rounded-paper-2 bg-paper p-1.5 transition-[background-color,box-shadow] duration-150",
              over && "bg-paper-3 shadow-(--shadow-edge)",
            )}
          >
            <header className="flex h-9 flex-none items-center gap-2 px-2 text-meta">
              <Rungs stage={stage} />
              <span className="font-medium text-ink">{stageWord(stage)}</span>
              <span className="ml-auto truncate text-faint text-ink-3">{worthOf(here)}</span>
            </header>
            <ul className="-m-1.5 flex min-h-0 list-none flex-col gap-1.5 overflow-y-auto p-1.5">
              {here.map((row) => (
                <DealCard
                  key={row.key}
                  row={row}
                  now={now}
                  zone={zone}
                  stages={stages}
                  stage={stage}
                  asked={row.key in asked && asked[row.key] !== row.deal.stage.toLowerCase()}
                  lifted={row.key === heldKey}
                  still={offline}
                  onTake={(event) => take(event, row.key)}
                  onMove={(to) => move(row, to)}
                  onOpen={() => {
                    if (!dragged()) onOpen(row);
                  }}
                />
              ))}
              {over && (
                <li
                  aria-hidden="true"
                  className="h-[88px] flex-none rounded-[10px] border border-dashed border-hair"
                />
              )}
            </ul>
          </section>
        );
      })}
      {held &&
        createPortal(
          <div
            ref={ghost}
            aria-hidden="true"
            className="pointer-events-none fixed top-0 left-0 z-50 w-[204px] rounded-[10px] bg-paper-2 shadow-(--shadow-pop)"
          >
            <DealFace row={held} now={now} zone={zone} asked={false} />
          </div>,
          document.body,
        )}
    </div>
  );
}

function DealCard({
  row,
  now,
  zone,
  stages,
  stage,
  asked,
  lifted,
  still,
  onTake,
  onMove,
  onOpen,
}: {
  row: DealRow;
  now: number;
  zone: string | undefined;
  stages: readonly string[];
  stage: string;
  asked: boolean;
  /** It is in the hand; its place waits here. */
  lifted: boolean;
  /** Out of reach: it opens, and doesn't move. */
  still: boolean;
  onTake: (event: ReactPointerEvent) => void;
  onMove: (stage: string) => void;
  onOpen: () => void;
}) {
  const [menu, setMenu] = useState(false);
  const { deal, entry, quiet } = row;
  const touch =
    quiet !== null
      ? DEALS.daysAgo(quiet)
      : deal.last_touch
        ? dayOf(deal.last_touch, now, zone)
        : DEALS.never;
  return (
    <li className={cn("group/deal relative flex-none", lifted && "opacity-30")}>
      <button
        type="button"
        data-raw="tile"
        {...ROVING_ROW}
        data-deal={row.key}
        aria-label={`${companyOf(row)}, ${entry.name}`}
        aria-description={[
          quiet !== null ? DEALS.quiet : null,
          stageWord(stage),
          asked ? DEALS.asking : null,
          closeWords(deal.close, now, zone),
          fmtAmount(deal.amount, deal.currency),
          `${DEALS.lastTouch} ${touch}`,
        ]
          .filter(Boolean)
          .join(", ")}
        aria-keyshortcuts={still ? undefined : "M"}
        onPointerDown={still ? undefined : onTake}
        onKeyDown={(event) => {
          if (still || event.key.toLowerCase() !== "m" || event.metaKey || event.ctrlKey) return;
          event.preventDefault();
          setMenu(true);
        }}
        onClick={onOpen}
        className="leaf block w-full rounded-[10px] text-left"
      >
        <DealFace row={row} now={now} zone={zone} asked={asked} />
      </button>
      {!still && (
        <span
          className={cn(
            "absolute top-2 right-2 flex rounded-[10px] bg-paper-2 opacity-0 shadow-(--shadow-line) transition-opacity group-hover/deal:opacity-100",
            menu && "opacity-100",
          )}
        >
          <DropdownMenu open={menu} onOpenChange={setMenu}>
            <DropdownMenuTrigger asChild>
              <Button
                type="button"
                variant="ghost"
                size="icon-xs"
                tabIndex={-1}
                aria-label={DEALS.move(companyOf(row))}
                title={DEALS.moveTo}
              >
                <Icon name="more" size="xs" />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" aria-label={DEALS.moveTo}>
              {stages
                .filter((one) => one !== stage)
                .map((one) => (
                  <DropdownMenuItem key={one} onSelect={() => onMove(one)}>
                    {stageWord(one)}
                  </DropdownMenuItem>
                ))}
            </DropdownMenuContent>
          </DropdownMenu>
        </span>
      )}
    </li>
  );
}

function DealFace({
  row,
  now,
  zone,
  asked,
}: {
  row: DealRow;
  now: number;
  zone: string | undefined;
  asked: boolean;
}) {
  const { deal, entry, quiet } = row;
  const close = closeWords(deal.close, now, zone);
  return (
    <span className="flex flex-col gap-2 p-3">
      <span className="flex min-w-0 items-center gap-2.5">
        <Face name={entry.name} initials={initials(entry.name)} />
        <span className="flex min-w-0 flex-col">
          <span className="truncate text-meta font-medium text-ink">{companyOf(row)}</span>
          <span className="truncate text-faint text-ink-3">{entry.name}</span>
        </span>
      </span>
      <span className="flex min-w-0 items-baseline justify-between gap-2 text-faint text-ink-3">
        <span className="flex-none text-meta font-bold text-ink">
          {fmtAmount(deal.amount, deal.currency)}
        </span>
        <span
          data-deal-quiet={quiet !== null || undefined}
          className="flex min-w-0 items-center gap-1 self-center"
        >
          {!asked && quiet !== null && <Icon name="moon" size="xs" className="flex-none" />}
          <span className="truncate">
            {asked ? DEALS.asking : quiet !== null ? DEALS.quietFor(quiet) : close}
          </span>
        </span>
      </span>
    </span>
  );
}
