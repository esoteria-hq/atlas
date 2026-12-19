// A direct-chat user prompt: subtle right-aligned light paper box (no ink bubble) with full edit,
// copy, quote-reply, resend, delete, attachment, and card support.
import { Fragment } from "react";
import { isPrivateLinkCandidate, useLinkTitles } from "../../api/link-titles";
import { CopyKey } from "../../components/copy-key";
import { Icon } from "../../components/icon";
import { usePlace } from "../../components/long-list";
import { Button } from "../../components/ui/button";
import { useToolbar } from "../../components/use-toolbar";
import { cn } from "../../lib/utils";
import type { RepMessage } from "../../store/chat";
import { usePaneShowing } from "../../store/side-pane";
import { useSessionId } from "../side-pane/pane-toggle";
import { SentCard } from "./AttachedCardView";
import { ReactionPill } from "./bubble";
import { splitBubbleLinks } from "./bubble-links";
import { MessageEditor } from "./MessageEditor";
import { normalizeQuotedText, type QuotedReply, splitLeadingQuote } from "./quote-reply";
import { DeliveryStatus, SentFiles } from "./RepMessageView";

export function DirectPromptView({
  message,
  canAct,
  editing,
  onEditing,
  onEdit,
  onQuote,
  onResend,
  onDelete,
}: {
  message: RepMessage;
  canAct: boolean;
  editing: boolean;
  onEditing: (editing: boolean) => void;
  onEdit: (text: string) => boolean;
  onQuote?: ((quote: QuotedReply) => void) | undefined;
  onResend?: (() => void) | undefined;
  onDelete?: (() => void) | undefined;
}) {
  const paneShowing = usePaneShowing(useSessionId());
  const { ref: barRef, onKeyDown: barKeys, onFocus: barFocus } = useToolbar<HTMLDivElement>();
  const place = usePlace();
  if (editing) {
    return (
      <article
        data-role="rep"
        data-message={message.id}
        data-direct-prompt=""
        {...place}
        className="self-stretch"
      >
        <MessageEditor
          text={message.text}
          canSend={canAct}
          onSend={(text) => {
            const sent = onEdit(text);
            if (sent) onEditing(false);
            return sent;
          }}
          onCancel={() => onEditing(false)}
        />
      </article>
    );
  }
  const editable = message.messageId !== null && !message.compacted;
  return (
    <article
      data-role="rep"
      data-message={message.id}
      data-direct-prompt=""
      {...place}
      className="group/you flex max-w-[85%] flex-col items-end self-end"
    >
      <div className="flex min-w-0 flex-col items-end gap-1.5">
        {message.card && <SentCard card={message.card} />}
        <SentFiles files={message.files} />
        <div
          className={cn(
            "flex min-w-0 gap-1",
            paneShowing ? "flex-col-reverse items-end" : "items-center",
          )}
        >
          <div
            ref={barRef}
            role="toolbar"
            aria-label="Message actions"
            onKeyDown={barKeys}
            onFocus={barFocus}
            className="flex flex-none items-center gap-0.5 opacity-0 transition-opacity duration-150 group-focus-within/you:opacity-100 group-hover/you:opacity-100"
          >
            <Button
              variant="faint"
              size="icon-sm"
              className={cn(!editable && "invisible")}
              aria-hidden={!editable || undefined}
              aria-label="Edit message"
              title="Edit message"
              disabled={!canAct || !editable}
              onClick={() => onEditing(true)}
            >
              <Icon name="pen" size="xs" />
            </Button>
            <CopyKey text={message.text} />
            {Boolean(onQuote && message.text.trim()) && (
              <Button
                variant="faint"
                size="icon-sm"
                aria-label="Reply"
                title="Reply"
                onClick={() => {
                  const { body } = splitLeadingQuote(message.text);
                  const text = normalizeQuotedText(body || message.text);
                  if (text) onQuote?.({ messageId: message.id, role: "rep", text });
                }}
              >
                <Icon name="chat" size="xs" />
              </Button>
            )}
            <Button
              variant="faint"
              size="icon-sm"
              className={cn(!editable && "invisible")}
              aria-hidden={!editable || undefined}
              aria-label="Send again"
              title="Send again"
              disabled={!canAct || !editable}
              onClick={() => onEdit(message.text)}
            >
              <Icon name="undo" size="xs" />
            </Button>
          </div>
          {message.text.trim() && <DirectPromptBox text={message.text} />}
        </div>
        {message.delivery && (
          <DeliveryStatus delivery={message.delivery} onResend={onResend} onDelete={onDelete} />
        )}
        {message.reaction && <ReactionPill emoji={message.reaction} />}
      </div>
    </article>
  );
}

export function DirectPromptBox({ text }: { text: string }) {
  const { quote, body } = splitLeadingQuote(text);
  const parts = splitBubbleLinks(quote !== null ? body : text);
  const candidates = parts
    .filter((part): part is Extract<typeof part, { kind: "link" }> => part.kind === "link")
    .map((part) => part.href)
    .filter(isPrivateLinkCandidate);
  const titles = useLinkTitles(candidates);
  return (
    <div className="min-w-0 cursor-text rounded-[14px] border border-hair-2 bg-paper px-3.5 py-2.5 text-body whitespace-pre-wrap text-ink [overflow-wrap:anywhere]">
      {quote !== null && (
        <div
          data-quoted=""
          className="mb-1.5 line-clamp-3 border-l-2 border-hair pl-2.5 text-meta whitespace-pre-wrap text-ink-3"
        >
          {quote}
        </div>
      )}
      {parts.map((part, index) =>
        part.kind === "link" ? (
          <a
            key={index}
            href={part.href}
            title={part.href}
            target="_blank"
            rel="noreferrer"
            className="cursor-pointer underline decoration-ink-3 underline-offset-[3px] transition-colors hover:decoration-ink"
          >
            {titles.get(part.href) ?? part.label}
          </a>
        ) : (
          <Fragment key={index}>{part.text}</Fragment>
        ),
      )}
    </div>
  );
}
