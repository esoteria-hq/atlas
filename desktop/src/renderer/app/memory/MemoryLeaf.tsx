// One part of Memory on the overview's lane: a leaf holding its lines whole, which run on into
// another column rather than down out of sight. A line is edited where it stands, and words being
// typed at the foot of the page show here, where they will be kept.
import { Fragment, type ReactNode, useId, useState } from "react";
import type { MemoryPointItem } from "../../api/memory";
import { useRepZone } from "../../api/settings";
import { Icon } from "../../components/icon";
import { lightOfIcon } from "../../components/icon-light";
import { Plate } from "../../components/plate";
import { Button } from "../../components/ui/button";
import { ROVING_ROW } from "../../components/use-roving-list";
import { prefersReducedMotion } from "../../lib/reduced-motion";
import { useNow } from "../../lib/use-now";
import { useOffline } from "../../store/reach";
import { FORGETTABLE, ForgetLine } from "./ForgetLine";
import { LineEditor } from "./MemoryEditors";
import { TextKey } from "./memory-parts";
import { type Kind, kindOf, oneOf } from "./memory-kinds";
import { citeOf } from "./memory-words";
import type { Removed, useOverviewChanges } from "./use-overview-changes";

type Changes = ReturnType<typeof useOverviewChanges>;

const COLUMN_PX = 276;
/** More lines than this wait behind a key. */
const MOST = 18;
const WEEK_MS = 7 * 86_400_000;

export function MemoryLeaf({
  kind,
  points,
  find,
  changes,
  coming,
  choosing,
  onAdd,
  onAll,
}: {
  kind: Kind;
  points: readonly MemoryPointItem[];
  find: string;
  changes: Changes;
  /** Words on their way here from the page's box. */
  coming: string | null;
  /** There are words in the box, so another leaf offers to take them. */
  choosing: boolean;
  onAdd: (() => void) | null;
  onAll: (() => void) | null;
}) {
  const id = useId();
  const [all, setAll] = useState(false);
  // The line being edited stays in sight, however far down it is.
  const editing = points.findIndex((point) => point.id === changes.edit?.point.id) >= MOST;
  const whole = all || !!find || editing || points.length <= MOST + 4;
  const shown = whole ? points : points.slice(0, MOST);
  const gone = changes.gone.filter((one) => one.point.kind === kind.kind);
  return (
    <div
      role="group"
      aria-labelledby={id}
      data-walk-item=""
      data-walk-name={kind.name}
      data-coming={coming !== null || undefined}
      data-light={lightOfIcon(kind.icon)}
      className="leaf memory-leaf"
    >
      <div className="flex h-8 flex-none items-center gap-2.5">
        <Plate icon={kind.icon} />
        <h3 id={id} className="m-0 flex-1 truncate text-body font-medium text-ink">
          {kind.name}
        </h3>
        {onAdd && coming === null && (
          <span className={choosing ? undefined : "memory-quiet"}>
            {choosing ? (
              <Button size="sm" variant="quiet" aria-label={`Keep in ${kind.name}`} onClick={onAdd}>
                Keep here
              </Button>
            ) : (
              <Button
                size="icon-sm"
                variant="faint"
                aria-label={`Add to ${kind.name}`}
                title={`Add to ${kind.name}`}
                onClick={onAdd}
              >
                <Icon name="plus" size="s" />
              </Button>
            )}
          </span>
        )}
        {onAll && !choosing && (
          <span className="memory-quiet">
            <Button
              size="icon-sm"
              variant="faint"
              disabled={changes.edit !== null}
              aria-label={`All of ${kind.name}`}
              title="Open all of it"
              onClick={onAll}
            >
              <Icon name="right" size="s" />
            </Button>
          </span>
        )}
      </div>
      <div data-column={COLUMN_PX} className="memory-columns" style={{ columnWidth: COLUMN_PX }}>
        <ul className="m-0 list-none p-0">
          {coming !== null && <Coming words={coming} />}
          {shown.map((point) => (
            <Line key={point.id} point={point} find={find} changes={changes} />
          ))}
          {gone.map((one) => (
            <Gone key={`gone-${one.point.id}`} forgotten={one} changes={changes} />
          ))}
        </ul>
        {points.length > MOST + 4 && !find && (
          <Button
            variant="ghost"
            size="sm"
            aria-expanded={whole}
            disabled={changes.edit !== null}
            onClick={() => setAll(!all)}
          >
            {whole ? "Show less" : `Show all ${points.length}`}
          </Button>
        )}
      </div>
    </div>
  );
}

/** The words in the page's box, where they will be kept once they are. */
function Coming({ words }: { words: string }) {
  return (
    <li
      aria-hidden="true"
      ref={(node) =>
        node?.closest(".memory-leaf")?.scrollIntoView?.({
          block: "nearest",
          inline: "nearest",
          behavior: prefersReducedMotion() ? "auto" : "smooth",
        })
      }
      className="memory-line memory-coming"
    >
      {words}
    </li>
  );
}

function Line({
  point,
  find,
  changes,
}: {
  point: MemoryPointItem;
  find: string;
  changes: Changes;
}) {
  const now = useNow(60_000);
  const offline = useOffline();
  const [open, setOpen] = useState(false);
  const at = point.at ? Date.parse(point.at) : null;
  const fresh = at !== null && at <= now && at >= now - WEEK_MS;
  const zone = useRepZone();
  const cite = citeOf(point.source, point.at, new Date(now), zone);
  const editing = changes.edit?.point.id === point.id;
  const resting = changes.busy || offline || changes.edit !== null;
  const editable = point.kind !== "brief_meetings";
  if (editing && changes.edit)
    return (
      <li className="memory-line" data-editing="">
        <LineEditor
          label={oneOf(point)}
          text={changes.edit.text}
          onText={changes.setText}
          maxLength={kindOf(point)?.max ?? 1200}
          busy={changes.busy}
          onSave={() => void changes.save()}
          onCancel={changes.cancel}
        />
      </li>
    );
  return (
    <li className="memory-line">
      <button
        type="button"
        aria-expanded={editable ? undefined : open}
        onClick={() => {
          if (editable && !resting) changes.open(point);
          else setOpen(!open);
        }}
        {...ROVING_ROW}
        className="w-full rounded-[6px] text-left text-body leading-[1.45] [overflow-wrap:anywhere] text-ink outline-offset-4"
      >
        <Found text={point.shown} find={find} />
        {fresh && <span className="sr-only"> (new this week)</span>}
      </button>
      <div className="memory-foot-row">
        <span className="min-w-0 flex-1 truncate">
          {fresh && <span className="font-medium text-ink-2">New this week</span>}
          {fresh && cite && <span aria-hidden="true"> · </span>}
          {cite && (
            <cite title={cite} className="not-italic">
              {cite}
            </cite>
          )}
        </span>
        <div className="memory-acts">
          {editable && (
            <TextKey
              label={`Edit: ${point.shown}`}
              disabled={resting}
              onClick={() => changes.open(point)}
            >
              Edit
            </TextKey>
          )}
          <TextKey
            label={`Remove: ${point.shown}`}
            disabled={resting}
            onClick={() => void changes.remove(point)}
          >
            Remove
          </TextKey>
          {FORGETTABLE.has(point.kind) && <ForgetLine line={point} disabled={resting} inWords />}
        </div>
      </div>
    </li>
  );
}

function Gone({ forgotten, changes }: { forgotten: Removed; changes: Changes }) {
  const offline = useOffline();
  return (
    <li className="memory-line flex justify-between gap-4 text-body text-ink-3">
      <s>{forgotten.point.shown}</s>
      <TextKey disabled={changes.busy || offline} onClick={() => void changes.undo(forgotten)}>
        Undo
      </TextKey>
    </li>
  );
}

/** The words with what is being looked for marked in them. */
export function Found({ text, find }: { text: string; find: string }): ReactNode {
  const words = find.trim().toLowerCase();
  if (!words) return text;
  const parts: ReactNode[] = [];
  const low = text.toLowerCase();
  let from = 0;
  for (let at = low.indexOf(words); at !== -1; at = low.indexOf(words, from)) {
    parts.push(
      <Fragment key={at}>
        {text.slice(from, at)}
        <mark className="memory-found">{text.slice(at, at + words.length)}</mark>
      </Fragment>,
    );
    from = at + words.length;
  }
  return (
    <>
      {parts}
      {text.slice(from)}
    </>
  );
}
