// The list view (FIX-SPEC-AREAS 6, A-R13, A-R14): Atlas's own list, opened in the page's place the
// way Make opens a piece. The head: the list's name at the page title's size, `N rows`, and, while
// a card of its waits, the pause mark and `Waiting on your yes`, whose words open that card on
// Needs you. The grid is the sheet grid's own look with a head cell per column: its name, and for a
// column Atlas fills, `F of T filled` and, raised, `Tried <a>, then <b>` with each source's mark. A
// column Atlas is filling says `Filling in` in plum over a thin plum line, never a light. A row's
// signal sits in the `Signal` column: the engine's sentence and its age. Nothing here buys, sends
// or writes to a CRM: each of those is a card. Built from a typed fixture; reached by no door until
// areas ask 4 (V66).
import { useState } from "react";
import { Icon } from "../../../components/icon";
import { agoOf } from "../../../lib/time";
import { cn } from "../../../lib/utils";
import { AppMark } from "./AppMark";
import { LIST_VIEW, rowsWords, triedWords } from "./board-words";
import type { AtlasList, ListColumn, ListSource } from "./list-fixture";

export function ListView({
  list,
  sources,
  now,
  onWaiting,
}: {
  list: AtlasList;
  /** The connectors a column may name as tried. */
  sources: readonly ListSource[];
  now: number;
  /** Opens the list's waiting card on Needs you. */
  onWaiting: (cardId: string) => void;
}) {
  const waiting = list.waiting_card_ids[0];
  return (
    <section aria-label={list.name} data-list-view={list.id} className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h2 className="m-0 text-page font-medium text-ink">{list.name}</h2>
        <p className="m-0 flex items-center gap-3 text-meta text-ink-3">
          <span className="tabular-nums">{rowsWords(list.row_count)}</span>
          {waiting && (
            <button
              type="button"
              data-list-waiting=""
              onClick={() => onWaiting(waiting)}
              className="inline-flex items-center gap-1 font-medium text-ink"
            >
              <Icon name="pause" size="xs" className="size-2.5" />
              {LIST_VIEW.waiting}
            </button>
          )}
        </p>
      </div>
      <div className="max-h-[75vh] overflow-auto rounded-paper bg-paper-2 shadow-lift">
        <table
          aria-label={list.name}
          className="w-max min-w-full border-separate border-spacing-0 text-meta tabular-nums"
        >
          <thead>
            <tr>
              <td className="sticky top-0 left-0 z-20 border-r border-b border-hair bg-paper-3" />
              {list.columns.map((column) => (
                <HeadCell key={column.id} column={column} sources={sources} />
              ))}
            </tr>
          </thead>
          <tbody>
            {list.rows.map((row, r) => (
              <tr key={r}>
                <th
                  scope="row"
                  className="sticky left-0 z-10 border-r border-b border-hair bg-paper-3 px-2 py-1 text-right font-normal text-ink-3"
                >
                  {r + 1}
                </th>
                {list.columns.map((column, c) => {
                  const signal = column.kind === "signal" ? list.signals[r] : undefined;
                  return (
                    <td key={column.id} className="border-r border-b border-hair-2 px-3 py-1">
                      <div className="max-w-[24rem] truncate whitespace-nowrap">
                        {signal ? (
                          <span data-signal="">
                            {signal.text}{" "}
                            <span className="text-ink-3">
                              {agoOf(signal.at * 1000, new Date(now))}
                            </span>
                          </span>
                        ) : (
                          (row[c] ?? "")
                        )}
                      </div>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function HeadCell({ column, sources }: { column: ListColumn; sources: readonly ListSource[] }) {
  const [raised, setRaised] = useState(false);
  const tried = column.sources_tried.flatMap((id) => sources.find((s) => s.id === id) ?? []);
  const triedSaid = triedWords(tried.map((s) => s.name));
  const fills = column.kind === "filled";
  return (
    <th
      scope="col"
      data-column={column.id}
      tabIndex={fills ? 0 : undefined}
      onPointerEnter={() => setRaised(true)}
      onPointerLeave={() => setRaised(false)}
      onFocus={() => setRaised(true)}
      onBlur={() => setRaised(false)}
      aria-description={triedSaid ?? undefined}
      className={cn(
        "sticky top-0 z-10 min-w-36 border-r border-b border-hair bg-paper-3 px-3 py-1.5 text-left align-top font-normal",
        column.working && "shadow-[inset_0_-2px_0_var(--color-work)]",
      )}
      data-working={column.working || undefined}
    >
      <span className="relative block">
        <span className="block font-medium text-ink">{column.name}</span>
        {fills && (
          <span className={cn("block text-faint", column.working ? "text-work" : "text-ink-3")}>
            {column.working ? LIST_VIEW.filling : LIST_VIEW.filled(column.filled, column.total)}
          </span>
        )}
        {fills && raised && triedSaid && (
          <span data-tried="" className="mt-1 flex items-center gap-1.5 text-faint text-ink-3">
            <span className="flex gap-1">
              {tried.map((s) => (
                <AppMark key={s.id} c={s} />
              ))}
            </span>
            {triedSaid}
          </span>
        )}
      </span>
    </th>
  );
}
