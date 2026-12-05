// The list view (FIX-SPEC-AREAS 6, A-R13, A-R14): a list Atlas fills, opened from Sales' `Lists`
// in the page's place the way Make opens a piece. The head: the list's name at the page title's
// size, `N rows`, the × that closes it, and, while a card of its waits, the pause mark and
// `Waiting on your yes`, whose words open that card. The grid is the sheet grid's own look with a
// head cell per column: its name and, for a column Atlas fills, `F of T filled`. A column Atlas is
// filling says `Filling in` in plum over a thin plum line, never a light. A row's signal sits in
// the `Signal` column: what research answered and its age. Nothing here buys, sends or writes to
// a CRM: each of those is a card. The list and its rows are the engine's (`prospect_list.list`,
// `prospect_list.rows`), read again every few seconds while Atlas fills a column. It is the page's
// one open thing: Escape closes it, as the ×.
import type { ProspectListView, ProspectRowView } from "../../../../contract/generated";
import { isFilling, useProspectRows } from "../../../api/prospect-lists";
import { Icon } from "../../../components/icon";
import { OpenLayer } from "../../../components/open-layer";
import { ReadFailed, Skeleton } from "../../../components/page";
import { agoOf } from "../../../lib/time";
import { cn } from "../../../lib/utils";
import { CloseKey } from "../../make";
import { LIST_VIEW, rowsWords } from "./board-words";

type Column = ProspectListView["columns"][number];

/** The list opened: its head, then its rows as the engine reads them. */
export function ListOpened({
  list,
  now,
  onClose,
  onWaiting,
}: {
  list: ProspectListView;
  now: number;
  onClose: () => void;
  /** Opens the list's waiting card. */
  onWaiting: (cardId: string) => void;
}) {
  const read = useProspectRows(list.id, isFilling(list));
  return (
    <OpenLayer onClose={onClose}>
      <section aria-label={list.name} data-list-view={list.id} className="flex flex-col gap-4">
        <ListHead list={list} onClose={onClose} onWaiting={onWaiting} />
        {read.data ? (
          <ListSheet list={list} rows={read.data.rows} now={now} />
        ) : read.isError ? (
          <ReadFailed what={LIST_VIEW.what} onRetry={() => void read.refetch()} />
        ) : (
          <Skeleton rows={6} />
        )}
      </section>
    </OpenLayer>
  );
}

function ListHead({
  list,
  onClose,
  onWaiting,
}: {
  list: ProspectListView;
  onClose: () => void;
  onWaiting: (cardId: string) => void;
}) {
  const waiting = list.waiting_card_ids[0];
  return (
    <div className="flex items-start gap-3">
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <h2 className="m-0 text-page font-medium text-ink">{list.name}</h2>
        <p className="m-0 flex items-center gap-3 text-meta text-ink-3">
          <span className="tabular-nums">{rowsWords(list.rows)}</span>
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
      <CloseKey onClose={onClose} />
    </div>
  );
}

/** The sheet: a head cell per column, then a line per row, numbered 1 to N as shown: a row the
 * list dropped leaves no gap. */
export function ListSheet({
  list,
  rows,
  now,
}: {
  list: Pick<ProspectListView, "name" | "columns">;
  rows: readonly ProspectRowView[];
  now: number;
}) {
  return (
    <div className="max-h-[75vh] overflow-auto rounded-paper bg-paper-2 shadow-lift">
      <table
        aria-label={list.name}
        className="w-max min-w-full border-separate border-spacing-0 text-meta tabular-nums"
      >
        <thead>
          <tr>
            <td className="sticky top-0 left-0 z-20 border-r border-b border-hair bg-paper-3" />
            {list.columns.map((column) => (
              <HeadCell key={column.id} column={column} />
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, at) => (
            <tr key={row.row}>
              <th
                scope="row"
                className="sticky left-0 z-10 border-r border-b border-hair bg-paper-3 px-2 py-1 text-right font-normal text-ink-3"
              >
                {at + 1}
              </th>
              {list.columns.map((column) => (
                <td key={column.id} className="border-r border-b border-hair-2 px-3 py-1">
                  <div className="max-w-[24rem] truncate whitespace-nowrap">
                    <Cell row={row} column={column} now={now} />
                  </div>
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Cell({ row, column, now }: { row: ProspectRowView; column: Column; now: number }) {
  if (column.id !== "signal") return row[column.id];
  const signal = row.signal;
  if (!signal) return null;
  return (
    <span data-signal="" title={signal.question}>
      {signal.answer}
      {signal.at !== null && (
        <span className="text-ink-3"> {agoOf(signal.at * 1000, new Date(now))}</span>
      )}
    </span>
  );
}

function HeadCell({ column }: { column: Column }) {
  const fills = column.kind !== "given";
  return (
    <th
      scope="col"
      data-column={column.id}
      className={cn(
        "sticky top-0 z-10 min-w-36 border-r border-b border-hair bg-paper-3 px-3 py-1.5 text-left align-top font-normal",
        column.filling && "shadow-[inset_0_-2px_0_var(--color-work)]",
      )}
      data-working={column.filling || undefined}
    >
      <span className="block font-medium text-ink">{LIST_VIEW.columns[column.id]}</span>
      {fills && (
        <span className={cn("block text-faint", column.filling ? "text-work" : "text-ink-3")}>
          {column.filling ? LIST_VIEW.filling : LIST_VIEW.filled(column.filled, column.total)}
        </span>
      )}
    </th>
  );
}
