// Settings › What Atlas brings: compact cadence, hours, watching list, learned items, and advanced
// routing tucked out of the way.
import { Icon } from "../../components/icon";
import { type FormEvent, use, useState } from "react";
import type {
  BringingLesson,
  BringingPage,
  LessonChange,
  StandingCheck,
} from "../../../contract/generated";
import { useBringing, useBringingChange, type WritingHours } from "../../api/bringing";
import { clockWords } from "../../../shared/clock-words";
import { EngineContext } from "../../api/engine-context";
import type { ReconnectAlertChannel } from "../../api/sync";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Chip } from "../../components/ui/chip";
import { Switch } from "../../components/ui/switch";
import { attempt } from "../../lib/attempt";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { useOffline } from "../../store/reach";
import { syncSetReconnectAlerts, useSyncState } from "../../store/sync-state";
import { areaLabel } from "../work";
import { BringingDial } from "./BringingDial";
import { EventFilterGroup } from "./BringingRouting";
import { SettingsFrame } from "./SettingsFrame";
import {
  CARD,
  Fold,
  Group,
  NOTE,
  NotReady,
  notSaved,
  OffNote,
  Row,
  ROWS,
  Segmented,
  useOneChange,
  VALUE,
} from "./settings-parts";
import { FIELD_LOOK } from "../../components/ui/field";
import { TimeField } from "../../components/ui/time-field";

const FIELD = `${FIELD_LOOK} h-8 min-w-0 px-2.5 text-meta`;

const RECONNECT_ALERT_OPTIONS: readonly { value: ReconnectAlertChannel; label: string }[] = [
  { value: "none", label: "Off" },
  { value: "slack", label: "Slack DM" },
  { value: "teams", label: "Teams DM" },
];

export const NOTHING_NOTICED = "Nothing learned yet.";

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
  const read = useBringing();
  const offline = useOffline();
  const page = read.data;
  return (
    <SettingsFrame tab="bringing">
      {!page ? (
        <NotReady failed={read.isError} onRetry={() => void read.refetch()} />
      ) : (
        <BringingGroups page={page} />
      )}
      {offline && page && <OffNote waits="Changing what Atlas brings waits" />}
    </SettingsFrame>
  );
}

function BringingGroups({ page }: { page: BringingPage }) {
  const { run, locked } = useOneBringingChange();
  const navigator = useNavigator();
  const engine = use(EngineContext);
  const syncState = useSyncState();
  const tried = (made: Promise<void>) => void attempt(made);
  const most = page.notifications_a_day ?? page.default_notifications_a_day;
  return (
    <>
      <BringingDial
        level={page.level}
        most={most}
        locked={locked}
        onPull={(level) => attempt(run("bringing.set_level", { level }))}
      />
      <Fold
        title="Details"
        state={[
          page.hours ? `${spoken(page.hours.start)} to ${spoken(page.hours.end)}` : "Any hour",
          `${page.standing_checks.length} watched`,
        ].join(", ")}
      >
        <ul className={ROWS}>
          <WritingFirstRow
            key={JSON.stringify([
              page.hours,
              page.notifications_a_day,
              page.default_notifications_a_day,
            ])}
            page={page}
            locked={locked}
            run={run}
          />
          <Row icon="tag" title="Dollar estimates on cards">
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
          <Row icon="alert" title="Alerts from your tools" sub="When one reports a problem">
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
          <Row icon="repeat" title="A routine stuck on a sign-in">
            <Segmented
              label="Stuck routine reconnect alerts"
              value={syncState.reconnect_alert_channel}
              options={RECONNECT_ALERT_OPTIONS}
              size="sm"
              disabled={locked}
              onChange={(channel) =>
                void syncSetReconnectAlerts(engine, channel, syncState.reconnect_alert_target)
              }
            />
          </Row>
        </ul>

        <Group anchor="bringing-checks" title={`Watching · ${page.standing_checks.length}`}>
          <StandingChecks checks={page.standing_checks} locked={locked} run={run} />
        </Group>

        <Group
          anchor="bringing-lessons"
          title="Learned"
          action={
            <Button variant="link" onClick={() => navigator.go("memory")}>
              Open Memory
            </Button>
          }
        >
          <Lessons
            lessons={page.lessons}
            preferences={page.preferences}
            changes={page.changes}
            locked={locked}
            run={run}
          />
        </Group>

        <EventFilterGroup decision={page.decision} />
      </Fold>
    </>
  );
}

/** "9 am" of "09:00". */
const spoken = (time: string): string => {
  const [hour = 0, minute = 0] = time.split(":").map(Number);
  return clockWords(hour, minute);
};

const timeOf = (hours: WritingHours | null, end: "start" | "end") => hours?.[end] ?? "";

function WritingFirstRow({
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
  const dirty = hoursChanged || countChanged;
  const submit = (event: FormEvent) => {
    event.preventDefault();
    save(
      start && end ? { start, end } : page.hours,
      countChanged && Number.isInteger(count) ? count : theirs,
    );
  };
  return (
    <li data-ui-anchor="bringing-writing-first" className="group px-4 py-3">
      <form onSubmit={submit} className="flex flex-wrap items-center gap-x-4 gap-y-2.5">
        <Icon name="clock" className="flex-none text-ink-2" />
        <span className="min-w-[140px] flex-1 text-body font-medium text-ink">
          Hours &amp; daily cap
        </span>
        <div className="flex flex-wrap items-center gap-2">
          <TimeField
            aria-label="From"
            empty="Any time"
            value={start}
            disabled={locked}
            onChange={setStart}
            className="h-8 w-[6.25rem] px-2.5 text-meta"
          />
          <span className={VALUE}>to</span>
          <TimeField
            aria-label="Until"
            empty="Any time"
            value={end}
            disabled={locked}
            onChange={setEnd}
            className="h-8 w-[6.25rem] px-2.5 text-meta"
          />
          <input
            type="number"
            min={0}
            max={100}
            aria-label="Notifications a day"
            value={number}
            disabled={locked}
            onChange={(event) => setNumber(event.target.value)}
            className={cn(FIELD, "w-[4rem]")}
          />
          <span className={VALUE}>/day</span>
          {page.hours && !dirty && (
            <Button
              size="sm"
              variant="ghost"
              type="button"
              disabled={locked}
              onClick={() => save(null, theirs)}
            >
              Any hour
            </Button>
          )}
          {theirs !== null && !dirty && (
            <Button
              size="sm"
              variant="ghost"
              type="button"
              disabled={locked}
              onClick={() => save(page.hours, null)}
            >
              Default
            </Button>
          )}
          {dirty && (
            <Button
              size="sm"
              variant="primary"
              type="submit"
              disabled={locked || (hoursChanged && !(start && end))}
            >
              Save
            </Button>
          )}
        </div>
      </form>
    </li>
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
    <div className={cn(CARD, "overflow-hidden")}>
      <form
        onSubmit={(event) => void add(event)}
        className="flex items-center gap-2 border-b border-hair-2 p-3"
      >
        <input
          aria-label="Something to watch for"
          placeholder="Add something to watch…"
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
      {checks.length === 0 ? (
        <p className="m-0 px-4 py-3 text-meta text-ink-3">Nothing watched yet.</p>
      ) : (
        <ul
          aria-label="What Atlas watches for you"
          className="m-0 flex list-none flex-col p-0 [&>li+li]:border-t [&>li+li]:border-hair-2"
        >
          {checks.map(({ check, area }) => {
            const where = area ? areaLabel(area) : undefined;
            return (
              <Row key={`${area ?? ""}:${check}`} icon="watch" title={check}>
                {where && <Chip tone="plain">{where}</Chip>}
                <Button
                  size="sm"
                  variant="ghost"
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
    </div>
  );
}

function Lessons({
  lessons,
  preferences,
  changes,
  locked,
  run,
}: {
  lessons: readonly BringingLesson[] | null;
  preferences: readonly string[] | null;
  changes: readonly LessonChange[];
  locked: boolean;
  run: Change;
}) {
  const [correcting, setCorrecting] = useState<string | null>(null);
  const undoable = changes.filter((c) => c.undoable);
  const hasPrefs = (preferences?.length ?? 0) > 0;
  const hasLessons = (lessons?.length ?? 0) > 0;

  if (lessons === null) return <p className={NOTE}>Atlas can't read what it noticed right now.</p>;
  if (!hasLessons && !hasPrefs && undoable.length === 0)
    return <p className={NOTE}>{NOTHING_NOTICED}</p>;

  return (
    <ul aria-label="What Atlas noticed" className={ROWS}>
      {preferences?.map((line) => (
        <Row key={`pref:${line}`} icon="thup" title={line} sub="Your preference" />
      ))}
      {lessons.map((lesson) =>
        correcting === lesson.words ? (
          <li key={lesson.words} className="px-4 py-3">
            <Correcting
              lesson={lesson}
              locked={locked}
              onDone={() => setCorrecting(null)}
              run={run}
            />
          </li>
        ) : (
          <Row key={lesson.words} icon="book" title={lesson.shown}>
            <Button
              size="sm"
              variant="ghost"
              aria-label={`Correct ${lesson.shown}`}
              disabled={locked}
              onClick={() => setCorrecting(lesson.words)}
            >
              Edit
            </Button>
            <Button
              size="sm"
              variant="ghost"
              aria-label={`Remove ${lesson.shown}`}
              disabled={locked}
              onClick={() => void attempt(run("bringing.remove_lesson", { line: lesson.words }))}
            >
              Remove
            </Button>
          </Row>
        ),
      )}
      {undoable.map((change) => (
        <Row key={change.id} icon="undo" title={change.shown} sub="Changed this week">
          <Button
            size="sm"
            variant="quiet"
            aria-label={`Undo ${change.shown}`}
            disabled={locked}
            onClick={() => void attempt(run("bringing.undo", { change_id: change.id }))}
          >
            Undo
          </Button>
        </Row>
      ))}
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
        autoFocus
        disabled={locked}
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
