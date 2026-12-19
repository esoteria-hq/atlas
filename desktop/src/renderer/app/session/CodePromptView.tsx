// The user's prompt in an Atlas Code session: a full-width block marked on its left edge, not a
// bubble, with the files they sent and the same edit, copy, reply and send-again keys as a chat.
import type { CodeSessionView } from "../../../contract/generated";
import { CopyKey } from "../../components/copy-key";
import { Icon } from "../../components/icon";
import { usePlace } from "../../components/long-list";
import { Button } from "../../components/ui/button";
import { useToolbar } from "../../components/use-toolbar";
import { cn } from "../../lib/utils";
import type { RepMessage } from "../../store/chat";
import { SentCard } from "./AttachedCardView";
import { ReactionPill } from "./bubble";
import { MessageEditor } from "./MessageEditor";
import { normalizeQuotedText, type QuotedReply, splitLeadingQuote } from "./quote-reply";
import { SentFiles } from "./RepMessageView";

/** Where the prompt runs, in a few words: the repo or folder, and the branch. */
function workspaceLabel(session: CodeSessionView | null | undefined): string {
  if (!session) return "";
  const root = session.workspace_root.split("/").filter(Boolean).at(-1) ?? "";
  const where = session.repo?.trim() || root;
  const branch = session.branch?.trim() ?? "";
  return [where, branch].filter(Boolean).join(" · ");
}

export function CodePromptView({
  message,
  codeSession = null,
  canAct,
  editing,
  onEditing,
  onEdit,
  onQuote,
  onResend,
  onDelete,
}: {
  message: RepMessage;
  codeSession?: CodeSessionView | null;
  canAct: boolean;
  editing: boolean;
  onEditing: (editing: boolean) => void;
  onEdit: (text: string) => boolean;
  onQuote?: ((quote: QuotedReply) => void) | undefined;
  onResend?: (() => void) | undefined;
  onDelete?: (() => void) | undefined;
}) {
  const { ref: barRef, onKeyDown: barKeys, onFocus: barFocus } = useToolbar<HTMLDivElement>();
  const place = usePlace();
  if (editing) {
    return (
      <article data-role="rep" data-message={message.id} {...place} className="self-stretch">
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
  const { quote, body } = splitLeadingQuote(message.text);
  const words = quote !== null ? body : message.text;
  const where = workspaceLabel(codeSession);
  return (
    <article
      data-role="rep"
      data-message={message.id}
      data-code-prompt=""
      {...place}
      className="group/you flex min-w-0 flex-col gap-1.5 self-stretch rounded-l-[4px] rounded-r-[10px] border border-hair-2 border-l-2 border-l-ink bg-paper px-3.5 py-2.5"
    >
      <header className="flex min-w-0 items-center gap-2 text-faint text-ink-3">
        <span className="flex-none font-medium text-ink-2">You</span>
        {where && <span className="min-w-0 truncate font-mono">{where}</span>}
        <div
          ref={barRef}
          role="toolbar"
          aria-label="Message actions"
          onKeyDown={barKeys}
          onFocus={barFocus}
          className="-my-1 ml-auto flex flex-none items-center gap-0.5 opacity-0 transition-opacity duration-150 group-focus-within/you:opacity-100 group-hover/you:opacity-100"
        >
          {editable && (
            <Button
              variant="faint"
              size="icon-sm"
              aria-label="Edit message"
              title="Edit message"
              disabled={!canAct}
              onClick={() => onEditing(true)}
            >
              <Icon name="pen" size="xs" />
            </Button>
          )}
          <CopyKey text={message.text} />
          {Boolean(onQuote && message.text.trim()) && (
            <Button
              variant="faint"
              size="icon-sm"
              aria-label="Reply"
              title="Reply"
              onClick={() => {
                const text = normalizeQuotedText(body || message.text);
                if (text) onQuote?.({ messageId: message.id, role: "rep", text });
              }}
            >
              <Icon name="chat" size="xs" />
            </Button>
          )}
          {editable && (
            <Button
              variant="faint"
              size="icon-sm"
              aria-label="Send again"
              title="Send again"
              disabled={!canAct}
              onClick={() => onEdit(message.text)}
            >
              <Icon name="undo" size="xs" />
            </Button>
          )}
        </div>
      </header>
      {message.card && <SentCard card={message.card} />}
      {message.files.length > 0 && (
        <div className="flex min-w-0 flex-col items-start gap-1.5 [&_ul]:justify-start">
          <SentFiles files={message.files} />
        </div>
      )}
      {quote !== null && (
        <div
          data-quoted=""
          className="line-clamp-3 border-l-2 border-l-hair pl-2.5 text-meta whitespace-pre-wrap text-ink-3"
        >
          {quote}
        </div>
      )}
      {words.trim() && (
        <p className="m-0 min-w-0 cursor-text text-body whitespace-pre-wrap text-ink [overflow-wrap:anywhere]">
          {words}
        </p>
      )}
      {message.delivery && (
        <PromptDelivery delivery={message.delivery} onResend={onResend} onDelete={onDelete} />
      )}
      {message.reaction && <ReactionPill emoji={message.reaction} />}
    </article>
  );
}

function PromptDelivery({
  delivery,
  onResend,
  onDelete,
}: {
  delivery: NonNullable<RepMessage["delivery"]>;
  onResend?: (() => void) | undefined;
  onDelete?: (() => void) | undefined;
}) {
  const failed = delivery.state === "failed";
  const said =
    delivery.state === "queued"
      ? "Sent while offline · Will send when back online"
      : delivery.state === "retrying"
        ? "Retrying send…"
        : ["Failed to send", delivery.error.trim()].filter(Boolean).join(" · ");
  return (
    <div className="flex flex-wrap items-center gap-2 text-faint text-ink-3">
      <span role={failed ? "alert" : "status"} className={cn(failed && "text-ink-2")}>
        {said}
      </span>
      {failed && onResend && (
        <Button
          type="button"
          variant="link"
          size="sm"
          aria-label="Resend message"
          onClick={onResend}
        >
          Resend
        </Button>
      )}
      {delivery.state !== "retrying" && onDelete && (
        <Button
          type="button"
          variant="link"
          size="sm"
          aria-label={failed ? "Delete message" : "Cancel"}
          onClick={onDelete}
        >
          {failed ? "Delete" : "Cancel"}
        </Button>
      )}
    </div>
  );
}
