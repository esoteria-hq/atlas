// The receipt card under a chat's reply once a purchase (`finance.buy`, Ramp or Link) or a paid
// Sales quote settled `sent` (Grok Bot's settled order receipt): "Receipt" with the purchase card's
// worth tag and the time, a thumbnail (the confirmation page's picture when there is one), the
// item, "Paid {amount} · {card or method} · Order {ref}" from what the engine knows, and Open
// receipt to the order page when the engine has one. Nothing to approve. A purchase that failed or
// can't be confirmed has none: its settled line says what happened. Outside a chat the receipt is
// on What Atlas did (`trail/TrailReceipt.tsx`).
import type { ApprovalCard } from "../../../contract/generated";
import { worthOf } from "../../api/worth";
import { CardFoot, CardFrame, CardHead, CardHeading, CardSub } from "../../components/card-frame";
import { Icon } from "../../components/icon";
import { buttonVariants } from "../../components/ui/button";
import { dollars } from "../../lib/dollars";
import { useCardPicture } from "./BrowserCard";
import { settledOutcome } from "./CardActionState";
import { bookOf, CategoryTag } from "./CategoryTag";

/** What a receipt card says: the item, its sub's parts and where Open receipt goes. */
interface Receipt {
  item: string;
  said: string[];
  page: string | null;
}

export function ReceiptCard({ card }: { card: ApprovalCard }) {
  const receipt = receiptOf(card);
  const picture = usePicture(card, !!card.purchase?.receipt);
  if (!receipt) return null;
  // The purchase card's own tag, as its top line shows it in the chat.
  const money = { financial: card.financial, worth: worthOf(card), category: card.category };
  return (
    <CardFrame label="Receipt" book={bookOf(money)}>
      <CardHead
        icon={card.purchase ? "finance" : "card"}
        kind="Receipt"
        tag={<CategoryTag {...money} />}
      />
      <div className="flex min-w-0 items-center gap-3">
        {picture ? (
          <img
            alt=""
            className="size-16 flex-none rounded-inset object-cover object-top shadow-[inset_0_0_0_1px_var(--color-hair)]"
            src={`data:image/jpeg;base64,${picture}`}
          />
        ) : (
          <span
            aria-hidden="true"
            className="grid size-16 flex-none place-items-center rounded-inset bg-paper text-ink-3"
          >
            <Icon name={card.purchase ? "finance" : "card"} />
          </span>
        )}
        <div className="flex min-w-0 flex-1 flex-col gap-1">
          <CardHeading>{receipt.item}</CardHeading>
          <CardSub>{receipt.said.join(" · ")}</CardSub>
        </div>
      </div>
      {receipt.page && (
        <CardFoot>
          {/* Main opens it in the user's browser (windows.ts), never in this window. */}
          <a
            href={receipt.page}
            target="_blank"
            rel="noreferrer"
            className={buttonVariants({ variant: "quiet", size: "sm" })}
          >
            Open receipt
          </a>
        </CardFoot>
      )}
    </CardFrame>
  );
}

/** A settled card's receipt: a paid purchase's, or a paid quote's once its work is done and it
 * charged something; null for anything else. Only what the engine said: a missing order or page
 * is left out. */
function receiptOf(card: ApprovalCard): Receipt | null {
  if (card.status !== "sent" || !settledOutcome(card)) return null;
  const { purchase, quote } = card;
  if (purchase?.receipt) {
    const { paid_with, order, page } = purchase.receipt;
    return {
      item: purchase.item,
      said: [`Paid ${purchase.amount.display}`, paid_with, ...(order ? [`Order ${order}`] : [])],
      page: page?.startsWith("https://") ? page : null,
    };
  }
  const charged = quote?.receipt?.charged_micro_usd ?? 0;
  if (charged > 0)
    return { item: card.summary, said: [`Paid ${dollars(charged)}`, "Atlas balance"], page: null };
  return null;
}

/** The confirmation page's picture of a paid purchase, for the thumbnail; null until it comes, and
 * for a purchase with none. */
function usePicture(card: ApprovalCard, paid: boolean): string | null {
  return useCardPicture(card.id, paid);
}
