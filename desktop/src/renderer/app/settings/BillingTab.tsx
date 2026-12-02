// Settings' Billing, as Claude's is: the Plan (PlanSection.tsx); for a Plan paid through Stripe,
// the card it's charged to, the year's invoices (each with View, Stripe's page for it) and Cancel
// plan, which Atlas asks about on its own screen and carries out itself
// (window.atlas.account.cancelPlan), as Keep my plan undoes it; a banner when a renewal's payment
// failed; and, under the Plan, the Atlas balance and its history (AtlasBalance.tsx). A Free plan has nothing at Stripe, so shows no
// rows. Update card opens Stripe's card box on this page where the website has one (CardSheet.tsx),
// else Stripe's card step (window.atlas.account.openBilling).
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import type { BillingCancelReason, BillingCard, BillingInvoice } from "../../../contract/generated";
import { dayOf, useBilling, usePlan } from "../../api/plan";
import { toast, toastWithUndo } from "../../components/toast";
import { Button } from "../../components/ui/button";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogTitle,
} from "../../components/ui/dialog";
import { AtlasBalanceSection } from "./AtlasBalance";
import { CardSheet } from "./CardSheet";
import { PlanSection } from "./PlanSection";
import { SettingsFrame } from "./SettingsPage";
import { CARD, Group, ROWS, Row } from "./settings-parts";

/** Card brands as Stripe names them, in the words on the card. */
const BRANDS: Readonly<Record<string, string>> = {
  amex: "American Express",
  diners: "Diners Club",
  discover: "Discover",
  jcb: "JCB",
  mastercard: "Mastercard",
  unionpay: "UnionPay",
  visa: "Visa",
};

/** Why a rep cancels, as Cancel your plan? offers it (each Stripe's own feedback word). */
const REASONS: readonly (readonly [BillingCancelReason, string])[] = [
  ["too_expensive", "Too expensive"],
  ["unused", "Not using it enough"],
  ["missing_features", "Missing something I need"],
  ["switched_service", "Switching to another tool"],
  ["other", "Other"],
];

export function BillingTab() {
  const plan = usePlan().data;
  const billing = useBilling().data;
  const queries = useQueryClient();
  const [asking, setAsking] = useState(false);
  const boxHere = !!billing?.card_box && !!window.atlas.account.cardBox;
  // The Mac app's Update card opens the website here with ?card=1: the box opens by itself.
  const [carding, setCarding] = useState<boolean | "asked">(() =>
    new URLSearchParams(location.search).get("card") === "1" ? "asked" : false,
  );
  const showCard = carding === true || (carding === "asked" && boxHere);
  useEffect(() => {
    if (showCard && location.search)
      history.replaceState(null, "", location.pathname + location.hash);
  }, [showCard]);

  const change = async (renews: boolean, reason: BillingCancelReason | null) => {
    const refused = renews
      ? await window.atlas.account.keepPlan()
      : await window.atlas.account.cancelPlan(reason);
    await queries.invalidateQueries({ queryKey: ["plan"] });
    if (refused) toast(refused);
    return !refused;
  };
  const keep = async () => {
    if ((await change(true, null)) && plan?.until)
      toast(`Your plan renews on ${dayOf(plan.until)}.`);
  };
  const cancel = async (reason: BillingCancelReason | null) => {
    setAsking(false);
    if (!(await change(false, reason))) return;
    toastWithUndo(
      plan?.until
        ? `Plan cancelled. Atlas stays on until ${dayOf(plan.until)}.`
        : "Plan cancelled.",
      { label: "Keep my plan", run: () => void change(true, null) },
    );
  };
  const updateCard = async () => {
    if (boxHere) return setCarding(true);
    const refused = await window.atlas.account.openBilling("card");
    if (refused) toast(refused);
  };
  const cardSaved = async () => {
    setCarding(false);
    await queries.invalidateQueries({ queryKey: ["billing"] });
    await queries.invalidateQueries({ queryKey: ["plan"] });
    toast("Card saved.");
  };

  return (
    <SettingsFrame tab="billing">
      {plan?.kind === "paid" && plan.payment_failed && (
        <div
          role="alert"
          className="flex flex-wrap items-center gap-3 rounded-paper-2 bg-save-soft px-4 py-3 text-meta text-save"
        >
          <span className="min-w-[200px] flex-1">
            Your last payment didn&apos;t go through. Atlas keeps working{" "}
            {plan.works_until ? `until ${dayOf(plan.works_until)}` : "for a few days"} while you
            update your card.
          </span>
          <Button size="sm" variant="primary" onClick={() => void updateCard()}>
            Update card
          </Button>
        </div>
      )}
      <PlanSection onKeep={() => void keep()} />
      <AtlasBalanceSection />
      {billing?.can_manage && (
        <StripeRows
          card={billing.card}
          invoices={billing.invoices}
          answered={billing.answered}
          canCancel={!!plan?.renews}
          until={plan?.until ?? null}
          onUpdateCard={() => void updateCard()}
          onCancel={() => setAsking(true)}
        />
      )}
      {showCard && (
        <CardSheet
          until={plan?.until ?? null}
          owed={!!plan?.payment_failed}
          onClose={() => setCarding(false)}
          onSaved={() => void cardSaved()}
        />
      )}
      {asking && (
        <CancelSure
          until={plan?.until ?? null}
          onKeep={() => setAsking(false)}
          onCancel={(reason) => void cancel(reason)}
        />
      )}
    </SettingsFrame>
  );
}

function StripeRows({
  card,
  invoices,
  answered,
  canCancel,
  until,
  onUpdateCard,
  onCancel,
}: {
  card: BillingCard | null;
  invoices: readonly BillingInvoice[];
  answered: boolean;
  canCancel: boolean;
  until: number | null;
  onUpdateCard: () => void;
  onCancel: () => void;
}) {
  return (
    <>
      {!answered && (
        <p className="m-0 text-faint text-ink-3">Stripe couldn&apos;t be reached just now.</p>
      )}
      <Group title="Payment method" anchor="payment-method">
        <ul className={ROWS}>
          <Row title={answered ? cardWords(card) : "Card"}>
            <Button size="sm" onClick={onUpdateCard}>
              Update card
            </Button>
          </Row>
        </ul>
      </Group>
      {answered && invoices.length > 0 && <Invoices invoices={invoices} />}
      {canCancel && (
        <Group title="Cancel" anchor="cancel-plan">
          <ul className={ROWS}>
            <Row
              title="Cancel plan"
              sub={
                until
                  ? `Atlas stays on until ${dayOf(until)}. Your data is kept 90 days after, in case you come back.`
                  : "Atlas stays on until the paid month ends."
              }
            >
              <Button size="sm" variant="quiet" onClick={onCancel}>
                Cancel plan
              </Button>
            </Row>
          </ul>
        </Group>
      )}
    </>
  );
}

function Invoices({ invoices }: { invoices: readonly BillingInvoice[] }) {
  return (
    <Group title="Invoices" anchor="invoices">
      <div className={`${CARD} overflow-x-auto`}>
        <table aria-label="Invoices" className="w-full border-collapse text-body tabular-nums">
          <thead>
            <tr className="text-left text-faint text-ink-3">
              <th className="px-5 py-2.5 font-medium">Date</th>
              <th className="px-5 py-2.5 font-medium">Amount</th>
              <th className="px-5 py-2.5 font-medium">Status</th>
              <th className="px-5 py-2.5 text-right font-medium">
                <span className="sr-only">Receipt</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {invoices.map((invoice) => (
              <tr key={invoice.id} className="border-t border-hair-2">
                <td className="px-5 py-2.5">{dayOf(invoice.at)}</td>
                <td className="px-5 py-2.5">{invoice.amount}</td>
                <td className={`px-5 py-2.5 ${invoice.paid ? "" : "text-save"}`}>
                  {invoice.paid ? "Paid" : "Due"}
                </td>
                <td className="px-5 py-2.5 text-right">
                  {invoice.url && (
                    <a
                      href={invoice.url}
                      className="text-meta text-ink-2 underline"
                      onClick={(event) => {
                        event.preventDefault();
                        if (invoice.url) window.atlas.links.open(invoice.url);
                      }}
                    >
                      {invoice.paid ? "View" : "Pay"}
                    </a>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Group>
  );
}

/** Cancel your plan?: until when Atlas stays on, and why, if the rep wants to say. */
function CancelSure({
  until,
  onKeep,
  onCancel,
}: {
  until: number | null;
  onKeep: () => void;
  onCancel: (reason: BillingCancelReason | null) => void;
}) {
  const [reason, setReason] = useState<BillingCancelReason | null>(null);
  return (
    <AlertDialog open onOpenChange={(open) => !open && onKeep()}>
      <AlertDialogContent className="w-[min(440px,calc(100vw-32px))] gap-3.5">
        <AlertDialogTitle className="m-0 text-title">Cancel your plan?</AlertDialogTitle>
        <AlertDialogDescription className="m-0 text-body text-ink-2">
          Atlas keeps working until {until ? dayOf(until) : "the paid month ends"}, and you
          won&apos;t be charged again. After that it stops, and your data is kept for 90 days in
          case you come back.
        </AlertDialogDescription>
        <div className="flex flex-col gap-2">
          <span className="text-faint text-ink-3">What&apos;s the main reason? (optional)</span>
          <div className="flex flex-wrap gap-1.5">
            {REASONS.map(([word, words]) => (
              <Button
                key={word}
                size="sm"
                variant={reason === word ? "primary" : "ghost"}
                aria-pressed={reason === word}
                onClick={() => setReason(reason === word ? null : word)}
              >
                {words}
              </Button>
            ))}
          </div>
        </div>
        <div className="mt-1.5 flex flex-wrap justify-end gap-2">
          <AlertDialogCancel asChild>
            <Button variant="quiet">Keep my plan</Button>
          </AlertDialogCancel>
          <Button variant="deny" onClick={() => onCancel(reason)}>
            Cancel plan
          </Button>
        </div>
      </AlertDialogContent>
    </AlertDialog>
  );
}

function cardWords(card: BillingCard | null): string {
  if (!card) return "No card on file.";
  return `${BRANDS[card.brand] ?? "Card"} ending ${card.last4}`;
}
