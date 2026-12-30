// Atlas's own briefs on Routines, a card each: with its switch, when it runs, what it did last and
// Latest.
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
  MorningBriefCard,
  MorningBriefSwitch,
  MorningBriefTime,
  useBriefAlone,
  useMorningBriefLine,
} from "./MorningBrief";
import { POST_MEETING, PRE_MEETING, PostMeetingWhat, PreMeetingWhen } from "./BriefChanges";
import { CardGroup } from "./CardGroup";
import { type Rhythm, rhythmOf, saidCron, saidRhythm } from "./rhythm";
import { RoutineCard } from "./RoutineCard";
import { Figures, LastRun } from "./RoutineCards";
import { routineLooks } from "./routine-looks";
import { PAGE_WORDS, howOften, waitsOn } from "./routine-words";

export const OWN_MARKS: Readonly<Record<string, IconName>> = {
  [MORNING_BRIEF]: "sun",
  [PRE_MEETING]: "cal",
  [POST_MEETING]: "doc",
};

/** The meeting briefs run by a meeting, not a clock. */
const AROUND: Readonly<Record<string, Rhythm>> = {
  [PRE_MEETING]: { kind: "meeting", side: "before" },
  [POST_MEETING]: { kind: "meeting", side: "after" },
};

/** One that rides another's runs ("with the inbox") keeps that one's week. */
function besideRhythm(r: Routine, rows: readonly Routine[]): Rhythm | null {
  const with_ = /^with the (\w+)$/i.exec(r.cadence.trim())?.[1]?.toLowerCase();
  const lead = with_ && rows.find((one) => one !== r && one.name.toLowerCase().includes(with_));
  return saidRhythm(lead ? lead.cadence : r.cadence);
}

export function AtlasOwn({
  rows,
  known,
  now,
  zone,
  lastOf,
  nextOf,
  onSet,
  onLatest,
  onAhead,
  onConnect,
}: {
  rows: readonly Routine[];
  /** The routines have been read, so a brief that isn't among them stands by itself. */
  known: boolean;
  now: Date;
  zone?: string | null | undefined;
  lastOf: (r: Routine) => string | null;
  nextOf: (r: Routine) => string | null;
  onSet: (r: Routine, on: boolean) => void;
  onLatest: (r: Routine) => void;
  onAhead: (r: Routine) => void;
  onConnect: (r: Routine) => void;
}) {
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
  const alone = useBriefAlone(known && !rows.some((r) => r.id === MORNING_BRIEF));
  if (rows.length === 0 && !alone) return null;
  return (
    <CardGroup name={PAGE_WORDS.own} anchor="atlas-own">
      {waiting.length > 0 && (
        <li className="w-[248px] flex-none list-none">
          <SayingBars waiting={waiting} />
        </li>
      )}
      {alone && <MorningBriefCard now={now} zone={zone} />}
      {rows.map((r) => {
        const morning = r.id === MORNING_BRIEF;
        const last = lastOf(r);
        const next = nextOf(r);
        const line = !r.on
          ? "Off"
          : ((morning ? briefLine : undefined) ?? (last ? cap(last) : "Hasn't run yet"));
        const tool = r.on ? waitsOn(r) : null;
        const looks = routineLooks(r, OWN_MARKS[r.id]);
        const cron = r.on ? null : saidCron(r.cadence);
        const often = howOften(r, zone);
        return (
          <RoutineCard
            key={r.id}
            id={r.id}
            {...(morning ? { "data-ui-anchor": "morning-brief" } : {})}
            looks={looks}
            dim={!r.on}
            rhythm={AROUND[r.id] ?? rhythmOf(r.schedule?.trigger) ?? besideRhythm(r, rows)}
            ghost={cron ? { ...looks, id: r.id, name: r.name, cron } : null}
            now={now}
            zone={zone}
            corner={
              morning ? (
                <MorningBriefSwitch />
              ) : (
                <Switch on={r.on} onFlip={() => onSet(r, !r.on)} label={r.name} />
              )
            }
            foot={
              (morning || (r.on && next) || tool || r.hasRuns) && (
                <>
                  <span className="min-w-0 flex-1 truncate">
                    {morning ? (
                      <MorningBriefTime words={often} />
                    ) : (
                      r.on && next && <>Next {next}</>
                    )}
                  </span>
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
                        variant="ghost"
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
                </>
              )
            }
          >
            <span
              title={r.name}
              className={cn(
                "line-clamp-2 text-row leading-[1.3] font-medium",
                !r.on && "text-ink-3",
              )}
            >
              {r.name}
            </span>
            {!morning && (
              <span className={cn("line-clamp-2 text-meta", r.on ? "text-ink-2" : "text-ink-3")}>
                {often}
              </span>
            )}
            <span className="contents text-meta text-ink-3">
              <LastRun words={line} hidden={!r.on} />
            </span>
            {r.on && r.worth?.length ? (
              <span className="truncate text-meta text-ink-2">
                <span className="sr-only">Put </span>
                <Figures worth={r.worth} /> in play<span className="sr-only"> this month</span>
              </span>
            ) : null}
          </RoutineCard>
        );
      })}
    </CardGroup>
  );
}
