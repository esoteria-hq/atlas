// The receipt card under a chat's reply once a purchase or a paid Sales quote settled `sent`.
import type { ApprovalCard } from "../../../contract/generated";
import { worthOf } from "../../api/worth";
import { CardFoot, CardFrame, CardHead, CardHeading, CardSub } from "../../components/card-frame";
import { Icon } from "../../components/icon";
import { buttonVariants } from "../../components/ui/button";
import { dollars } from "../../lib/dollars";
import { useCardPicture } from "./BrowserCard";
import { settledOutcome } from "./CardActionState";
import { bookOf, CategoryTag } from "./CategoryTag";

interface Receipt {
  item: string;
  said: string[];
  page: string | null;
}

export function ReceiptCard({ card }: { card: ApprovalCard }) {
  const receipt = receiptOf(card);
  const purchase = card.body.kind === "finance.buy" ? card.body.purchase : null;
  const picture = usePicture(card, !!purchase?.receipt);
  if (!receipt) return null;
  const money = { financial: card.financial, worth: worthOf(card), category: card.category };
  return (
    <CardFrame label="Receipt" book={bookOf(money)}>
      <CardHead
        icon={purchase ? "finance" : "card"}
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
            <Icon name={purchase ? "finance" : "card"} />
          </span>
        )}
        <div className="flex min-w-0 flex-1 flex-col gap-1">
          <CardHeading>{receipt.item}</CardHeading>
          <CardSub>{receipt.said.join(" · ")}</CardSub>
        </div>
      </div>
      {receipt.page && (
        <CardFoot>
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

function receiptOf(card: ApprovalCard): Receipt | null {
  if (card.status !== "sent" || !settledOutcome(card)) return null;
  const { body } = card;
  if (body.kind === "finance.buy" && body.purchase.receipt) {
    const { purchase } = body;
    const { paid_with, order, page } = body.purchase.receipt;
    return {
      item: purchase.item,
      said: [`Paid ${purchase.amount.display}`, paid_with, ...(order ? [`Order ${order}`] : [])],
      page: page?.startsWith("https://") ? page : null,
    };
  }
  const charged = body.kind === "sales.quote" ? (body.quote?.receipt?.charged_micro_usd ?? 0) : 0;
  if (charged > 0)
    return { item: card.summary, said: [`Paid ${dollars(charged)}`, "Atlas balance"], page: null };
  return null;
}

function usePicture(card: ApprovalCard, paid: boolean): string | null {
  return useCardPicture(card.id, paid);
}
