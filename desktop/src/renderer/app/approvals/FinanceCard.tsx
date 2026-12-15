// A Finance card's body: a change in one of the user's money apps, or a purchase (`finance.buy`).
import { use, useState } from "react";
import type {
  FinanceChange,
  FinancePurchase,
  PurchaseWalletOption,
} from "../../../contract/generated";
import { reason } from "../../../shared/engine-client";
import { useOptionalCommerceApi } from "../../api/engine-commerce";
import { CardDetails } from "../../components/card-frame";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { cn } from "../../lib/utils";
import { CardDraftContext } from "../../store/card-drafts";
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
  revision,
  onReprice,
}: {
  cardId: string;
  purchase: FinancePurchase;
  paid: boolean;
  revision?: number | undefined;
  onReprice?: ((merchant: string, item: string) => void) | undefined;
}) {
  const picture = useCardPicture(cardId, paid);
  const commerce = useOptionalCommerceApi();
  const draft = use(CardDraftContext);
  const [prevPurchase, setPrevPurchase] = useState(purchase);
  const [selectedOverride, setSelectedOverride] = useState<FinancePurchase | null>(null);
  const [latestRevision, setLatestRevision] = useState<number | null>(null);
  const [switchingId, setSwitchingId] = useState<string | null>(null);
  const [walletProblem, setWalletProblem] = useState<string | null>(null);

  if (prevPurchase !== purchase) {
    setPrevPurchase(purchase);
    setSelectedOverride(null);
    setLatestRevision(null);
    setWalletProblem(null);
  }

  const shown = selectedOverride ?? purchase;
  const walletOptions = shown.wallet_options ?? [];
  const hasWalletSwitcher = walletOptions.length > 0;
  const expectedRevision = latestRevision ?? revision ?? draft?.revision ?? 1;

  const handleSelectWallet = async (option: PurchaseWalletOption) => {
    if (option.selected || paid || shown.expired || switchingId !== null) return;
    if (!commerce) {
      setWalletProblem("Engine connection is not ready.");
      return;
    }
    setSwitchingId(option.id);
    setWalletProblem(null);
    const res = await attempt(
      commerce.selectWallet({
        approval_id: cardId,
        wallet_id: option.id,
        expected_revision: expectedRevision,
      }),
    );
    setSwitchingId(null);
    if (!res.ok) {
      setWalletProblem(reason(res.error));
      return;
    }
    if (res.value.card.body.kind === "finance.buy") {
      setSelectedOverride(res.value.card.body.purchase);
      setLatestRevision(res.value.card.content_revision ?? expectedRevision + 1);
    }
  };

  const several = shown.lines.length > 1;
  const items = several ? shown.lines : [];
  const shownItems = items.length > MOST_ITEMS ? items.slice(0, MOST_ITEMS - 1) : items;
  const more = items.length - shownItems.length;
  const extraLines: [string, string][] = [
    ["Ship to", shown.ship_to ?? ""],
    ["Return policy", shown.return_policy ?? ""],
    ["Promo", shown.promo_note ?? ""],
    ["Gift", shown.gift_note ?? ""],
    ["Buy then limit", shown.buy_then_ceiling ?? ""],
  ];
  const visibleExtraLabels = extraLines.filter(([, value]) => value).map(([label]) => label);

  return (
    <div className="flex flex-col gap-1.5">
      <Lines
        atFold={["Card", ...shownItems.map(({ label }) => label), ...visibleExtraLabels]}
        lines={[
          ["Card", shown.card],
          ...(several
            ? shown.lines.map(({ label, value }): [string, string] => [label, value])
            : []),
          ...extraLines,
        ]}
      />
      {more > 0 && <p className={QUIET}>and {more} more</p>}
      {shown.savings_display && (
        <span className="inline-flex w-fit items-center gap-1.5 rounded-full bg-save-soft px-2 py-0.5 text-faint font-medium text-ink shadow-[inset_0_0_0_1px_var(--color-save-line)] tabular-nums">
          <span
            aria-hidden="true"
            className="inline-block size-[7px] flex-none rounded-full bg-save"
          />
          <span>
            {/^save\b/i.test(shown.savings_display)
              ? shown.savings_display
              : `Save ${shown.savings_display}`}
          </span>
        </span>
      )}
      {hasWalletSwitcher ? (
        <div className="flex flex-col gap-1 pt-0.5">
          <div role="group" aria-label="Pay with" className="flex flex-wrap items-center gap-1.5">
            <span className="text-faint text-ink-3">Pay with</span>
            {walletOptions.map((option) => (
              <button
                key={option.id}
                type="button"
                data-raw="chip"
                aria-pressed={Boolean(option.selected)}
                disabled={paid || Boolean(shown.expired) || switchingId !== null}
                onClick={() => void handleSelectWallet(option)}
                className={cn(
                  "inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-faint font-medium transition-colors disabled:opacity-50",
                  option.selected
                    ? "bg-ink text-paper-2 shadow-(--shadow-sheet)"
                    : "bg-paper text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair)] hover:bg-paper-3 hover:text-ink",
                )}
              >
                <span>{option.label}</span>
                {option.hint && (
                  <span className={option.selected ? "opacity-80" : "text-ink-3"}>
                    · {option.hint}
                  </span>
                )}
              </button>
            ))}
          </div>
          {walletProblem && (
            <p role="alert" className="m-0 text-meta font-medium text-ink">
              {walletProblem}
            </p>
          )}
        </div>
      ) : (
        shown.pay_with.length > 1 && (
          <p className={QUIET}>
            Pay with {shown.pay_with.join(" · ")}: ask Atlas to pay with another.
          </p>
        )
      )}
      {shown.expired && (
        <div className="flex flex-wrap items-center gap-2 pt-0.5">
          <span
            role="status"
            className="inline-flex items-center gap-1.5 rounded-full bg-paper-3 px-2.5 py-1 text-faint font-medium text-ink"
          >
            <Icon name="clock" size="xs" />
            Expired after 24 hours
          </span>
          <Button
            type="button"
            size="sm"
            variant="quiet"
            onClick={() => onReprice?.(shown.merchant, shown.item)}
          >
            Check price again
          </Button>
        </div>
      )}
      {shown.test && <p className={QUIET}>Link test mode: nothing is charged.</p>}
      {shown.status && (
        <p role="status" className={QUIET}>
          {shown.status}
        </p>
      )}
      {paid && shown.outcome && <p className="m-0 mt-1">{shown.outcome}</p>}
      {paid && shown.confirmation && (
        <CardDetails label="The confirmation page">
          <p className="m-0 mt-1 rounded-inset bg-paper p-2.5 text-meta whitespace-pre-wrap text-ink-2">
            {shown.confirmation}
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
