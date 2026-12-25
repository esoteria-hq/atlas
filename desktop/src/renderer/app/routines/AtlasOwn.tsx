// Atlas's own briefs on Routines: each with its switch, when it runs, what it did last and Latest.
import { useId } from "react";
import type { Routine } from "../../api/routines";
import { Icon, type IconName } from "../../components/icon";
import { SayingBars, useSaid } from "../../components/say";
import { Button } from "../../components/ui/button";
import { Switch } from "../../components/ui/switch";
import { ROVING_ROW } from "../../components/use-roving-list";
import { cn } from "../../lib/utils";
import { cap } from "../../lib/words";
import {
  MORNING_BRIEF,
  MorningBriefSwitch,
  MorningBriefTime,
  useMorningBriefLine,
} from "./MorningBrief";
import { POST_MEETING, PRE_MEETING, PostMeetingWhat, PreMeetingWhen } from "./BriefChanges";
import { PAGE_WORDS, howOften, waitsOn } from "./routine-words";

const MARKS: Readonly<Record<string, IconName>> = {
  [MORNING_BRIEF]: "sun",
  [PRE_MEETING]: "cal",
  [POST_MEETING]: "doc",
};

export function AtlasOwn({
  rows,
  zone,
  lastOf,
  onSet,
  onLatest,
  onAhead,
  onConnect,
}: {
  rows: readonly Routine[];
  zone?: string | null | undefined;
  lastOf: (r: Routine) => string | null;
  onSet: (r: Routine, on: boolean) => void;
  onLatest: (r: Routine) => void;
  onAhead: (r: Routine) => void;
  onConnect: (r: Routine) => void;
}) {
  const heading = useId();
  const briefLine = useMorningBriefLine();
  const waiting = useSaid(
    rows.map((r) => {
      const turn = r.on ? "off" : "on";
      return {
        words: `Turn ${turn} the ${r.name.toLowerCase()}`,
        run: () => onSet(r, !r.on),
        effect: "changes" as const,
        doing: `Turning ${turn} the ${r.name.toLowerCase()}`,
      };
    }),
  );
  if (rows.length === 0) return null;
  return (
    <section
      aria-labelledby={heading}
      data-ui-anchor="atlas-own"
      className="flex flex-col rounded-sheet bg-paper-2 px-sheet pt-4 pb-1.5 shadow-(--shadow-card)"
    >
      <div className="flex flex-col gap-0.5 pb-1.5">
        <h2 id={heading} className="m-0 text-row font-medium">
          {PAGE_WORDS.own}
        </h2>
        <span className="text-meta text-ink-3">{PAGE_WORDS.ownAbout}</span>
      </div>
      {waiting.length > 0 ? (
        <div className="border-t border-hair-2 py-3">
          <SayingBars waiting={waiting} />
        </div>
      ) : (
        <ul className="m-0 list-none p-0">
          {rows.map((r) => {
            const morning = r.id === MORNING_BRIEF;
            const last = lastOf(r);
            const line = !r.on
              ? "Off"
              : ((morning ? briefLine : undefined) ?? (last ? cap(last) : "Hasn't run yet"));
            const tool = r.on ? waitsOn(r) : null;
            return (
              <li
                key={r.id}
                className="flex flex-col gap-1.5 border-t border-hair-2 py-3.5"
                {...(morning ? { "data-ui-anchor": "morning-brief" } : {})}
              >
                <div className="flex items-center gap-2.5">
                  <Icon
                    name={r.display?.icon ?? MARKS[r.id] ?? "repeat"}
                    size="s"
                    className="flex-none text-ink-2"
                  />
                  <span
                    className={cn("min-w-0 flex-1 text-body font-medium", !r.on && "text-ink-3")}
                  >
                    {r.name}
                  </span>
                  {morning ? (
                    <MorningBriefSwitch />
                  ) : (
                    <Switch on={r.on} onFlip={() => onSet(r, !r.on)} label={r.name} />
                  )}
                </div>
                <div className="flex flex-col gap-0.5 text-meta">
                  <span className="text-ink-3">{howOften(r, zone)}</span>
                  <span className="text-ink-2">{line}</span>
                  <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                    {morning && <MorningBriefTime />}
                    {r.id === PRE_MEETING && <PreMeetingWhen />}
                    {r.id === POST_MEETING && <PostMeetingWhat />}
                    {tool ? (
                      <Button
                        type="button"
                        size="sm"
                        {...ROVING_ROW}
                        aria-label={`Connect ${tool} for the ${r.name.toLowerCase()}`}
                        onClick={() => onConnect(r)}
                      >
                        <Icon name="plug" size="xs" />
                        Connect
                      </Button>
                    ) : (
                      r.hasRuns && (
                        <Button
                          type="button"
                          variant="quiet"
                          size="sm"
                          {...ROVING_ROW}
                          aria-label={`${PAGE_WORDS.latest}: ${r.name}`}
                          onClick={() => onLatest(r)}
                          onPointerEnter={() => onAhead(r)}
                          onFocus={() => onAhead(r)}
                        >
                          {PAGE_WORDS.latest}
                        </Button>
                      )
                    )}
                  </div>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
