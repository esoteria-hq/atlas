// Evidence-backed stages and adjustments, including unknown effective dates, inside How.
import type { FinancialRecognition } from "../../../contract/generated";
import { preciseMoney } from "../../../shared/money";

export function FinancialHistory({ entries }: { entries: readonly FinancialRecognition[] }) {
  if (!entries.length) return null;
  return (
    <details>
      <summary>Financial history</summary>
      {entries.map((entry) => (
        <div key={entry.event_id} className="border-t border-hair-2 py-1">
          <p>
            {entry.stage} · {entry.book} · {preciseMoney(entry.amount_cents, entry.currency)}
          </p>
          <p>
            {entry.effective_at === null
              ? "Effective date unknown"
              : `Effective ${new Date(entry.effective_at * 1000).toLocaleDateString("en-US")}`}
            ; observed {new Date(entry.observed_at * 1000).toLocaleDateString("en-US")}
          </p>
          {entry.evidence.map((source, index) => (
            <p key={index}>{source}</p>
          ))}
        </div>
      ))}
    </details>
  );
}
