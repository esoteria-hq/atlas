// Multi-select batch inbox cleanup card: check senders, run cleanup, optionally schedule monthly.
import { useState } from "react";
import type {
  InboxCleanupCard as InboxCleanupCardModel,
  InboxCleanupSender,
} from "../../../contract/generated";
import { CardFrame } from "../../components/card-frame";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import { said, useCardChatAction } from "./card-chat-action";
import { FoundFoot, FoundHead } from "./found-card";

const DEFAULT_ACTION = "Archive & unsubscribe";
const DEFAULT_MONTHLY_PROMPT =
  "Set up a monthly routine to archive and unsubscribe from noisy newsletters and senders like these.";

function plural(count: number, one: string, many: string): string {
  return `${count} ${count === 1 ? one : many}`;
}

function initialSelection(senders: readonly InboxCleanupSender[]): Set<string> {
  return new Set(senders.filter((sender) => sender.selected !== false).map((s) => s.address));
}

function cleanupPrompt(
  actionLabel: string,
  selected: readonly InboxCleanupSender[],
  totalEmails: number,
): string {
  const list = selected
    .map((sender) => `${sender.address} (${plural(sender.email_count, "email", "emails")})`)
    .join(", ");
  return `${actionLabel} ${plural(selected.length, "sender", "senders")} (${plural(totalEmails, "email", "emails")}): ${list}`;
}

/** Multi-select checklist card for archiving and unsubscribing from noisy senders in one batch. */
export function InboxCleanupCard({
  card,
  onSubmit,
  onScheduleMonthly,
}: {
  card: InboxCleanupCardModel;
  onSubmit?: (selected: readonly InboxCleanupSender[]) => void;
  onScheduleMonthly?: () => void;
}) {
  const { sendPrompt } = useCardChatAction();
  const [selectedAddresses, setSelectedAddresses] = useState<ReadonlySet<string>>(() =>
    initialSelection(card.senders),
  );
  const [submitted, setSubmitted] = useState<{ senders: number; emails: number } | null>(null);
  const [monthlyRequested, setMonthlyRequested] = useState(false);

  const title = card.title || "Inbox cleanup";
  const actionLabel = card.action_label || DEFAULT_ACTION;
  const selectedSenders = card.senders.filter((sender) => selectedAddresses.has(sender.address));
  const selectedEmails = selectedSenders.reduce((sum, sender) => sum + sender.email_count, 0);
  const totalEmails = card.senders.reduce((sum, sender) => sum + sender.email_count, 0);
  const allSelected = card.senders.length > 0 && selectedSenders.length === card.senders.length;
  const noneSelected = selectedSenders.length === 0;

  const toggleSender = (address: string) => {
    setSelectedAddresses((prev) => {
      const next = new Set(prev);
      if (next.has(address)) next.delete(address);
      else next.add(address);
      return next;
    });
  };

  const selectAll = () => {
    setSelectedAddresses(new Set(card.senders.map((sender) => sender.address)));
  };

  const clearAll = () => {
    setSelectedAddresses(new Set());
  };

  const submitSelection = () => {
    if (selectedSenders.length === 0) return;
    if (onSubmit) {
      onSubmit(selectedSenders);
    } else {
      sendPrompt(cleanupPrompt(actionLabel, selectedSenders, selectedEmails), "Inbox cleanup");
    }
    setSubmitted({ senders: selectedSenders.length, emails: selectedEmails });
  };

  const scheduleMonthly = () => {
    if (monthlyRequested) return;
    if (onScheduleMonthly) {
      onScheduleMonthly();
    } else {
      sendPrompt(card.monthly_prompt || DEFAULT_MONTHLY_PROMPT, "Monthly inbox cleanup");
    }
    setMonthlyRequested(true);
  };

  const most = Math.max(1, ...card.senders.map((sender) => sender.email_count));
  const submitLabel = `${actionLabel} ${plural(selectedSenders.length, "sender", "senders")} (${plural(selectedEmails, "email", "emails")})`;

  return (
    <CardFrame label={title} compact>
      <FoundHead
        icon="inbox"
        kind="Inbox cleanup"
        title={title}
        sub={said(
          card.account,
          plural(card.senders.length, "sender", "senders"),
          plural(totalEmails, "email", "emails"),
        )}
      />
      <div className="flex min-w-0 flex-col gap-2.5">
        <fieldset
          disabled={submitted !== null}
          className="m-0 -mx-2.5 flex min-w-0 flex-col border-0 p-0"
        >
          <legend className="sr-only">Senders to clean up</legend>
          {card.senders.map((sender) => {
            const checked = selectedAddresses.has(sender.address);
            return (
              <label
                key={sender.address}
                className={cn(
                  "relative flex min-w-0 cursor-pointer items-center gap-2.5 rounded-[6px] px-2.5 py-1.5 text-meta transition-colors hover:bg-paper",
                  !checked && "text-ink-3",
                  submitted !== null && "cursor-default opacity-80",
                )}
              >
                <input
                  type="checkbox"
                  checked={checked}
                  onChange={() => toggleSender(sender.address)}
                  className="size-4 flex-none accent-ink"
                />
                <span className="flex min-w-0 flex-1 flex-col">
                  <span className={cn("truncate font-medium", checked && "text-ink")}>
                    {sender.label || sender.address}
                  </span>
                  {(sender.label || sender.category) && (
                    <span className="truncate text-faint text-ink-3">
                      {said(sender.label ? sender.address : null, sender.category)}
                    </span>
                  )}
                </span>
                <Weight share={sender.email_count / most} on={checked} />
                <span className="w-16 flex-none text-right text-faint text-ink-2">
                  {plural(sender.email_count, "email", "emails")}
                </span>
              </label>
            );
          })}
        </fieldset>

        {submitted === null ? (
          <FoundFoot
            left={
              card.senders.length > 0 && (
                <>
                  <FoundWord disabled={allSelected} onClick={selectAll}>
                    Select all
                  </FoundWord>
                  <FoundWord disabled={noneSelected} onClick={clearAll}>
                    Clear
                  </FoundWord>
                  <span aria-live="polite" className="sr-only">
                    {noneSelected
                      ? "Select at least one sender"
                      : `${plural(selectedSenders.length, "sender", "senders")} · ${plural(selectedEmails, "email", "emails")} selected`}
                  </span>
                </>
              )
            }
          >
            <Button
              type="button"
              variant="primary"
              size="sm"
              disabled={noneSelected}
              onClick={submitSelection}
            >
              {submitLabel}
            </Button>
          </FoundFoot>
        ) : (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-[10px] bg-paper px-3 py-2 text-meta">
            <span className="text-ink-2">
              Cleanup requested for {plural(submitted.senders, "sender", "senders")} (
              {plural(submitted.emails, "email", "emails")}).
            </span>
            <Button
              type="button"
              variant="quiet"
              size="sm"
              disabled={monthlyRequested}
              onClick={scheduleMonthly}
            >
              <Icon name="repeat" size="xs" />
              {monthlyRequested ? "Monthly cleanup requested" : "Run this cleanup monthly?"}
            </Button>
          </div>
        )}
      </div>
    </CardFrame>
  );
}

/** How much of the noise is theirs, against the noisiest of them. */
function Weight({ share, on }: { share: number; on: boolean }) {
  return (
    <span
      aria-hidden="true"
      data-light="night"
      className="flex h-1.5 w-20 flex-none justify-end @max-[440px]/card:hidden"
    >
      <i
        className={cn(
          "h-full min-w-1.5 rounded-full transition-colors duration-150",
          on ? "bg-ink" : "bg-paper-3",
        )}
        style={{ width: `${share * 100}%` }}
      />
    </span>
  );
}

function FoundWord(props: { disabled: boolean; onClick: () => void; children: string }) {
  return (
    <button
      type="button"
      data-raw="word"
      className="text-meta text-ink-3 transition-colors enabled:hover:text-ink disabled:opacity-50"
      {...props}
    />
  );
}
