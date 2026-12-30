// The month in Atlas's own count, in a few words; the whole sentence, whose say-so each went on
// included, is read out, and the filters under it hold those counts.
import type { MonthBy } from "../../api/trail";

export function MonthSaid({ month, said }: { month: readonly MonthBy[]; said: string }) {
  const total = month.reduce((sum, one) => sum + one.count, 0);
  if (total === 0) return <span className="block max-w-[55%]">{said}</span>;
  return (
    <>
      <span className="sr-only">{said}</span>
      <span aria-hidden="true">
        <b className="font-medium text-ink">{total}</b> done in your name this month
      </span>
    </>
  );
}
