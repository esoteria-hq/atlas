// A Finance card's body: a change in one of the rep's money apps (a memo on a card expense), with
// the app and account, the record as it stood when Atlas proposed it, the change and the money
// involved, and the app's warnings; once done, what the app says. It has no editor: the change is
// changed by asking Atlas again, and nothing changes in the app before its yes. A purchase card
// (finance.buy) shows what is bought, from whom, for how much and with which card (the Ramp Agent
// Card or a Link card), the other cards the rep could pay with, and where it stands; once paid,
// what the site said and its picture of the confirmation.
import type { FinanceChange, FinancePurchase } from "../../../contract/generated";
import { useCardPicture } from "./BrowserCard";
import { Lines, QUIET, Warnings } from "./card-parts";

/** R198: up to five line items are in sight; with more, four and "and N more". */
const MOST_ITEMS = 5;

/** `done`: the card went through, so the app's words are its outcome. Each thing said once (the
 * user, 2026-11-06): no line the heading already says (`heading`), nor an empty one, nor the money
 * a line or the heading names. */
export function FinanceShown({
  change,
  heading,
  done,
}: {
  change: FinanceChange;
  heading: string;
  done: boolean;
}) {
  const money = change.money?.display;
  const said = (value: string) => heading.includes(value);
  const total =
    money && !said(money) && !change.lines.some(({ value }) => value.includes(money)) ? money : "";
  return (
    <div className="flex flex-col gap-1">
      <Lines
        // Nothing folds: the engine's lines are the record as it stood and then the change,
        // unmarked, so any line may be what the yes writes (R38).
        lines={[
          ...change.lines
            .filter(({ value }) => value && value !== "None" && !said(value))
            .map(({ label, value }): [string, string] => [label, value]),
          ["Money", total],
        ]}
      />
      <Warnings warnings={change.warnings} />
      {done && change.outcome && <p className="mt-2">{change.outcome}</p>}
    </div>
  );
}

/** A purchase card: with Link the rep allows or denies it in Link, never here, and where it stands
 * follows Link; with the Ramp Agent Card it waits for its yes, Buy. Another card is chosen by
 * asking Atlas again. */
export function PurchaseShown({
  cardId,
  purchase,
  paid,
}: {
  cardId: string;
  purchase: FinancePurchase;
  paid: boolean;
}) {
  const picture = useCardPicture(cardId, paid);
  const several = purchase.lines.length > 1;
  const items = several ? purchase.lines : [];
  const shownItems = items.length > MOST_ITEMS ? items.slice(0, MOST_ITEMS - 1) : items;
  const more = items.length - shownItems.length;
  return (
    <div className="flex flex-col gap-1">
      {/* Its title says what and how much, as Grok Bot's "{purchase} · {amount}" (the user,
          2026-11-06): the body says only how it is paid. */}
      <Lines
        // The amount is in the title; how it pays and what it buys stay in sight (R198): every
        // line item up to five, else the first four and "and N more", the rest under Details.
        atFold={["Card", ...shownItems.map(({ label }) => label)]}
        lines={[
          ["Card", purchase.card],
          ...(several
            ? purchase.lines.map(({ label, value }): [string, string] => [label, value])
            : []),
        ]}
      />
      {more > 0 && <p className={QUIET}>and {more} more</p>}
      {purchase.pay_with.length > 1 && (
        <p className={QUIET}>
          Pay with {purchase.pay_with.join(" · ")}: ask Atlas to pay with another.
        </p>
      )}
      {purchase.test && <p className={QUIET}>Link test mode: nothing is charged.</p>}
      {/* A Ramp purchase waiting for Buy has no line: the key says it (V20). */}
      {purchase.status && (
        <p role="status" className={QUIET}>
          {purchase.status}
        </p>
      )}
      {paid && purchase.outcome && <p className="mt-2">{purchase.outcome}</p>}
      {paid && purchase.confirmation && (
        <details className="mt-1 text-meta">
          <summary className="cursor-pointer text-ink-3">The confirmation page</summary>
          <p className="mt-1 whitespace-pre-wrap">{purchase.confirmation}</p>
        </details>
      )}
      {picture && (
        <img
          alt="The confirmation page"
          className="mt-1 max-h-64 rounded-inset object-contain object-top shadow-[inset_0_0_0_1px_var(--color-hair)]"
          src={`data:image/jpeg;base64,${picture}`}
        />
      )}
    </div>
  );
}
