// A Finance card's body: a change in one of the user's money apps, or a purchase (`finance.buy`).
import type { FinanceChange, FinancePurchase } from "../../../contract/generated";
import { CardDetails } from "../../components/card-frame";
import { useCardPicture } from "./BrowserCard";
import { Lines, QUIET, Warnings } from "./card-parts";

const MOST_ITEMS = 5;

/** `done`: the card went through, so the app's words are its outcome. */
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
    <div className="flex flex-col gap-1.5">
      <Lines
        lines={[
          ...change.lines
            .filter(({ value }) => value && value !== "None" && !said(value))
            .map(({ label, value }): [string, string] => [label, value]),
          ["Money", total],
        ]}
      />
      <Warnings warnings={change.warnings} />
      {done && change.outcome && <p className="m-0 mt-1">{change.outcome}</p>}
    </div>
  );
}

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
    <div className="flex flex-col gap-1.5">
      <Lines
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
      {purchase.status && (
        <p role="status" className={QUIET}>
          {purchase.status}
        </p>
      )}
      {paid && purchase.outcome && <p className="m-0 mt-1">{purchase.outcome}</p>}
      {paid && purchase.confirmation && (
        <CardDetails label="The confirmation page">
          <p className="m-0 mt-1 rounded-inset bg-paper p-2.5 text-meta whitespace-pre-wrap text-ink-2">
            {purchase.confirmation}
          </p>
        </CardDetails>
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
