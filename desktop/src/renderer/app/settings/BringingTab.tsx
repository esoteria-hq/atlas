// Settings › What Atlas brings you: the user's one place for what Atlas brings them unasked.
import { type FormEvent, useState } from "react";
import type {
  BringingLesson,
  BringingPage,
  LessonChange,
  StandingCheck,
} from "../../../contract/generated";
import {
  type BringingLevel,
  useBringingChange,
  useBringingSettings,
  type WritingHours,
} from "../../api/bringing";
import { Icon } from "../../components/icon";
import { Switch } from "../../components/ui/switch";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { useOffline } from "../../store/reach";
import { areaLabel } from "../work";
import { EventFilterGroup, WebhooksGroup } from "./BringingRouting";
import { SettingsFrame } from "./SettingsPage";
import {
  Group,
  NOTE,
  NotReady,
  notSaved,
  OffNote,
  Row,
  ROWS,
  useOneChange,
  VALUE,
} from "./settings-parts";

const FIELD =
  "h-8 min-w-0 rounded-[10px] bg-paper-3 px-3 text-meta text-ink tabular-nums outline-none placeholder:text-ink-3 focus-visible:outline-2 focus-visible:outline-ink disabled:opacity-60";

export const LEVELS: readonly (readonly [level: BringingLevel, name: string, line: string])[] = [
  ["quiet", "Quiet", "Only what clearly needs you. The rest arrives quietly or not at all."],
  ["balanced", "Balanced", "What Atlas judges worth your time."],
  ["eager", "Eager", "Anything that might help, even when it's a long shot."],
];

const SECTIONS: Readonly<Record<BringingLesson["section"], string>> = {
  bring_less: "Bring less or quietly",
  keep_bringing: "Keep bringing",
  how_to_bring: "How to bring it",
};

export const NOTHING_NOTICED =
  "Atlas hasn't noticed anything yet. It looks once a week at what you do with its cards.";

type Change = ReturnType<typeof useBringingChange>;

function useOneBringingChange() {
  const change = useBringingChange();
  const { one, locked } = useOneChange();
  const run: Change = async (method, params) => {
    const done = await one(change(method, params));
    if (!done.ok) {
      toast(notSaved(done.error, { refusals: true }));
      throw done.error;
    }
  };
  return { run, locked };
}

export function BringingTab() {
  const read = useBringingSettings();
  const offline = useOffline();
  const page = read.data;
  return (
    <SettingsFrame tab="bringing">
      {!page ? (
        <NotReady failed={read.isError} onRetry={() => void read.refetch()} />
      ) : (
        <BringingGroups page={page} />
      )}
      {offline && page && <OffNote waits="Changing what Atlas brings you waits" />}
    </SettingsFrame>
  );
}

function BringingGroups({ page }: { page: BringingPage }) {
  const { run, locked } = useOneBringingChange();
  const tried = (made: Promise<void>) => void attempt(made);
  return (
    <>
      <Group anchor="bringing-level" title="How much Atlas brings">
        <LevelChoice
          level={page.level}
          locked={locked}
          onChoose={(level) => tried(run("bringing.set_level", { level }))}
        />
      </Group>
      <Group
        title="Dollar estimates"
        sub="Extra background research that tags cards with Grow and Save amounts. Off by default on your own AI key or plan."
      >
        <ul className={ROWS}>
          <Row title="Estimate dollar impact on cards">
            <Switch
              on={page.card_valuation ?? true}
              label="Estimate dollar impact on cards"
              disabled={locked}
              onFlip={() =>
                tried(
                  run("bringing.set_card_valuation", { enabled: !(page.card_valuation ?? true) }),
                )
              }
            />
          </Row>
        </ul>
      </Group>
      <Group
        title="Automated alerts"
        sub="Let automated CI failures, monitoring errors and security alerts wake Atlas without a standing check."
      >
        <ul className={ROWS}>
          <Row title="Wake on automated problem alerts">
            <Switch
              on={page.automated_alerts ?? false}
              label="Wake on automated problem alerts"
              disabled={locked}
              onFlip={() =>
                tried(
                  run("bringing.set_automated_alerts", {
                    enabled: !(page.automated_alerts ?? false),
                  }),
                )
              }
            />
          </Row>
        </ul>
      </Group>
      <Group anchor="bringing-writing-first" title="When Atlas may write to you">
        <WritingFirstRows
          key={JSON.stringify([
            page.hours,
            page.notifications_a_day,
            page.default_notifications_a_day,
          ])}
          page={page}
          locked={locked}
          run={run}
        />
      </Group>
      <Group
        anchor="bringing-checks"
        title="What Atlas watches for you"
        sub="Atlas looks for each one every hour"
      >
        <StandingChecks checks={page.standing_checks} locked={locked} run={run} />
      </Group>
      <Group anchor="bringing-preferences" title="What you told Atlas">
        <Preferences preferences={page.preferences} />
      </Group>
      <Group anchor="bringing-lessons" title="What Atlas noticed">
        <Lessons lessons={page.lessons} locked={locked} run={run} />
      </Group>
      <Group anchor="bringing-week" title="This week">
        <ThisWeek page={page} locked={locked} run={run} />
      </Group>
      <EventFilterGroup decision={page.decision} locked={locked} run={run} />
      <WebhooksGroup webhooks={page.webhooks} locked={locked} run={run} />
    </>
  );
}

function LevelChoice({
  level,
  locked,
  onChoose,
}: {
  level: BringingLevel;
  locked: boolean;
  onChoose: (level: BringingLevel) => void;
}) {
  return (
    <ul role="radiogroup" aria-label="How much Atlas brings" className={ROWS}>
      {LEVELS.map(([value, name, line]) => (
        <li key={value}>
          <button
            type="button"
            role="radio"
            aria-checked={level === value}
            disabled={locked}
            onClick={() => level !== value && onChoose(value)}
            className="flex min-h-[52px] w-full items-center gap-4 px-5 py-3 text-left disabled:opacity-60"
          >
            <span className="flex min-w-[180px] flex-1 flex-col gap-0.5">
              <b className="text-body font-medium text-ink">{name}</b>
              <span className="text-faint text-ink-3">{line}</span>
            </span>
            {level === value && <Icon name="check" size="s" />}
          </button>
        </li>
      ))}
    </ul>
  );
}

const timeOf = (hours: WritingHours | null, end: "start" | "end") => hours?.[end] ?? "";

function WritingFirstRows({
  page,
  locked,
  run,
}: {
  page: BringingPage;
  locked: boolean;
  run: Change;
}) {
  const [start, setStart] = useState(timeOf(page.hours, "start"));
  const [end, setEnd] = useState(timeOf(page.hours, "end"));
  const theirs = page.notifications_a_day;
  const [number, setNumber] = useState(String(theirs ?? page.default_notifications_a_day));
  const save = (hours: WritingHours | null, count: number | null) =>
    void attempt(run("bringing.set_writing_first", { hours, notifications_a_day: count }));
  const hoursChanged = start !== timeOf(page.hours, "start") || end !== timeOf(page.hours, "end");
  const count = Number(number);
  const countChanged = number !== "" && count !== (theirs ?? page.default_notifications_a_day);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    save(
      start && end ? { start, end } : page.hours,
      countChanged && Number.isInteger(count) ? count : theirs,
    );
  };
  return (
    <form onSubmit={submit} className="flex flex-col gap-2">
      <ul className={ROWS}>
        <Row
          anchor="writing-hours"
          title="Hours"
          sub="Outside them, Atlas's notifications wait until they open. Its work still runs."
        >
          <input
            type="time"
            aria-label="From"
            value={start}
            disabled={locked}
            onChange={(event) => setStart(event.target.value)}
            className={cn(FIELD, "w-[7.5rem]")}
          />
          <span className={VALUE}>to</span>
          <input
            type="time"
            aria-label="Until"
            value={end}
            disabled={locked}
            onChange={(event) => setEnd(event.target.value)}
            className={cn(FIELD, "w-[7.5rem]")}
          />
          {page.hours ? (
            <Button
              size="sm"
              variant="quiet"
              type="button"
              disabled={locked}
              onClick={() => save(null, theirs)}
            >
              Any hour
            </Button>
          ) : (
            !hoursChanged && <span className={VALUE}>No hours set</span>
          )}
        </Row>
        <Row
          anchor="writing-number"
          title="Notifications a day"
          sub={
            theirs === null
              ? "Atlas's default for your level. Past it, cards arrive quietly."
              : "Your number. Past it, cards arrive quietly."
          }
        >
          <input
            type="number"
            min={0}
            max={100}
            aria-label="Notifications a day"
            value={number}
            disabled={locked}
            onChange={(event) => setNumber(event.target.value)}
            className={cn(FIELD, "w-[4.5rem]")}
          />
          {theirs !== null && (
            <Button
              size="sm"
              variant="quiet"
              type="button"
              disabled={locked}
              onClick={() => save(page.hours, null)}
            >
              Use the default
            </Button>
          )}
        </Row>
      </ul>
      {(hoursChanged || countChanged) && (
        <span className="flex justify-end">
          <Button
            size="sm"
            variant="primary"
            type="submit"
            disabled={locked || (hoursChanged && !(start && end))}
          >
            Save
          </Button>
        </span>
      )}
    </form>
  );
}

function StandingChecks({
  checks,
  locked,
  run,
}: {
  checks: readonly StandingCheck[];
  locked: boolean;
  run: Change;
}) {
  const [words, setWords] = useState("");
  const add = async (event: FormEvent) => {
    event.preventDefault();
    const check = words.trim();
    if (!check) return;
    const added = await attempt(run("bringing.add_check", { check }));
    if (added.ok) setWords("");
  };
  return (
    <>
      {checks.length === 0 ? (
        <p className={NOTE}>Nothing yet.</p>
      ) : (
        <ul aria-label="What Atlas watches for you" className={ROWS}>
          {checks.map(({ check, area }) => {
            // An area's check is what the user asked its page's Tune to bring them.
            const where = area ? areaLabel(area) : undefined;
            return (
              <Row key={`${area ?? ""}:${check}`} title={check} sub={where}>
                <Button
                  size="sm"
                  variant="quiet"
                  aria-label={where ? `Remove ${check}, in ${where}` : `Remove ${check}`}
                  disabled={locked}
                  onClick={() =>
                    void attempt(run("bringing.remove_check", area ? { check, area } : { check }))
                  }
                >
                  Remove
                </Button>
              </Row>
            );
          })}
        </ul>
      )}
      <form onSubmit={(event) => void add(event)} className="flex flex-wrap items-center gap-2.5">
        <input
          aria-label="Something to watch for"
          placeholder="e.g. Watch for any charge over $100"
          value={words}
          maxLength={300}
          disabled={locked}
          onChange={(event) => setWords(event.target.value)}
          className={cn(FIELD, "flex-1")}
        />
        <Button size="sm" variant="primary" type="submit" disabled={locked || !words.trim()}>
          Add
        </Button>
      </form>
    </>
  );
}

function Preferences({ preferences }: { preferences: readonly string[] | null }) {
  const navigator = useNavigator();
  return (
    <>
      {preferences === null ? (
        <p className={NOTE}>Atlas can't read what you told it right now.</p>
      ) : preferences.length === 0 ? (
        <p className={NOTE}>You haven't told Atlas what to bring or skip yet.</p>
      ) : (
        <ul aria-label="What you told Atlas" className={ROWS}>
          {preferences.map((line) => (
            <Row key={line} title={line} />
          ))}
        </ul>
      )}
      <p className={NOTE}>
        What you tell Atlas always comes before what it noticed.{" "}
        <Button variant="link" onClick={() => navigator.go("memory")}>
          Change in What Atlas knows
        </Button>
      </p>
    </>
  );
}

function Lessons({
  lessons,
  locked,
  run,
}: {
  lessons: readonly BringingLesson[] | null;
  locked: boolean;
  run: Change;
}) {
  const [correcting, setCorrecting] = useState<string | null>(null);
  if (lessons === null) return <p className={NOTE}>Atlas can't read what it noticed right now.</p>;
  if (lessons.length === 0) return <p className={NOTE}>{NOTHING_NOTICED}</p>;
  return (
    <ul aria-label="What Atlas noticed" className={ROWS}>
      {lessons.map((lesson) =>
        correcting === lesson.words ? (
          <li key={lesson.words} className="px-5 py-3">
            <Correcting
              lesson={lesson}
              locked={locked}
              onDone={() => setCorrecting(null)}
              run={run}
            />
          </li>
        ) : (
          <Row
            key={lesson.words}
            title={lesson.shown}
            sub={`${SECTIONS[lesson.section]} (${lesson.record}${lesson.worded_by_user ? "; worded by you" : ""})`}
          >
            <Button
              size="sm"
              variant="quiet"
              aria-label={`Correct ${lesson.shown}`}
              disabled={locked}
              onClick={() => setCorrecting(lesson.words)}
            >
              Correct
            </Button>
            <Button
              size="sm"
              variant="quiet"
              aria-label={`Remove ${lesson.shown}`}
              disabled={locked}
              onClick={() => void attempt(run("bringing.remove_lesson", { line: lesson.words }))}
            >
              Remove
            </Button>
          </Row>
        ),
      )}
    </ul>
  );
}

function Correcting({
  lesson,
  locked,
  onDone,
  run,
}: {
  lesson: BringingLesson;
  locked: boolean;
  onDone: () => void;
  run: Change;
}) {
  const [words, setWords] = useState(lesson.shown);
  const save = async (event: FormEvent) => {
    event.preventDefault();
    const said = words.trim();
    if (!said || said === lesson.shown) return onDone();
    const saved = await attempt(
      run("bringing.correct_lesson", { line: lesson.words, words: said }),
    );
    if (saved.ok) onDone();
  };
  return (
    <form onSubmit={(event) => void save(event)} className="flex flex-wrap items-center gap-2">
      <input
        aria-label="What Atlas noticed, in your words"
        value={words}
        maxLength={200}
        disabled={locked}
        autoFocus
        onChange={(event) => setWords(event.target.value)}
        className={cn(FIELD, "flex-1")}
      />
      <Button size="sm" variant="primary" type="submit" disabled={locked || !words.trim()}>
        Save
      </Button>
      <Button size="sm" variant="ghost" type="button" onClick={onDone}>
        Cancel
      </Button>
    </form>
  );
}

const counted = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

export function weekSentence({ brought, seen, acted_on, dismissed }: BringingPage["week"]) {
  if (brought === 0) return "Atlas brought you no cards of its own this week.";
  const left = dismissed ? `, and dismissed ${dismissed}` : "";
  return `Atlas brought ${counted(brought, "card", "cards")}; you saw ${seen} and acted on ${acted_on}${left}.`;
}

function changeWords({ op, by }: LessonChange): string {
  const who = by === "review" ? "Atlas" : by === "chat" ? "You, in chat" : "You";
  switch (op) {
    case "add":
      return `${who === "Atlas" ? "Atlas noticed this" : `${who} added this`}`;
    case "update":
      return `${who} reworded this`;
    case "remove":
      return `${who} removed this`;
    case "undo":
      return `${who} undid a change`;
    default: {
      const _exhaustive: never = op;
      return _exhaustive;
    }
  }
}

const dayOf = (at: number) =>
  new Date(at * 1000).toLocaleDateString("en-US", { month: "short", day: "numeric" });

function ThisWeek({ page, locked, run }: { page: BringingPage; locked: boolean; run: Change }) {
  return (
    <>
      <p className="m-0 px-1 text-body text-ink-2">{weekSentence(page.week)}</p>
      {page.changes.length === 0 ? (
        <p className={NOTE}>Nothing Atlas noticed changed this week.</p>
      ) : (
        <ul aria-label="Changes this week" className={ROWS}>
          {page.changes.map((change) => (
            <Row
              key={change.id}
              title={change.shown}
              sub={`${changeWords(change)}, ${dayOf(change.at)}${change.was_shown ? `. It said: ${change.was_shown}` : ""}`}
            >
              {change.undoable && (
                <Button
                  size="sm"
                  variant="quiet"
                  aria-label={`Undo ${change.shown}`}
                  disabled={locked}
                  onClick={() => void attempt(run("bringing.undo", { change_id: change.id }))}
                >
                  Undo
                </Button>
              )}
            </Row>
          ))}
        </ul>
      )}
    </>
  );
}
