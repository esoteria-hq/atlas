// The meeting invite, native recording, retained transcript and saved meeting chat.
import { ComposeKeycaps, useSaid } from "../../components/say";
import { useComposeKey } from "../../lib/compose-key";
import { useStore } from "@nanostores/react";
import { type RefObject, useEffect, useRef, useState } from "react";
import type { MeetingView } from "../../api/meeting";
import { useMeeting } from "../../api/meeting";
import { useMeetings } from "../../api/meetings";
import { usePeople } from "../../api/people";
import { useRepZone } from "../../api/settings";
import { useChatApi } from "../../api/chat-engine";
import { useMeetingsApi } from "../../api/live-meetings";
import { AtlasLine, Page, ReadFailed, Tabs } from "../../components/page";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Chip } from "../../components/ui/chip";
import { Icon } from "../../components/icon";
import { cn } from "../../lib/utils";
import { attempt } from "../../lib/attempt";
import { prefersReducedMotion } from "../../lib/reduced-motion";
import { useWindowFrom } from "../../lib/use-window-width";
import { useNow } from "../../lib/use-now";
import { $boxOpen, openBox } from "../../store/atlas-box";
import { useNavigator } from "../../store/nav";
import { focusFree, notePress } from "../shell/keep-place";
import { useShownReach } from "../../store/reach";
import { PageAsk } from "../page-ask/PageAsk";
import { usePageAsk } from "../page-ask/use-page-ask";
import { meetingAsk } from "../page-ask/page-asks";
import { useScreenMeta } from "../shell/screen-meta";
import { OnTheInvite } from "./BriefTab";
import { MeetingHead } from "./MeetingHead";
import { MeetingIdentity } from "./MeetingIdentity";
import { pageLine } from "./meeting-page-line";
import { MeetingPeople } from "./MeetingPeople";
import { MeetingTaskProgress } from "./MeetingTaskProgress";
import { OpenWith } from "./OpenWith";
import { RecordingKeys } from "./RecordingKeys";
import { RecordingShape } from "./RecordingShape";
import { DownloadTranscript } from "./TranscriptTab";
import { TranscriptBeside } from "./TranscriptBeside";
import { turnOf } from "./quoted";
import { headphonesNextTime, recordUsable, stillLanding } from "./record-words";
import { nextFrame } from "../../lib/timers";
import {
  dayName,
  dayOf,
  DayRibbon,
  dayWindow,
  type DocKey,
  docsOf,
  endOf,
  isAllDay,
  isOver,
  joinable,
  type MeetingLine,
  meetingName,
  nextToday,
  shownAs,
  startOf,
  timeOfDay,
  timeSpan,
  useJoin,
  useMe,
  webLink,
  type Who,
  type Zone,
  whoOf,
} from "../calendar";
import { Document, SHORT } from "./MeetingDocument";

type MeetingTab = DocKey | "chat" | "task";
const isTab = (key: string | null | undefined): key is MeetingTab =>
  key === "brief" || key === "writeUp" || key === "transcript" || key === "chat" || key === "task";
const CLOCK_MS = 30_000;
/** The window's width from which the transcript stands beside what came of the call. */
const BESIDE_FROM = 1_240;

/** Brings a line to the middle of the column that scrolls it, and nothing else. */
function scrollWithin(column: HTMLElement | null, line: HTMLElement | null) {
  if (!column || !line) return;
  const box = column.getBoundingClientRect();
  const at = line.getBoundingClientRect();
  if (at.top >= box.top && at.bottom <= box.bottom) return;
  column.scrollBy({
    top: at.top - box.top - (box.height - at.height) / 2,
    behavior: prefersReducedMotion() ? "auto" : "smooth",
  });
}

const nameOf = ({ meeting, record }: MeetingView) => record?.title?.trim() || meetingName(meeting);

export function MeetingPage() {
  const navigator = useNavigator();
  const nav = useStore(navigator.$nav);
  const id = nav.id ?? "";
  const read = useMeeting(id, stillLanding);
  const view = read.data ?? null;
  useScreenMeta({
    crumbs: [["Calendar", ["calendar", { id }]], [view ? nameOf(view) : "Meeting"]],
  });
  const back = { label: "Back to Calendar", run: () => navigator.go("calendar") };
  if (read.isPending) {
    return (
      <Page title="Meeting" measure="wide" line={<AtlasLine text="Reading your calendar." />} />
    );
  }
  if (read.isError && !view) {
    return (
      <Page title="Meeting" measure="wide">
        <ReadFailed
          what="this meeting"
          busy={read.isFetching}
          onRetry={() => void read.refetch()}
        />
      </Page>
    );
  }
  if (!view) {
    return (
      <Page
        title="Not on your calendar"
        measure="wide"
        line={<AtlasLine text="Atlas can't find this meeting on the calendars it reads." />}
      >
        <div className="flex">
          <Button onClick={back.run}>
            <Icon name="left" size="s" />
            Back to Calendar
          </Button>
        </div>
      </Page>
    );
  }
  const named = nav.view?.doc ?? nav.tab;
  return (
    <Meeting
      key={id}
      view={view}
      opened={isTab(named) ? named : null}
      stale={read.isError}
      retrying={read.isFetching}
      onChanged={() => void read.refetch()}
    />
  );
}

const showPart = (key: MeetingTab) =>
  document.getElementById(`meeting-${key}`)?.scrollIntoView({
    block: "start",
    behavior: window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth",
  });

/** The transcript line a press on the recording's shape asked for. */
const showTurn = (turn: number) =>
  document.getElementById(`turn-${turn}`)?.scrollIntoView({ block: "center" });

function useMeetingMoves(view: MeetingView, opened: MeetingTab | null) {
  const navigator = useNavigator();
  const meetingsApi = useMeetingsApi();
  const [tab, setTab] = useState<MeetingTab | null>(opened);
  const [note, setNote] = useState(false);
  /** The thumb that asked what was off, which has the cursor back once it is said. */
  const asked = useRef<Element | null>(null);
  const record = view.record;
  useEffect(() => {
    if (opened) nextFrame(() => showPart(opened));
  }, [opened]);
  return {
    tab,
    note,
    pick: (key: MeetingTab) => {
      setTab(key);
      navigator.remember({ doc: key });
      const press = notePress();
      nextFrame(() => {
        showPart(key);
        const part = document.getElementById(`meeting-${key}`);
        // The box it was asked in is put away: the answer has the focus that was in it.
        if (key === "chat" && part && focusFree(part.closest("main"), press))
          part.focus({ preventScroll: true });
      });
    },
    onVerdict: (verdict: "up" | "down" | null) => {
      setNote(verdict === "down");
      if (verdict !== "down") return;
      asked.current = document.activeElement;
      openBox();
      // Put away with nothing sent, its next words are a question again, not what was off.
      const off = $boxOpen.listen((open) => {
        if (open) return;
        off();
        setNote(false);
      });
    },
    takeNote: (words: string): Promise<boolean> | null => {
      if (!note || !record) return null;
      setNote(false);
      const press = notePress();
      return meetingsApi.rateWriteUp(record.id, "down", words).then(
        () => {
          const back = asked.current;
          if (back instanceof HTMLElement && focusFree(back.closest("main"), press)) back.focus();
          $boxOpen.set(false);
          toast("Thanks. Atlas keeps that with the write-up.");
          return true;
        },
        () => {
          toast("Atlas couldn't keep that just now. Try again.");
          return false;
        },
      );
    },
  };
}

function Meeting({
  view,
  opened,
  stale,
  retrying,
  onChanged,
}: {
  view: MeetingView;
  opened: MeetingTab | null;
  /** The last read of it failed: the page shows the one before until Try again. */
  stale: boolean;
  retrying: boolean;
  onChanged: () => void;
}) {
  const now = useNow(CLOCK_MS);
  const { meeting: m, record } = view;
  const meetingsApi = useMeetingsApi();
  const offline = useShownReach() === "offline";
  const [sendingLink, setSendingLink] = useState(false);
  const people = usePeople(m.attendees).data?.people ?? [];
  const me = useMe();
  const zone = useRepZone();
  const [todayFrom, todayTo] = dayWindow(dayOf(now, zone), zone);
  const today = useMeetings(todayFrom, todayTo).data?.meetings ?? [];
  const askField = useRef<HTMLTextAreaElement>(null);
  const askerRef = useRef<((words: string) => void) | null>(null);
  const canAsk = useChatApi().askAboutPage !== null;
  const moves = useMeetingMoves(view, opened);
  const { inCall, join } = useJoin(now);
  const [chat, setChat] = useState<HTMLElement | null>(null);
  const [transcriptOpen, setTranscriptOpen] = useState(moves.tab === "transcript");
  const who = whoOf(m.attendees, people, me);
  const phase = momentOf(m, now, zone);
  const allDocs = docsOf(m, now, zone);
  // Before the call only the brief can be here: the rest is a row of doors to nothing.
  const near = allDocs.filter((d) => d.key === "brief" || d.state !== "later");
  const listed = phase === "before" && near.length > 0 ? near : allDocs;
  // The transcript has a column of its own where there is room to read two things at once.
  const roomy = useWindowFrom(BESIDE_FROM);
  const heard = recordUsable(record) ? record : null;
  const beside = roomy && allDocs.some((d) => d.key !== "transcript") ? heard : null;
  const lines = useRef<HTMLDivElement>(null);
  const [lit, setLit] = useState<number | null>(null);
  const showLine = (turn: number | null) => {
    setLit(turn);
    if (turn !== null) scrollWithin(lines.current, document.getElementById(`turn-${turn}`));
  };
  const docs = beside ? listed.filter((d) => d.key !== "transcript") : listed;
  const activeRow = (moves.tab && docs.find((d) => d.key === moves.tab)) ?? docs[0] ?? null;
  const writeUpShown = allDocs.some((d) => d.key === "writeUp");
  const line = headless(pageLine(m, now, inCall.has(m.id), { record, writeUpShown }, zone), {
    title: nameOf(view),
    briefOnPage: allDocs.some((d) => d.key === "brief" && d.state === "ready"),
  });
  const keysAbove = phase === "during" && !m.flags?.transcriptOnly;
  const recordKey =
    keysAbove ||
    ((m.flags?.transcriptOnly || m.flags?.retainedChat) &&
      !isAllDay(m) &&
      // A call that is over and has its recording is done being recorded.
      !(record && phase === "after"));
  const joined = inCall.has(m.id);
  const canJoin =
    webLink(m.joinUrl) &&
    !isOver(m, now, zone) &&
    (joined || joinable(m, now, nextToday(today, now, zone), zone));
  const linkRecipients = [
    ...new Set(
      who
        .filter((w) => !w.you && !w.person?.profile?.flags?.doNotContact)
        .map((w) => w.person?.email || w.address)
        .filter((addr): addr is string => !!addr),
    ),
  ];
  const canSendLink =
    Boolean(meetingsApi.sendLink) &&
    webLink(m.joinUrl) &&
    !isOver(m, now, zone) &&
    !isAllDay(m) &&
    !m.flags?.offCalendar &&
    linkRecipients.length > 0;
  const sendJoinLink = async () => {
    if (!meetingsApi.sendLink || sendingLink || linkRecipients.length === 0) return;
    setSendingLink(true);
    const sent = await attempt(meetingsApi.sendLink(m.id, linkRecipients));
    if (sent.ok) {
      toast("Atlas drafted the join link email. It waits in Needs you for your yes.");
    } else {
      toast(
        sent.error instanceof Error
          ? sent.error.message
          : "Atlas couldn't draft the join link email. Try again.",
      );
    }
    setSendingLink(false);
  };
  const headRight =
    recordKey || canJoin || canSendLink ? (
      <div className="flex flex-wrap items-center gap-2">
        {recordKey && <RecordingKeys meetingId={m.id} head />}
        {canSendLink && (
          <Button
            keepWidth
            variant="quiet"
            size="sm"
            disabled={sendingLink || offline}
            aria-busy={sendingLink || undefined}
            onClick={() => void sendJoinLink()}
          >
            {sendingLink ? "Drafting…" : "Send join link"}
          </Button>
        )}
        {canJoin &&
          (joined ? (
            <Chip className="flex-none">
              <Icon name="headset" size="xs" />
              In the call
            </Chip>
          ) : (
            <Button variant="primary" size="sm" onClick={() => join(m)}>
              <Icon name="headset" size="xs" />
              Join
            </Button>
          ))}
      </div>
    ) : undefined;
  const { at, when } = timesOf(view, zone);
  const hasAside =
    (!isAllDay(m) && !!(view.location || view.agenda)) ||
    (!!record && (!m.flags?.transcriptOnly || !!m.flags.offCalendar));

  const about = (
    <aside
      aria-label="About this meeting"
      className={cn(
        "flex min-w-0 flex-none flex-col gap-5 px-5 py-4 empty:hidden",
        beside ? "border-b border-hair-2" : "rounded-paper-2 bg-paper-2 shadow-(--shadow-card)",
      )}
    >
      {!isAllDay(m) && <OnTheInvite view={view} />}
      <KeptRecordingIdentity view={view} onChanged={onChanged} />
    </aside>
  );
  return (
    <Page
      head={
        <MeetingHead
          date={dayOf(at, zone)}
          day={dayName(at, now, zone)}
          when={when}
          visuals={record?.visuals?.length ?? 0}
          faces={who.filter((w) => !w.you).map((w) => shownAs(w).name)}
          people={<MeetingAttendees meeting={m} who={who} me={me.name} />}
          right={headRight}
        >
          <span data-content="">{nameOf(view)}</span>
        </MeetingHead>
      }
      measure="wide"
      // What the write-up already lists as the user's isn't said again over it.
      line={
        line && !(activeRow?.key === "writeUp" && line.act?.doc === "writeUp") ? (
          <Line line={line} onPick={moves.pick} />
        ) : undefined
      }
    >
      <div className="flex flex-col gap-[18px] pb-6">
        {stale && <ReadFailed refresh what="this meeting" busy={retrying} onRetry={onChanged} />}
        {phase === "during" && (
          <p className="m-0 flex h-8 w-fit items-center gap-2 rounded-[10px] bg-paper px-3 text-meta font-medium text-ink">
            <span aria-hidden="true" className="size-1.5 rounded-full bg-ink" />
            On now, until {timeOfDay(endOf(m, zone), zone)}
          </p>
        )}
        {/* The time it stands in, across the page: its day before the call, the call itself after. */}
        {phase === "before" && <OnItsDay meeting={m} now={now} />}
        {activeRow && heard && (
          <RecordingShape
            record={heard}
            lit={lit}
            onLit={beside ? setLit : undefined}
            onTurn={(turn) => {
              if (beside) return showLine(turn);
              setTranscriptOpen(true);
              moves.pick("transcript");
              nextFrame(() => nextFrame(() => showTurn(turn)));
            }}
          />
        )}
        <div className="flex items-start gap-x-10 gap-y-6 max-[980px]:flex-col max-[980px]:items-stretch">
          <div className="flex min-w-0 flex-1 flex-col gap-[18px]">
            {activeRow && (
              <div className="flex flex-col gap-4">
                {docs.length > 1 && (
                  <Tabs
                    tabs={docs.map((d) => ({ key: d.key, label: SHORT[d.key] }))}
                    current={activeRow.key}
                    onPick={moves.pick}
                    label="Meeting sections"
                    panel={(key) => `meeting-${key}`}
                  />
                )}
                <div
                  id={`meeting-${activeRow.key}`}
                  role="tabpanel"
                  className={cn(
                    "flex scroll-mt-4 flex-col gap-3",
                    (activeRow.key !== "brief" || activeRow.state === "ready") && "max-w-[720px]",
                  )}
                >
                  <h2 className="sr-only">{SHORT[activeRow.key]}</h2>
                  {activeRow.key === "transcript" && heard && (
                    <div className="flex flex-row-reverse items-center justify-between gap-3">
                      {heard.capture?.speakerBleed ? (
                        <p className="m-0 text-meta text-ink-3">{headphonesNextTime}</p>
                      ) : (
                        <span />
                      )}
                      <div className="flex flex-wrap gap-2">
                        <Button
                          size="sm"
                          aria-expanded={transcriptOpen}
                          onClick={() => setTranscriptOpen(!transcriptOpen)}
                        >
                          {transcriptOpen ? "Hide transcript" : "Show transcript"}
                        </Button>
                        {transcriptOpen && <DownloadTranscript recordId={heard.id} />}
                      </div>
                    </div>
                  )}
                  {activeRow.key === "transcript" && !heard && record?.capture?.speakerBleed && (
                    <p className="m-0 text-meta text-ink-3">{headphonesNextTime}</p>
                  )}
                  {activeRow.key === "transcript" && heard && !transcriptOpen ? (
                    <TranscriptHint
                      moment={heard.review?.moments?.[0]}
                      ask={canAsk ? (words) => askerRef.current?.(words) : null}
                    />
                  ) : (
                    <Document
                      view={view}
                      row={activeRow}
                      who={who}
                      lead={!canJoin}
                      onChanged={onChanged}
                      onVerdict={moves.onVerdict}
                      onQuote={
                        beside ? (quote) => showLine(turnOf(beside.turns, quote)) : undefined
                      }
                    />
                  )}
                </div>
              </div>
            )}
            {phase === "before" && <OpenWith who={who} now={now} />}
            <section
              ref={setChat}
              id="meeting-chat"
              tabIndex={-1}
              aria-label="What you asked about this meeting"
              className="flex max-w-[720px] scroll-mt-4 flex-col gap-2.5 outline-none empty:hidden"
            />
          </div>
          {(hasAside || beside) && (
            <div
              className={cn(
                "flex flex-none flex-col gap-4 min-[981px]:sticky min-[981px]:top-4",
                beside ? "max-h-[calc(100vh-156px)] w-[392px]" : "min-[981px]:w-[300px]",
              )}
            >
              {!beside && about}
              {beside && (
                <TranscriptBeside
                  record={beside}
                  who={who}
                  lines={lines}
                  lit={lit}
                  onLit={setLit}
                  onChanged={onChanged}
                  about={about}
                  tip={
                    <>
                      {beside.capture?.speakerBleed && (
                        <p className="m-0 text-meta text-ink-3">{headphonesNextTime}</p>
                      )}
                      <TranscriptHint
                        moment={beside.review?.moments?.[0]}
                        ask={canAsk ? (words) => askerRef.current?.(words) : null}
                      />
                    </>
                  }
                />
              )}
            </div>
          )}
        </div>
      </div>
      {(m.flags?.transcriptOnly || m.flags?.retainedChat) && (
        <MeetingTaskProgress meetingId={m.id} />
      )}
      <MeetingAsk
        key={m.flags?.transcriptOnly || m.flags?.retainedChat ? m.id : record ? record.id : m.id}
        view={view}
        who={who}
        now={now}
        chat={chat}
        field={askField}
        moves={moves}
        askerRef={askerRef}
      />
    </Page>
  );
}

/** Where it falls among the day's other meetings. */
function OnItsDay({ meeting: m, now }: { meeting: MeetingView["meeting"]; now: number }) {
  const navigator = useNavigator();
  const zone = useRepZone();
  const day = dayOf(startOf(m, zone), zone);
  const [from, to] = dayWindow(day, zone);
  const meetings = useMeetings(from, to).data?.meetings ?? [];
  const people = usePeople(meetings.flatMap((other) => other.attendees)).data?.people ?? [];
  const mine = useMe();
  if (isAllDay(m)) return null;
  return (
    <DayRibbon
      day={day}
      now={now}
      zone={zone}
      meetings={meetings.some((other) => other.id === m.id) ? meetings : [...meetings, m]}
      openId={m.id}
      facesOf={(other) =>
        whoOf(other.attendees, people, mine)
          .filter((w) => !w.you)
          .map((w) => shownAs(w).name)
      }
      onPick={(other) => other.id !== m.id && navigator.go("meeting", { id: other.id })}
    />
  );
}

function MeetingAttendees({
  meeting,
  who,
  me,
}: {
  meeting: MeetingView["meeting"];
  who: readonly Who[];
  me: string | null;
}) {
  return meeting.flags?.offCalendar ? (
    <p className="m-0 text-ink-3">
      Not on your calendar. Recorded by Atlas; no invite guest list is available.
    </p>
  ) : (
    <MeetingPeople who={who} me={me} />
  );
}

function KeptRecordingIdentity({ view, onChanged }: { view: MeetingView; onChanged: () => void }) {
  const { record, meeting: m } = view;
  const zone = useRepZone();
  return (
    <>
      {record && (!m.flags?.transcriptOnly || m.flags?.offCalendar) && (
        <MeetingIdentity
          key={record.id}
          meetingId={m.id}
          record={record}
          title={record.title ?? m.title}
          scheduled={
            m.flags?.offCalendar || record.calendar?.gone
              ? null
              : { start: startOf(m, zone), end: endOf(m, zone) }
          }
          onChanged={onChanged}
        />
      )}
    </>
  );
}

function Line({ line, onPick }: { line: MeetingLine; onPick: (doc: DocKey) => void }) {
  const act = line.act;
  return (
    <AtlasLine
      text={line.text}
      acts={act ? [{ label: act.label, run: () => onPick(act.doc) }] : []}
    />
  );
}

/** The meeting's own line without the head's title and time; null when nothing is left to say. */
export function headless(
  line: MeetingLine,
  page: { title: string; briefOnPage: boolean },
): MeetingLine | null {
  if (page.briefOnPage && line.act?.doc === "brief") return null;
  const writing = `Atlas is writing the brief for ${page.title}.`;
  if (line.text === writing) return { ...line, text: "Atlas is writing the brief." };
  const lead = /^.*?\.(?:\s|$)/.exec(line.text)?.[0] ?? line.text;
  const rest = lead.includes(page.title) ? line.text.slice(lead.length).trim() : line.text;
  if (!rest || rest === "Atlas writes the brief before the call.") return null;
  return rest === line.text ? line : { ...line, text: rest };
}

function MeetingAsk({
  view,
  who,
  now,
  chat,
  field,
  moves,
  askerRef,
}: {
  view: MeetingView;
  who: readonly Who[];
  now: number;
  chat: HTMLElement | null;
  field: RefObject<HTMLTextAreaElement | null>;
  moves: ReturnType<typeof useMeetingMoves>;
  askerRef: RefObject<((words: string) => void) | null>;
}) {
  const { meeting: m, record } = view;
  const zone = useRepZone();
  const { at, when } = timesOf(view, zone);
  const key =
    m.flags?.transcriptOnly || m.flags?.retainedChat
      ? `meeting-page:${m.id}`
      : record
        ? `meeting-page:record:${record.id}`
        : `meeting-page:event:${m.id}`;
  const spec = meetingAsk({
    id: m.id,
    title: nameOf(view),
    when: `${dayName(at, now, zone)}, ${when.toLowerCase()}`,
    over: overOf(view, now, zone),
    who: who.filter((w) => !w.you).map((w) => w.name),
    record,
    note: moves.note,
  });
  const asking = usePageAsk(spec.page, key, `meeting:${m.id}`);
  const { ask } = asking;
  const { pick } = moves;
  useEffect(() => {
    askerRef.current = (words) => {
      ask(words);
      pick("chat");
    };
  });
  return (
    <div data-page-act="" className="contents">
      <PageAsk
        field={field}
        take={moves.takeNote}
        asking={asking}
        conversation={{ key, host: chat, onAsked: () => moves.pick("chat") }}
        spec={spec}
      />
    </div>
  );
}

function TranscriptHint({
  moment,
  ask,
}: {
  moment: string | undefined;
  ask: ((words: string) => void) | null;
}) {
  const composeKey = useComposeKey();
  const question = moment ?? "";
  useSaid(
    ask && moment
      ? [
          {
            words: question,
            run: () => ask(question),
            effect: "goes",
            doing: `Asking “${question}”`,
          },
        ]
      : [],
  );
  if (!moment || !composeKey) return null;
  return (
    <p className="m-0 text-meta text-ink-3">
      Ask for a moment instead of scrolling: {composeKey.how.toLowerCase()} <ComposeKeycaps /> and
      say{" "}
      {ask ? (
        <button
          data-raw="word"
          type="button"
          onClick={() => ask(question)}
          className="rounded-[6px] px-0.5 font-medium text-ink transition-colors hover:bg-paper"
        >
          “{question}”
        </button>
      ) : (
        `“${question}”`
      )}
    </p>
  );
}

const overOf = ({ meeting: m, record }: MeetingView, now: number, zone: Zone) =>
  record ? now >= record.endedAt : isOver(m, now, zone);

function timesOf({ meeting: m, record }: MeetingView, zone: Zone) {
  const at = record?.startedAt ?? startOf(m, zone);
  const when = record
    ? timeSpan(record.startedAt, record.endedAt, zone)
    : isAllDay(m)
      ? "All day"
      : timeSpan(startOf(m, zone), endOf(m, zone), zone);
  return { at, when };
}

function momentOf(
  m: MeetingView["meeting"],
  now: number,
  zone: Zone,
): "before" | "during" | "after" {
  if (isAllDay(m) || isOver(m, now, zone)) return "after";
  return startOf(m, zone) > now ? "before" : "during";
}
