// Quote preview chip shown above the composer field when replying to a message.
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import type { QuotedReply } from "./quote-reply";

export function QuoteChip({
  quote,
  onRemove,
  onJump,
}: {
  quote: QuotedReply;
  onRemove?: (() => void) | undefined;
  onJump?: ((messageId: string) => void) | undefined;
}) {
  return (
    <div className="flex items-center gap-2 px-3.5 pt-2.5 text-meta">
      <span aria-hidden="true" className="w-0.5 self-stretch rounded-full bg-ink" />
      <span className="flex-none text-ink-3">Quoting:</span>
      {onJump ? (
        <button
          type="button"
          onClick={() => onJump(quote.messageId)}
          title={quote.text}
          className="min-w-0 flex-1 cursor-pointer truncate text-left text-ink-2 transition-colors hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
        >
          {quote.text}
        </button>
      ) : (
        <span title={quote.text} className="min-w-0 flex-1 truncate text-ink-2">
          {quote.text}
        </span>
      )}
      {onRemove && (
        <Button
          variant="plain"
          size="icon-sm"
          aria-label="Remove quote"
          title="Remove quote"
          onClick={onRemove}
          type="button"
        >
          <Icon name="x" size="s" />
        </Button>
      )}
    </div>
  );
}
