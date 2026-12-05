// `Atlas noticed` (FIX-SPEC-AREAS 4.4, A-R7, A-R8): what the engine saw in this user's own work and
// offers to do on a schedule. Two tiles at most, in the engine's order; the rest wait their turn.
// No count, no badge. A tile is one button (FIX-SPEC-VISUAL section 3; DESIGN-ROUND-START-TILES 2.5):
// the faces of the people the finding names lead it, two at most, else its sentence starts at its
// left edge; then the engine's evidence sentence, then at rest one line: the repeat glyph at 13 px
// in the third ink and the cadence, and its money when the engine sends a figure. The engine's
// `what` is the opened card's (and the tile's description). No mark leads it: the shelf's own glyph
// on every tile would only repeat its name. Raised only raises it. Pressed, it opens in place as the opening's card (R212), 760 px wide, directly
// under the label, the tile not drawn while it is open: the sentence once as the heading, `Not now`
// and `Add routine` (the black key). `Not now` retires it at once, before the engine answers.
// The words are all the engine's: the desktop writes no suggestion (A-R8).
// `Tune` is drawn once what the user asked the area to bring them is read (`useAreaBrief`): with
// nothing noticed, the label and `Tune` alone, so the user can still say what to bring here.
import { useStore } from "@nanostores/react";
import { useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useEffect, useRef, useState } from "react";
import type { RoutineSuggestion } from "../../api/routines";
import { CardFoot, CardFrame, CardHeading, CardMainKey } from "../../components/card-frame";
import { Icon } from "../../components/icon";
import { OpenLayer } from "../../components/open-layer";
import { SectionLabel } from "../../components/page";
import { Button } from "../../components/ui/button";
import { ROVING_ROW } from "../../components/use-roving-list";
import { nextFrame } from "../../lib/timers";
import { useTileLit } from "../../lib/keyboard-focus";
import { cn } from "../../lib/utils";
import { useKeysWait } from "../../store/reach";
import { $target, dropRow, pickRow } from "../../store/voice";
import { CategoryTag } from "../approvals";
import { initials } from "../rolodex";
import { suggestionMoney, useSuggestionMoves } from "../routines";
import { bringOpenedIntoView } from "../shell/open-in-view";
import { addedRecord, noteAdded } from "./added-here";
import type { Area } from "./areas";
import { asSentence } from "./next-moves";
import { COVER_AT_REST, GRID } from "./StartGallery";
import { MOST_SUBJECT_FACES } from "./starter-subject";
import { ADD_ROUTINE, NOT_NOW, SECTION, TUNE } from "./work-words";

/** The most noticed tiles drawn at once (A-R7). */
export const MOST_NOTICED = 2;
/** A noticed card is the width it is on Needs you (A-R2). */
export const CARD_WIDTH = "max-w-[760px]";

/** The people the engine's evidence names (areas ask 3, V28), read defensively: up to three. */
export function subjectsOf(opening: object): string[] {
  const subjects: unknown = Reflect.get(opening, "subjects");
  if (!Array.isArray(subjects)) return [];
  return subjects
    .map((one: unknown) =>
      one && typeof one === "object" ? (Reflect.get(one, "name") as unknown) : null,
    )
    .filter((name): name is string => typeof name === "string" && name.length > 0)
    .slice(0, 3);
}

/** The steering sentence the user gives an area: its standing check (`useAreaBrief`). */
export interface AreaBrief {
  text: string;
  save: (text: string) => void;
}

export function Noticed({
  area,
  openings,
  columns,
  brief = null,
}: {
  area: Area;
  /** The area's openings in the engine's order (`nextFor`'s opening, then waiting). */
  openings: readonly RoutineSuggestion[];
  /** How many tiles fit a row of the page's grid. */
  columns: number;
  brief?: AreaBrief | null;
}) {
  const [settled, setSettled] = useState<readonly string[]>([]);
  const [open, setOpen] = useState<string | null>(null);
  const [tuning, setTuning] = useState(false);
  const shown = openings.filter((one) => !settled.includes(one.id)).slice(0, MOST_NOTICED);
  // With no evidence and no Tune the shelf is not drawn, and nothing fills in for it (A-R7).
  if (!shown.length && !brief) return null;
  const opened = shown.find((one) => one.id === open) ?? null;
  // Two columns where four or more fit; else the whole row, one over the other.
  const span = columns >= 4 ? "col-span-2" : "col-span-full";
  return (
    <section aria-label={SECTION.noticed} data-noticed="" className="flex flex-col gap-3">
      {/* Tune sits beside the heading, not in it, so the section is named by its label alone. */}
      <div className={cn("flex items-center justify-between gap-2", CARD_WIDTH)}>
        <SectionLabel as="h2">{SECTION.noticed}</SectionLabel>
        {brief && (
          <Button
            type="button"
            variant="ghost"
            size="sm"
            aria-expanded={tuning}
            onClick={() => setTuning((was) => !was)}
          >
            {TUNE.key}
          </Button>
        )}
      </div>
      {tuning && brief && <TuneCard brief={brief} onClose={() => setTuning(false)} />}
      {opened && (
        <OpeningCard
          key={opened.id}
          area={area}
          opening={opened}
          onClose={() => {
            setOpen(null);
            nextFrame(() =>
              document
                .querySelector<HTMLElement>(`main [data-noticed-tile="${CSS.escape(opened.id)}"]`)
                ?.focus({ preventScroll: true }),
            );
          }}
          onSettled={() => {
            setOpen(null);
            setSettled((was) => [...was, opened.id]);
          }}
        />
      )}
      {shown.length > 0 && (
        <ul className={GRID}>
          {shown
            .filter((one) => one.id !== open)
            .map((one) => (
              <NoticedTile
                key={one.id}
                area={area}
                opening={one}
                span={span}
                onOpen={() => setOpen(one.id)}
              />
            ))}
        </ul>
      )}
    </section>
  );
}

function NoticedTile({
  area,
  opening,
  span,
  onOpen,
}: {
  area: Area;
  opening: RoutineSuggestion;
  span: string;
  onOpen: () => void;
}) {
  // One tile lit in the window (8.3 H14): keyboard-led, the one holding focus; else the one under
  // the pointer.
  const { lit: raised, on } = useTileLit();
  const faces = subjectsOf(opening);
  return (
    <li className={cn("flex min-w-0 flex-col gap-1", span)}>
      <button
        type="button"
        data-raw="tile"
        {...ROVING_ROW}
        data-noticed-tile={opening.id}
        data-tile-cell=""
        aria-label={opening.evidence}
        aria-description={`${opening.what} ${area.inWords}`}
        onClick={onOpen}
        {...on}
        className={cn(
          // 96 px tall (A-R69); what leads it is its people, or nothing (2.5).
          "flex h-[96px] w-full items-start gap-3 rounded-[10px] bg-paper-2 p-4 text-left outline-offset-2",
          raised ? "raise" : COVER_AT_REST,
        )}
      >
        {faces.length > 0 && (
          // Two at most, side by side, as a start shows them (M-15).
          <span data-noticed-faces="" className="flex flex-none gap-1">
            {faces.slice(0, MOST_SUBJECT_FACES).map((name) => (
              <span
                key={name}
                aria-hidden="true"
                data-face=""
                className="grid size-6 flex-none place-items-center rounded-full bg-paper text-label font-medium text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
              >
                {initials(name)}
              </span>
            ))}
          </span>
        )}
        <span className="flex min-w-0 flex-1 flex-col gap-0.5">
          <span
            data-noticed-sentence=""
            className="line-clamp-2 text-title font-medium text-ink [overflow-wrap:anywhere] [text-wrap:balance]"
          >
            {opening.evidence}
          </span>
          {/* Its second line at rest: the repeat glyph and the cadence, as the build rated 10 drew
              it; the engine's `what` is the opened card's first line (7.5, ruling 2). */}
          <span className="flex min-w-0 items-center gap-2 text-faint text-ink-3">
            <span
              data-noticed-cadence=""
              className="flex min-w-0 flex-1 items-center gap-1 text-ink-3"
            >
              <Icon name="repeat" size="xs" className="flex-none" />
              <span className="min-w-0 truncate">{opening.cadence}</span>
            </span>
            <CategoryTag figureOnly financial={suggestionMoney(opening)} />
          </span>
        </span>
      </button>
    </li>
  );
}

/** The opening opened in place: the lit card with `Not now` and `Add routine` (R161, R212). */
function OpeningCard({
  area,
  opening,
  onClose,
  onSettled,
}: {
  area: Area;
  opening: RoutineSuggestion;
  onClose: () => void;
  onSettled: () => void;
}) {
  const key = `opening:${opening.id}`;
  const lit = useStore($target) === key;
  const moves = useSuggestionMoves();
  const queries = useQueryClient();
  const waits = useKeysWait();
  const place = useRef<HTMLDivElement>(null);
  useEffect(() => {
    pickRow(key);
    bringOpenedIntoView(() =>
      document.querySelector<HTMLElement>(`main [data-card="${CSS.escape(key)}"]`),
    );
    // Opened by the user's own act, the card takes focus, so the keyboard has a place in it; Tab
    // goes on to its keys, Escape returns focus to the tile.
    place.current?.focus({ preventScroll: true });
    return () => dropRow(key);
  }, [key]);
  const settle = (act: (s: RoutineSuggestion) => void) => {
    act(opening);
    onSettled();
  };
  /** A-R29: the routine added from this area is recorded at the press, for its `Routines` shelf. */
  const add = () => {
    noteAdded(queries, addedRecord(area.id, opening));
    settle(moves.add);
  };
  return (
    <div className={cn("my-2", CARD_WIDTH)}>
      <OpenLayer onClose={onClose}>
        <div
          ref={place}
          tabIndex={-1}
          data-opening-card=""
          className="animate-open outline-none motion-reduce:animate-none"
        >
          <CardFrame id={key} label={opening.evidence} lit={lit}>
            <CardHeading>{opening.evidence}</CardHeading>
            <p className="m-0 text-meta text-ink-2">
              {asSentence(opening.what)} {asSentence(opening.cadence)}
            </p>
            <CardFoot
              lit={lit}
              card={key}
              say={[
                {
                  words: ADD_ROUTINE,
                  run: add,
                  effect: "changes",
                  doing: "Adding the routine",
                },
              ]}
            >
              <Button
                size="sm"
                variant="ghost"
                disabled={waits || moves.busy === opening.id}
                onClick={() => settle(moves.dismiss)}
              >
                {NOT_NOW}
              </Button>
              <CardMainKey disabled={moves.busy === opening.id} onClick={add}>
                {ADD_ROUTINE}
              </CardMainKey>
            </CardFoot>
          </CardFrame>
        </div>
      </OpenLayer>
    </div>
  );
}

/** `Tune`'s card: one field holding the user's sentence, `Cancel` and `Save` (the black key). */
export function TuneCard({ brief, onClose }: { brief: AreaBrief; onClose: () => void }) {
  const [text, setText] = useState(brief.text);
  const save = (event: FormEvent) => {
    event.preventDefault();
    brief.save(text.trim());
    onClose();
  };
  return (
    <div className={cn("my-2", CARD_WIDTH)} data-tune-card="">
      <OpenLayer onClose={onClose}>
        <CardFrame id="tune" label={TUNE.heading} lit={false}>
          <CardHeading>{TUNE.heading}</CardHeading>
          <form onSubmit={save} className="flex flex-col gap-3">
            <input
              aria-label={TUNE.placeholder}
              placeholder={TUNE.placeholder}
              value={text}
              maxLength={300}
              onChange={(event) => setText(event.target.value)}
              className="w-full rounded-[6px] bg-paper px-3 py-2 text-body text-ink outline-none placeholder:text-ink-3"
            />
            <div className="flex justify-end gap-2">
              <Button type="button" size="sm" variant="ghost" onClick={onClose}>
                {TUNE.cancel}
              </Button>
              <CardMainKey type="submit">{TUNE.save}</CardMainKey>
            </div>
          </form>
        </CardFrame>
      </OpenLayer>
    </div>
  );
}
