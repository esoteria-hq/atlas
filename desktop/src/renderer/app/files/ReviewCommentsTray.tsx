// Pinned review comments on an open Doc, Canvas or picture, drafted one by one and applied in one pass.
import { useState } from "react";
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
  returnAdds = false,
  onAdd,
  onCancel,
}: {
  targetLabel: string;
  snippet: string;
  /** Return alone adds the comment, for a note of a few words; Shift Return starts a line. */
  returnAdds?: boolean;
  onAdd: (note: string) => void;
  onCancel: () => void;
}) {
  const [note, setNote] = useState("");
  const trimmed = note.trim();
  const submit = () => {
    if (!trimmed) return;
    onAdd(trimmed);
    setNote("");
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
        onChange={(event) => setNote(event.target.value)}
        onKeyDown={(event) => {
          const adds = event.metaKey || event.ctrlKey || (returnAdds && !event.shiftKey);
          if (adds && event.key === "Enter" && !event.nativeEvent.isComposing) {
            event.preventDefault();
            submit();
          } else if (event.key === "Escape") {
            event.preventDefault();
            onCancel();
          }
        }}
      />
      <div className="flex items-center justify-end gap-2">
        <Button type="button" variant="quiet" size="sm" onClick={onCancel}>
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
  onRemove,
  onClear,
  onApply,
}: {
  comments: readonly QueuedComment[];
  onRemove: (id: string) => void;
  onClear: () => void;
  onApply: () => void;
}) {
  if (comments.length === 0) return null;
  const count = comments.length;
  const countLabel = count === 1 ? "1 pinned comment" : `${count} pinned comments`;
  const applyLabel = count === 1 ? "Apply comment" : `Apply ${count} comments`;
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
