// Drawer to merge a duplicate Rolodex page into the current page atomically (undoable in History).
import { useState } from "react";
import {
  type RolodexPage,
  type RolodexPageEntry,
  useMergeRolodexPages,
  useRolodexFind,
  useRolodexList,
} from "../../api/rolodex-pages";
import { Drawer } from "../../components/drawer";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { SearchField } from "../../components/ui/search-field";

export function MergePageSheet({
  page,
  offline,
  onClose,
}: {
  page: RolodexPage;
  offline: boolean;
  onClose: () => void;
}) {
  const [query, setQuery] = useState("");
  const [picked, setPicked] = useState<RolodexPageEntry | null>(null);
  const [error, setError] = useState<string | null>(null);
  const merge = useMergeRolodexPages();
  const listTab = page.entry.kind === "company" ? "companies" : "all";
  const listed = useRolodexList(listTab);
  const found = useRolodexFind(query, 50, { keep: true });

  const pool = query.trim()
    ? (found.data?.pages ?? [])
    : (listed.data?.pages.flatMap((screen) => screen.pages) ?? []);
  const candidates = pool.filter(
    (entry) => entry.kind === page.entry.kind && entry.path !== page.entry.path,
  );

  const confirmMerge = () => {
    if (!picked || offline) return;
    setError(null);
    merge.mutate(
      { keep_path: page.entry.path, merge_path: picked.path },
      {
        onSuccess: (done) => {
          const linksNote =
            done.rewritten.length > 0
              ? ` and updated ${done.rewritten.length} linked ${done.rewritten.length === 1 ? "page" : "pages"}`
              : "";
          toast(`Merged ${picked.name} into ${page.entry.name}${linksNote}.`);
          onClose();
        },
        onError: (err) =>
          setError(err instanceof Error && err.message ? err.message : "Couldn't merge pages."),
      },
    );
  };

  return (
    <Drawer title={`Merge into ${page.entry.name}`} onClose={onClose}>
      <div className="flex flex-col gap-4">
        <p className="m-0 text-meta text-ink-2">
          Pick a duplicate {page.entry.kind} to fold into <strong>{page.entry.name}</strong>.
          Contact handles, notes, and incoming links move here in one step you can undo in History.
        </p>

        <SearchField
          value={query}
          onValue={setQuery}
          onSubmit={(event) => event.preventDefault()}
          placeholder={`Find duplicate ${page.entry.kind}`}
          label={`Find duplicate ${page.entry.kind}`}
        />

        <div
          className="flex max-h-64 flex-col gap-1 overflow-y-auto"
          role="listbox"
          aria-label="Duplicate pages"
        >
          {candidates.length === 0 ? (
            <p className="m-0 py-3 text-meta text-ink-3">
              No matching {page.entry.kind === "company" ? "companies" : "people"} found.
            </p>
          ) : (
            candidates.map((entry) => {
              const selected = picked?.path === entry.path;
              return (
                <button
                  key={entry.path}
                  type="button"
                  role="option"
                  aria-selected={selected}
                  onClick={() => setPicked(entry)}
                  className={
                    selected
                      ? "flex flex-col items-start rounded-[10px] bg-paper-3 px-3 py-2 text-left text-body text-ink shadow-[inset_0_0_0_1.5px_var(--color-ink)]"
                      : "flex flex-col items-start rounded-[10px] px-3 py-2 text-left text-body text-ink hover:bg-paper-3"
                  }
                >
                  <span className="font-medium">{entry.name}</span>
                  {(entry.emails[0] || entry.company_name || entry.title) && (
                    <span className="text-faint text-ink-3">
                      {[entry.title, entry.company_name, entry.emails[0]]
                        .filter(Boolean)
                        .join(" · ")}
                    </span>
                  )}
                </button>
              );
            })
          )}
        </div>

        {picked && (
          <p className="m-0 rounded-[10px] bg-paper-3 px-3 py-2 text-faint text-ink-2">
            Keeps <strong>{page.entry.name}</strong>, merges <strong>{picked.name}</strong> into it,
            and deletes the duplicate page.
          </p>
        )}

        {error && (
          <p role="alert" className="m-0 text-meta text-warn">
            {error}
          </p>
        )}

        <div className="flex justify-end gap-2">
          <Button type="button" variant="ghost" size="sm" onClick={onClose}>
            Cancel
          </Button>
          <Button
            type="button"
            variant="primary"
            size="sm"
            disabled={!picked || offline || merge.isPending}
            onClick={confirmMerge}
          >
            {merge.isPending ? "Merging…" : "Merge pages"}
          </Button>
        </div>
      </div>
    </Drawer>
  );
}
