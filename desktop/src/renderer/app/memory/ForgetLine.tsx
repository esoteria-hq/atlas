// Forget on What Atlas knows (docs/adr/2026-10-31-forget-purges-everywhere-and-keeps-a-marker.md):
// a line's words taken out of everywhere Atlas keeps them, History and the Rolodex included, with
// no Undo, so Forget first says plainly what it keeps (a "don't relearn" marker) and asks again;
// "Forgotten" only once Atlas checked every store, else where the words still are. Don't relearn
// lists the markers, each with Remove, after which Atlas may learn that topic again.
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { MEMORY_KEY, type PointKind, type ShownLine, useMemoryMarkers } from "../../api/memory";
import { useSources } from "../../api/sources";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { cn } from "../../lib/utils";
import { useOffline } from "../../store/reach";
import { LINE, LINES, OFF, SectionHead, THIRD } from "./memory-parts";

/** The overview's kinds whose lines are in USER.md or MEMORY.md, which Forget reaches. */
export const FORGETTABLE: ReadonlySet<PointKind> = new Set<PointKind>([
  "about",
  "context",
  "preference",
  "business",
  "selling",
]);

const ASKS =
  "Forget this everywhere, history and the Rolodex included? There's no Undo. Atlas keeps only a short marker of the topic so it isn't learned again.";

/** Forget, then the ask that says what it keeps, then the words forgotten everywhere: named by
 * the line's stored words, labelled by the words the page shows. */
export function ForgetLine({
  line: { text, shown },
  disabled,
}: {
  line: ShownLine;
  disabled?: boolean;
}) {
  const sources = useSources();
  const queries = useQueryClient();
  const offline = useOffline();
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);

  const forget = async () => {
    if (offline) {
      toast(OFF);
      return;
    }
    setBusy(true);
    const forgot = await attempt(sources.forgetEverywhere(text));
    if (forgot.ok) {
      const { marker, stillIn } = forgot.value;
      toast(
        stillIn.length === 0
          ? `Forgotten everywhere. Atlas keeps only “${marker.topic}” under Don't relearn, so it isn't learned again.`
          : `Atlas couldn't forget it from ${stillIn.join(", ")} just now. Press Forget again in a moment.`,
      );
      setAsking(false);
    } else toast("Atlas couldn't forget that just now. Try again in a moment.");
    await queries.invalidateQueries({ queryKey: MEMORY_KEY });
    setBusy(false);
  };

  if (!asking)
    return (
      <Button
        variant="ghost"
        size="sm"
        aria-label={`Forget: ${shown}`}
        title={offline ? OFF : "Forget everywhere"}
        disabled={disabled || offline}
        onClick={() => setAsking(true)}
      >
        Forget
      </Button>
    );
  return (
    <div role="group" aria-label={`Forget: ${shown}`} className="flex flex-col gap-1">
      <span className="max-w-[40ch] text-meta text-ink-2">{ASKS}</span>
      <div className="flex gap-1">
        <Button size="sm" disabled={busy} onClick={() => void forget()}>
          Forget everywhere
        </Button>
        <Button variant="ghost" size="sm" disabled={busy} onClick={() => setAsking(false)}>
          Cancel
        </Button>
      </div>
    </div>
  );
}

/** Don't relearn: what the user had Atlas forget, as its markers, each with Remove; nothing when
 * there are none. */
export function DontRelearn() {
  const sources = useSources();
  const queries = useQueryClient();
  const offline = useOffline();
  const read = useMemoryMarkers();
  const [busy, setBusy] = useState<number | null>(null);
  const markers = read.data ?? [];
  if (markers.length === 0) return null;

  const remove = async (id: number, topic: string) => {
    setBusy(id);
    const removed = await attempt(sources.removeMarker(id));
    if (removed.ok) toast(`Removed. Atlas may learn about “${topic}” again.`);
    else toast("Atlas couldn't remove that just now. Try again in a moment.");
    await queries.invalidateQueries({ queryKey: MEMORY_KEY });
    setBusy(null);
  };

  return (
    <section aria-label="Don't relearn" className="flex flex-col gap-2">
      <SectionHead title="Don't relearn" />
      <p className="m-0 max-w-[62ch] text-body text-ink-3">
        What you had Atlas forget. It keeps only these few words, so it doesn't learn the same thing
        again. Remove one and Atlas may learn it again.
      </p>
      <ul className={LINES}>
        {markers.map((marker) => (
          <li key={marker.id} className={LINE}>
            <span className="col-start-1">{marker.topic}</span>
            <Button
              variant="ghost"
              size="sm"
              aria-label={`Remove marker: ${marker.topic}`}
              title={offline ? OFF : undefined}
              disabled={offline || busy === marker.id}
              onClick={() => void remove(marker.id, marker.topic)}
              className={cn(THIRD)}
            >
              Remove
            </Button>
          </li>
        ))}
      </ul>
    </section>
  );
}
