// The windows a Rolodex page opens beside itself: a source note, and its History with Undo.
import { useState } from "react";
import {
  type RolodexChange,
  useRolodexHistory,
  useSourceNote,
  useUndoChange,
} from "../../api/rolodex-pages";
import { Modal } from "../../components/modal";
import { Markdown } from "../../components/markdown";
import { Skeleton } from "../../components/page";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { useRepZone } from "../../api/settings";
import { whenOf } from "../../lib/time";
import { useMinute } from "../../lib/use-now";
import { waitsForAtlas } from "../rolodex";

export function SourceNote({ path, onClose }: { path: string; onClose: () => void }) {
  const note = useSourceNote(path);
  return (
    <Modal title="Source" onClose={onClose}>
      {note.isPending ? (
        <Skeleton />
      ) : note.isError ? (
        <p role="status" className="m-0 text-meta text-ink-2">
          Atlas couldn't open this source right now.
        </p>
      ) : note.data === null ? (
        <p role="status" className="m-0 text-meta text-ink-2">
          This source note isn't in People any more.
        </p>
      ) : (
        <Markdown text={note.data ?? ""} variant="document" />
      )}
    </Modal>
  );
}

const BY = { atlas: "Atlas", user: "You" } as const;

export function PageHistory({
  path,
  offline,
  onClose,
}: {
  path: string;
  offline: boolean;
  onClose: () => void;
}) {
  const history = useRolodexHistory(path);
  const changes = history.data?.pages.flat() ?? [];
  const undo = useUndoChange();
  const [refused, setRefused] = useState<string | null>(null);
  const now = useMinute();
  const zone = useRepZone();
  const undoOne = (change: RolodexChange) => {
    if (waitsForAtlas(offline)) return;
    setRefused(null);
    undo.mutate(change.id, {
      onSuccess: () => toast(`Undone: ${change.why}`),
      onError: (error) =>
        setRefused(error instanceof Error && error.message ? error.message : UNDO_FAILED),
    });
  };
  return (
    <Modal title="Page history" onClose={onClose}>
      {refused && (
        <p role="alert" className="m-0 rounded-inset bg-paper-3 px-3 py-2 text-meta text-ink">
          Atlas couldn't undo that change. {refused}
        </p>
      )}
      {history.isPending ? (
        <Skeleton />
      ) : history.isError ? (
        <p role="status" className="m-0 text-meta text-ink-2">
          Atlas couldn't read this page's History right now.
        </p>
      ) : changes.length === 0 ? (
        <p className="m-0 text-meta text-ink-2">No changes yet.</p>
      ) : (
        <ol aria-label="Changes" className="m-0 flex list-none flex-col gap-3 p-0">
          {changes.map((change) => (
            <li
              key={change.id}
              className="flex items-start gap-3 border-b border-hair-2 pb-3 last:border-b-0"
            >
              <span className="flex min-w-0 flex-1 flex-col gap-0.5">
                <span className="text-meta text-ink [overflow-wrap:anywhere]">{change.why}</span>
                <span className="text-faint text-ink-3">
                  {BY[change.by]}, {whenOf(Date.parse(change.at), now, zone)}
                </span>
              </span>
              <Button
                variant="ghost"
                size="sm"
                aria-label={`Undo: ${change.why}`}
                disabled={undo.isPending}
                onClick={() => undoOne(change)}
              >
                Undo
              </Button>
            </li>
          ))}
        </ol>
      )}
      {history.hasNextPage && (
        <Button
          variant="ghost"
          size="sm"
          disabled={history.isFetchingNextPage}
          onClick={() => void history.fetchNextPage()}
        >
          Show older changes
        </Button>
      )}
    </Modal>
  );
}

const UNDO_FAILED = "Nothing changed; try again.";
