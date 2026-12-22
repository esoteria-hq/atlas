// Pinned review comments on an open Doc, Canvas or picture, drafted one by one and applied in
// one pass.
import { useRef, useState } from "react";
import type { ReviewComment } from "../../../contract/generated";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { Textarea } from "../../components/ui/textarea";

export interface QueuedComment {
  readonly id: string;
  readonly targetLabel: string;
  readonly snippet: string;
  readonly note: string;
  readonly payload: ReviewComment;
}

export function CommentDraftBox({
  targetLabel,
  snippet,
  written,
  onAdd,
  onCancel,
}: {
  targetLabel: string;
  snippet: string;
  /** The note, kept by whoever shows the box so it can't be lost with it. Return alone then adds
   * the comment (Shift Return starts a line), and Escape leaves the field before it closes. */
  written?: { note: string; onNote: (note: string) => void };
  onAdd: (note: string) => void;
  onCancel: () => void;
}) {
  const [own, setOwn] = useState("");
  const note = written?.note ?? own;
  const setNote = written?.onNote ?? setOwn;
  const cancel = useRef<HTMLButtonElement>(null);
  const trimmed = note.trim();
  const submit = () => {
    if (!trimmed) return;
    onAdd(trimmed);
    // Whoever keeps the note has it, and has moved on from it.
    if (!written) setOwn("");
  };
  return (
    <div
      role="region"
      aria-label="Add a comment"
      className="flex flex-col gap-2 rounded-paper border border-hair-2 bg-paper p-3"
    >
      <div className="flex min-w-0 flex-col gap-1">
        <span className="text-faint font-medium text-ink-3">{targetLabel}</span>
        {snippet && (
          <p className="m-0 line-clamp-2 rounded-inset bg-paper-2 px-2.5 py-1.5 text-faint text-ink-2">
            “{snippet}”
          </p>
        )}
      </div>
      <Textarea
        aria-label="Comment note"
        placeholder="What should Atlas change here?"
        value={note}
        autoFocus
        onFocus={({ currentTarget: field }) => {
          // Words brought back are gone on with, not typed in front of.
          if (written) field.setSelectionRange(field.value.length, field.value.length);
        }}
        onChange={(event) => setNote(event.target.value)}
        onKeyDown={(event) => {
          const adds = event.metaKey || event.ctrlKey || (!!written && !event.shiftKey);
          if (adds && event.key === "Enter" && !event.nativeEvent.isComposing) {
            event.preventDefault();
            submit();
          } else if (event.key === "Escape") {
            event.preventDefault();
            if (!written || !trimmed) return onCancel();
            event.stopPropagation();
            cancel.current?.focus();
          }
        }}
      />
      <div className="flex items-center justify-end gap-2">
        <Button ref={cancel} type="button" variant="quiet" size="sm" onClick={onCancel}>
          Cancel
        </Button>
        <Button type="button" variant="primary" size="sm" disabled={!trimmed} onClick={submit}>
          Add comment
        </Button>
      </div>
    </div>
  );
}

export function ReviewCommentsTray({
  comments,
  numbered = false,
  quiet = false,
  onEdit,
  onRemove,
  onClear,
  onApply,
}: {
  comments: readonly QueuedComment[];
  /** One line of numbered chips, for comments whose pins are in sight where they were made. */
  numbered?: boolean;
  /** Another thing is the one to do next, such as a comment being written. */
  quiet?: boolean;
  /** Opens a comment again where it was made, to read whole or write anew. */
  onEdit?: (comment: QueuedComment) => void;
  onRemove: (id: string) => void;
  onClear: () => void;
  onApply: () => void;
}) {
  if (comments.length === 0) return null;
  const count = comments.length;
  const countLabel = count === 1 ? "1 pinned comment" : `${count} pinned comments`;
  const applyLabel = count === 1 ? "Apply comment" : `Apply ${count} comments`;
  if (numbered)
    return (
      <section aria-label="Pinned comments" className="flex items-start gap-2">
        <ol className="m-0 flex min-w-0 flex-1 list-none flex-wrap gap-1.5 p-0">
          {comments.map((comment, at) => (
            <li
              key={comment.id}
              title={`${comment.targetLabel}: ${comment.note}`}
              className="flex h-[30px] min-w-0 items-center gap-1.5 rounded-full bg-paper-2 pr-1 pl-1.5 text-meta shadow-(--shadow-line)"
            >
              <span
                aria-hidden="true"
                className="grid size-5 flex-none place-items-center rounded-full bg-ink text-label font-medium text-paper-2 tabular-nums"
              >
                {at + 1}
              </span>
              <button
                type="button"
                data-raw="chip"
                aria-label={`Change comment ${at + 1}, ${comment.targetLabel}: ${comment.note}`}
                onClick={() => onEdit?.(comment)}
                className="max-w-[220px] cursor-pointer truncate rounded-[6px] text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
              >
                {comment.targetLabel}: {comment.note}
              </button>
              <Button
                type="button"
                variant="ghost"
                size="icon-xs"
                className="flex-none"
                aria-label={`Remove comment ${at + 1}`}
                onClick={() => onRemove(comment.id)}
              >
                <Icon name="x" size="xs" />
              </Button>
            </li>
          ))}
        </ol>
        <Button
          type="button"
          variant={quiet ? "quiet" : "primary"}
          size="sm"
          data-main-key={quiet ? undefined : ""}
          onClick={onApply}
        >
          {applyLabel}
        </Button>
      </section>
    );
  return (
    <section
      aria-label="Pinned comments"
      className="flex flex-col gap-2.5 rounded-paper border border-hair-2 bg-paper p-3"
    >
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-meta font-medium text-ink tabular-nums">{countLabel}</span>
        <Button type="button" variant="ghost" size="sm" className="ml-auto" onClick={onClear}>
          Clear
        </Button>
        <Button type="button" variant="primary" size="sm" onClick={onApply}>
          {applyLabel}
        </Button>
      </div>
      <ul className="m-0 flex list-none flex-col gap-1.5 p-0">
        {comments.map((comment) => (
          <li
            key={comment.id}
            className="flex items-start gap-2 rounded-inset bg-paper-2 px-2.5 py-2 text-meta"
          >
            <div className="flex min-w-0 flex-1 flex-col gap-0.5">
              <span className="text-faint font-medium text-ink-3">{comment.targetLabel}</span>
              {comment.snippet && (
                <span className="truncate text-faint text-ink-3">“{comment.snippet}”</span>
              )}
              <span className="text-ink [overflow-wrap:anywhere]">{comment.note}</span>
            </div>
            <Button
              type="button"
              variant="ghost"
              size="icon-xs"
              className="flex-none"
              aria-label="Remove comment"
              onClick={() => onRemove(comment.id)}
            >
              <Icon name="x" size="xs" />
            </Button>
          </li>
        ))}
      </ul>
    </section>
  );
}
