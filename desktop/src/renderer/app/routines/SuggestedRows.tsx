// Suggested for you on Routines (the approved design, 2026-12-06): each routine Atlas suggests is a
// row saying what Atlas found, the people it names, its area and when it would run, with Add
// routine, Change it first and Not now in place; no card opens and none is lit. Return on a row
// opens it as Change it first does, which saves nothing until the user says Create; a row with no
// words to change puts the keyboard on Add routine instead. "Add it" and "Not
// now" said act on the suggestion the user is in (the one row when there is one), after the
// 5-second Undo every spoken change waits out, shown in the row's keys' place.
import { type FocusEvent, type KeyboardEvent, useId, useRef, useState } from "react";
import { type RoutineSuggestion, useRoutinesZone } from "../../api/routines";
import { Icon } from "../../components/icon";
import { Section } from "../../components/page";
import { SayingBars, useSaid } from "../../components/say";
import { Button } from "../../components/ui/button";
import { ROVING_ROW } from "../../components/use-roving-list";
import { useNow } from "../../lib/use-now";
import { areaById } from "../work";
import { AreaTag } from "./RoutineRows";
import { PAGE_WORDS, wouldRun } from "./routine-words";
import { SuggestionStakes } from "./SuggestionStakes";

const CLOCK_MS = 30_000;

export interface SuggestionMoves {
  /** The suggestion a press is on its way for. */
  busy: string | null;
  add: (s: RoutineSuggestion) => void;
  dismiss: (s: RoutineSuggestion) => void;
  /** Opens New routine on its words and schedule, to change before it is added. */
  change: (s: RoutineSuggestion) => void;
}

export function Suggested({
  list,
  moves,
}: {
  list: readonly RoutineSuggestion[];
  moves: SuggestionMoves;
}) {
  // The row focus is in, kept while the window itself loses focus (to Compose, say), so what is
  // said there still means this row.
  const [inRow, setInRow] = useState<string | null>(null);
  if (list.length === 0) return null;
  const spoken = list.length === 1 ? list[0]?.id : inRow;
  return (
    <Section
      label={PAGE_WORDS.suggested}
      anchor="suggested"
      right={<span className="text-meta text-ink-3">{list.length}</span>}
    >
      <ul className="m-0 list-none rounded-sheet bg-paper-2 p-0 shadow-(--shadow-card)">
        {list.map((s) => (
          <SuggestionRow
            key={s.id}
            s={s}
            moves={moves}
            speaks={spoken === s.id}
            onFocus={() => setInRow(s.id)}
            onBlur={(event) => {
              const to = event.relatedTarget;
              if (to instanceof Node && !event.currentTarget.contains(to))
                setInRow((was) => (was === s.id ? null : was));
            }}
          />
        ))}
      </ul>
    </Section>
  );
}

function SuggestionRow({
  s,
  moves,
  speaks,
  onFocus,
  onBlur,
}: {
  s: RoutineSuggestion;
  moves: SuggestionMoves;
  /** "Add it" and "Not now" said mean this one. */
  speaks: boolean;
  onFocus: () => void;
  onBlur: (event: FocusEvent<HTMLElement>) => void;
}) {
  const heading = useId();
  const busy = moves.busy === s.id;
  const waiting = useSaid(
    speaks
      ? [
          { words: "Add it", run: () => moves.add(s), doing: "Adding the routine" },
          { words: PAGE_WORDS.notNow, run: () => moves.dismiss(s), doing: "Setting it aside" },
        ]
      : [],
  );
  const area = s.area ? areaById(s.area) : null;
  const now = new Date(useNow(CLOCK_MS));
  const zone = useRoutinesZone();
  const addKey = useRef<HTMLButtonElement>(null);
  const onRowKey = (event: KeyboardEvent<HTMLElement>) => {
    if (event.key !== "Enter" || event.target !== event.currentTarget) return;
    event.preventDefault();
    if (event.repeat) return;
    if (s.instruction) moves.change(s);
    else addKey.current?.focus();
  };
  return (
    <li
      data-suggestion={s.id}
      className="border-t border-hair-2 first:border-t-0"
      onFocus={onFocus}
      onBlur={onBlur}
    >
      <article
        aria-labelledby={heading}
        {...ROVING_ROW}
        onKeyDown={onRowKey}
        className="flex items-start gap-3.5 px-sheet py-4 outline-none focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ink"
      >
        <span className="grid size-[34px] flex-none place-items-center rounded-[10px] bg-paper-3 text-ink-2">
          <Icon name={area?.icon ?? "repeat"} size="s" />
        </span>
        <div className="flex min-w-0 flex-1 flex-col gap-1.5">
          <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1.5">
            <h3 id={heading} className="m-0 text-row font-medium">
              {s.name}
            </h3>
            <AreaTag area={s.area} />
          </div>
          <p className="m-0 text-body text-ink-2">{s.evidence}</p>
          <div className="flex flex-wrap items-center gap-x-3.5 gap-y-2">
            <SuggestionStakes suggestion={s} />
            <span className="text-meta text-ink-3">{wouldRun(s, now, zone)}</span>
          </div>
          {waiting.length > 0 ? (
            <SayingBars waiting={waiting} />
          ) : (
            <div className="mt-1.5 flex flex-wrap gap-1.5">
              <Button
                ref={addKey}
                type="button"
                variant="primary"
                size="sm"
                disabled={busy}
                aria-busy={busy || undefined}
                onClick={() => moves.add(s)}
              >
                <Icon name="plus" size="s" />
                {PAGE_WORDS.add}
              </Button>
              {s.instruction && (
                <Button type="button" variant="soft" size="sm" onClick={() => moves.change(s)}>
                  {PAGE_WORDS.change}
                </Button>
              )}
              <Button
                type="button"
                variant="ghost"
                size="sm"
                disabled={busy}
                onClick={() => moves.dismiss(s)}
              >
                {PAGE_WORDS.notNow}
              </Button>
            </div>
          )}
        </div>
      </article>
    </li>
  );
}
