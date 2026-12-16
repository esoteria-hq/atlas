// Multi-select batch inbox cleanup card: check senders, run cleanup, optionally schedule monthly.
import { useState } from "react";
import type {
  InboxCleanupCard as InboxCleanupCardModel,
  InboxCleanupSender,
} from "../../../contract/generated";
import { CardFrame, CardHeading, CardSub } from "../../components/card-frame";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import { said, useCardChatAction } from "./card-chat-action";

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

  const submitLabel = `${actionLabel} ${plural(selectedSenders.length, "sender", "senders")} (${plural(selectedEmails, "email", "emails")})`;

  return (
    <CardFrame label={title} compact>
      <div className="flex min-w-0 flex-col gap-2.5">
        <div className="flex min-w-0 items-start gap-2.5">
          <span
            aria-hidden="true"
            className="grid size-9 flex-none place-items-center rounded-[10px] border border-hair-2 bg-paper text-ink-2"
          >
            <Icon name="inbox" size="s" />
          </span>
          <div className="flex min-w-0 flex-1 flex-col gap-0.5">
            <span className="text-faint text-ink-3">Inbox cleanup</span>
            <CardHeading>{title}</CardHeading>
            <CardSub>
              {said(
                card.account,
                plural(card.senders.length, "sender", "senders"),
                plural(totalEmails, "email", "emails"),
              )}
            </CardSub>
          </div>
          {!submitted && card.senders.length > 0 && (
            <div className="flex flex-none items-center gap-1">
              <Button
                type="button"
                variant="ghost"
                size="sm"
                disabled={allSelected}
                onClick={selectAll}
              >
                Select all
              </Button>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                disabled={noneSelected}
                onClick={clearAll}
              >
                Clear
              </Button>
            </div>
          )}
        </div>

        <fieldset
          disabled={submitted !== null}
          className="m-0 flex min-w-0 flex-col gap-1 border-0 p-0"
        >
          <legend className="sr-only">Senders to clean up</legend>
          {card.senders.map((sender) => {
            const checked = selectedAddresses.has(sender.address);
            return (
              <label
                key={sender.address}
                className={cn(
                  "flex min-w-0 cursor-pointer items-center gap-2.5 rounded-[10px] border px-2.5 py-2 text-meta transition-colors",
                  checked ? "border-hair bg-paper text-ink" : "border-hair-2 bg-paper-2 text-ink-3",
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
                  <span className="truncate font-medium text-ink">
                    {sender.label || sender.address}
                  </span>
                  {sender.label && (
                    <span className="truncate text-faint text-ink-3">{sender.address}</span>
                  )}
                </span>
                {sender.category && (
                  <span className="flex-none rounded-[6px] border border-hair-2 bg-paper-2 px-1.5 py-0.5 text-faint text-ink-3">
                    {sender.category}
                  </span>
                )}
                <span className="flex-none text-faint tabular-nums text-ink-2">
                  {plural(sender.email_count, "email", "emails")}
                </span>
              </label>
            );
          })}
        </fieldset>

        {submitted === null ? (
          <div className="flex flex-wrap items-center justify-between gap-2 pt-0.5">
            <span aria-live="polite" className="text-faint tabular-nums text-ink-3">
              {noneSelected
                ? "Select at least one sender"
                : `${plural(selectedSenders.length, "sender", "senders")} · ${plural(selectedEmails, "email", "emails")} selected`}
            </span>
            <Button
              type="button"
              variant="primary"
              size="sm"
              disabled={noneSelected}
              onClick={submitSelection}
            >
              {submitLabel}
            </Button>
          </div>
        ) : (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-[10px] border border-hair-2 bg-paper px-3 py-2 text-meta">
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
