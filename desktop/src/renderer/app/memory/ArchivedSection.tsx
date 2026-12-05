// All archived memory, including notes and context: still-current facts outside the prompt,
// with their source, Restore and Forget everywhere. Show more keeps a long archive usable.
import { useState } from "react";
import type { ArchivedLine } from "../../api/memory";
import { Button } from "../../components/ui/button";
import { deviceWord } from "../../lib/platform";
import { whenOf } from "../../lib/time";
import { useOffline } from "../../store/reach";
import { ForgetLine } from "./ForgetLine";
import { Cite, EMPTY, LINE, LINES, OFF, SectionHead } from "./memory-parts";
import { citeOf } from "./memory-words";
import { busyKey, type FileChanges } from "./use-file-changes";

const SECTION: Record<ArchivedLine["file"], string> = {
  about: "About you",
  context: "Context",
  business: "Facts",
  selling: "How you sell",
  preferences: "Preferences",
};
const PAGE = 50;

export function ArchivedSection({
  lines,
  now,
  changes,
}: {
  lines: readonly ArchivedLine[];
  now: Date;
  changes: FileChanges;
}) {
  const offline = useOffline();
  const [shown, setShown] = useState(PAGE);
  return (
    <>
      <SectionHead title="Archived memory" />
      <p className={EMPTY}>
        Still true and searchable. Atlas moved these out to make room; it doesn't read them at the
        start of every session.
      </p>
      {lines.length ? (
        <ol className={LINES}>
          {lines.slice(0, shown).map((line) => {
            const cite = citeOf(line.source, line.at, now, deviceWord());
            return (
              <li className={LINE} key={`${line.file}:${line.text}`}>
                <span className="col-start-1">{line.shown}</span>
                <Cite>
                  {SECTION[line.file]} · archived {whenOf(new Date(line.movedAt), now)}
                  {cite ? ` · ${cite}` : ""}
                </Cite>
                <div className="col-span-full flex items-start gap-1">
                  <Button
                    variant="ghost"
                    size="sm"
                    aria-label={`Restore: ${line.shown}`}
                    disabled={offline || changes.busy === busyKey.archive(line.undo)}
                    title={offline ? OFF : undefined}
                    onClick={() => void changes.restoreArchived(line.shown, line.undo)}
                  >
                    Restore
                  </Button>
                  <ForgetLine line={line} disabled={offline} />
                </div>
              </li>
            );
          })}
        </ol>
      ) : (
        <p className={EMPTY}>Nothing in Archived memory.</p>
      )}
      {shown < lines.length && (
        <Button variant="ghost" onClick={() => setShown((n) => n + PAGE)}>
          Show more archived memories
        </Button>
      )}
    </>
  );
}
