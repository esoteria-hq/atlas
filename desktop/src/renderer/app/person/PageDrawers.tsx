// The drawers a Rolodex page opens beside itself (.scratch/rolodex-wiki/spec.md, The app): a source
// note, the short note of one email, meeting, document or message the page relies on
// (rolodex.source); and History, the page's changes newest first (fifty, then fifty more on Show
// older changes), each saying who made it (Atlas or you), why and when, with Undo (rolodex.undo),
// whose refusal (a later change touched the same page) is said in the drawer.
import { useState } from "react";
import {
  type RolodexChange,
  useRolodexHistory,
  useSourceNote,
  useUndoChange,
} from "../../api/rolodex-pages";
import { Drawer } from "../../components/drawer";
import { Markdown } from "../../components/markdown";
import { Skeleton } from "../../components/page";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { whenOf } from "../../lib/time";
import { waitsForAtlas } from "../rolodex";

/** One source note, read in a drawer; its own links stay out of the app. */
export function SourceNote({ path, onClose }: { path: string; onClose: () => void }) {
  const note = useSourceNote(path);
  return (
    // Its storage path (raw/2026/11/…) is the engine's own: the note's title names it.
    <Drawer title="Source" onClose={onClose}>
      {note.isPending ? (
        <Skeleton />
      ) : note.isError ? (
        <p role="status" className="m-0 text-meta text-ink-2">
          Atlas couldn't open this source right now.
        </p>
      ) : note.data === null ? (
        <p role="status" className="m-0 text-meta text-ink-2">
          This source note isn't in your Rolodex any more.
        </p>
      ) : (
        <Markdown text={note.data ?? ""} variant="document" />
      )}
    </Drawer>
  );
}

/** Who made a change, in a word. */
const BY = { atlas: "Atlas", user: "You" } as const;

/** The page's History: every change, and Undo on each. */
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
  // eslint-disable-next-line react/purity -- a clock read in render, until ESO-308 moves it to useNow
  const now = new Date();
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
    <Drawer title="History" onClose={onClose}>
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
                  {BY[change.by]}, {whenOf(Date.parse(change.at), now)}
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
    </Drawer>
  );
}

const UNDO_FAILED = "Nothing changed; try again.";
