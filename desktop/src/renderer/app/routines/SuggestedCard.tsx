// A routine Atlas suggests, as a card: Add routine its one key in words, with Change it first and
// Not now beside it. Routines shows it, and so can the work area it serves.
import { type FocusEvent, type KeyboardEvent, useId, useRef } from "react";
import type { RoutineSuggestion } from "../../api/routines";
import { useRepZone } from "../../api/settings";
import { Icon, type IconName } from "../../components/icon";
import { SayingBars, useSaid } from "../../components/say";
import { Button } from "../../components/ui/button";
import { ROVING_ROW } from "../../components/use-roving-list";
import { useNow } from "../../lib/use-now";
import { cap } from "../../lib/words";
import { cronRhythm, saidCron } from "./rhythm";
import { RoutineCard } from "./RoutineCard";
import { iconFor, looksOf, MARKS } from "./looks";
import { PAGE_WORDS, wouldRun } from "./routine-words";
import { SuggestionStakes } from "./SuggestionStakes";

const CLOCK_MS = 30_000;

export interface SuggestionMoves {
  busy: string | null;
  add: (s: RoutineSuggestion) => void;
  dismiss: (s: RoutineSuggestion) => void;
  /** Opens it to change first; left out where a page has nowhere to. */
  change?: ((s: RoutineSuggestion) => void) | undefined;
}

/** A routine Atlas suggests, as a card in a list: Routines' own, and a work area's. */
export function SuggestedCard({
  s,
  area,
  moves,
  speaks = false,
  onFocus,
  onBlur,
}: {
  s: RoutineSuggestion;
  /** The work area it serves, as the page showing it knows it. */
  area?: { readonly label: string; readonly icon: IconName } | null | undefined;
  moves: SuggestionMoves;
  /** Its keys can be said as they stand. */
  speaks?: boolean;
  onFocus?: () => void;
  onBlur?: (event: FocusEvent<HTMLElement>) => void;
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
  const now = new Date(useNow(CLOCK_MS));
  const zone = useRepZone();
  const addKey = useRef<HTMLButtonElement>(null);
  const onRowKey = (event: KeyboardEvent<HTMLElement>) => {
    if (event.key !== "Enter" || event.target !== event.currentTarget) return;
    event.preventDefault();
    if (event.repeat) return;
    if (s.draft?.instruction && moves.change) moves.change(s);
    else addKey.current?.focus();
  };
  const looks = looksOf(MARKS[s.id] ?? iconFor(s.name, s.what) ?? area?.icon ?? "repeat");
  const cron = s.draft?.schedule ?? saidCron(s.cadence);
  return (
    <RoutineCard
      id={s.id}
      data-suggestion={s.id}
      article={{
        "aria-labelledby": heading,
        ...ROVING_ROW,
        onKeyDown: onRowKey,
        onFocus,
        onBlur,
      }}
      looks={looks}
      rhythm={cron ? cronRhythm(cron) : null}
      ghost={cron ? { ...looks, id: s.id, name: s.name, cron } : null}
      now={now}
      zone={zone}
      foot={
        waiting.length > 0 ? (
          <SayingBars waiting={waiting} />
        ) : (
          <>
            <Button
              ref={addKey}
              type="button"
              variant="quiet"
              size="sm"
              className="mr-auto"
              disabled={busy}
              aria-busy={busy || undefined}
              aria-label={`${PAGE_WORDS.add}: ${s.name}`}
              onClick={() => moves.add(s)}
            >
              <Icon name="plus" size="s" />
              {PAGE_WORDS.add}
            </Button>
            {s.draft?.instruction && moves.change && (
              <Button
                type="button"
                variant="faint"
                size="icon-sm"
                aria-label={`${PAGE_WORDS.change}: ${s.name}`}
                title={PAGE_WORDS.change}
                onClick={() => moves.change?.(s)}
              >
                <Icon name="pen" size="s" />
              </Button>
            )}
            <Button
              type="button"
              variant="faint"
              size="icon-sm"
              aria-label={`${PAGE_WORDS.notNow}: ${s.name}`}
              title={PAGE_WORDS.notNow}
              disabled={busy}
              onClick={() => moves.dismiss(s)}
            >
              <Icon name="x" size="s" />
            </Button>
          </>
        )
      }
    >
      <h3
        id={heading}
        title={s.name}
        className="m-0 line-clamp-2 text-row leading-[1.3] font-medium"
      >
        {s.name}
      </h3>
      {area && <span className="sr-only">{area.label}</span>}
      <span className="truncate text-meta text-ink-2">
        <span aria-hidden="true">{cap(s.cadence)}</span>
        <span className="sr-only">{wouldRun(s, now, zone)}</span>
      </span>
      <p title={s.evidence} className="m-0 line-clamp-3 text-meta leading-[1.4] text-ink-3">
        {s.evidence}
      </p>
      <SuggestionStakes suggestion={s} />
    </RoutineCard>
  );
}
