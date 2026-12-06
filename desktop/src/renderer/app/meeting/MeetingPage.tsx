// The meeting invite, native recording, retained transcript and saved meeting chat.
import { ComposeKeycaps, useSaid } from "../../components/say";
import { useComposeKey } from "../../lib/compose-key";
import { useStore } from "@nanostores/react";
import { type RefObject, useEffect, useRef, useState } from "react";
import type { MeetingView } from "../../api/meeting";
import { useMeeting } from "../../api/meeting";
import { useMeetings } from "../../api/meetings";
import { usePeople } from "../../api/people";

import { TryAgain } from "./TryAgain";
import { useSources } from "../../api/sources";
import { AtlasLine, Page, ReadFailed, SectionLabel, type Stat } from "../../components/page";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Chip } from "../../components/ui/chip";
import { Icon } from "../../components/icon";
import { useNow } from "../../lib/use-now";
import { useNavigator } from "../../store/nav";
import { PageAsk } from "../page-ask/PageAsk";
import { usePageAsk } from "../page-ask/use-page-ask";
import { meetingAsk } from "../page-ask/page-asks";
import { useScreenMeta } from "../shell/screen-meta";
import { BriefDocument, BriefTab, OnTheInvite } from "./BriefTab";
import { MeetingIdentity } from "./MeetingIdentity";
import { pageLine } from "./meeting-page-line";
import { MeetingPeople } from "./MeetingPeople";
import { MeetingTaskProgress } from "./MeetingTaskProgress";
import { RecordingKeys } from "./RecordingKeys";
import { TranscriptTab } from "./TranscriptTab";
import { WriteUpTab } from "./WriteUpTab";
import {
  headphonesNextTime,
  hostOf,
  recordUsable,
  stillLanding,
  transcriptSaid,
  writeUpSaid,
} from "./record-words";
import { nextFrame } from "../../lib/timers";
import {
  dayName,
  dayWindow,
  type DocKey,
  type DocRow,
  docsOf,
  endOf,
  isAllDay,
  isOver,
  joinable,
  type MeetingLine,
  meetingName,
  nextToday,
  startOf,
  timeOfDay,
  useJoin,
  useMe,
  webLink,
  type Who,
  whoOf,
} from "../calendar";

/** A part of the meeting page to bring into view: a paper, what the rep asked, or the work Atlas
 * is doing for the meeting (where a task notification lands). */
type MeetingTab = DocKey | "chat" | "task";
const SHORT: Record<DocKey, string> = {
  brief: "Brief",
  writeUp: "Write-up",
  transcript: "Transcript",
};
const isTab = (key: string | null | undefined): key is MeetingTab =>
  key === "brief" || key === "writeUp" || key === "transcript" || key === "chat" || key === "task";
const CLOCK_MS = 30_000;

/** The meeting's name: its recording's own, once the rep renamed it, else the calendar's. */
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
      <Page
        title="Meeting"
        icon="cal"
        measure="read"
        line={<AtlasLine text="Reading your calendar." />}
      />
    );
  }
  if (read.isError && !view) {
    return (
      <Page title="Meeting" icon="cal" measure="read">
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
        icon="cal"
        measure="read"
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

/** Brings a part of the meeting page into view: a glide, or a jump for a rep who asked for less
 * motion. */
const showPart = (key: MeetingTab) =>
  document.getElementById(`meeting-${key}`)?.scrollIntoView({
    block: "start",
    behavior: window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth",
  });

/** The meeting's moves: its tab, and the write-up's verdict and the note on it, which the box
 * takes once the rep gave it a thumbs down. */
function useMeetingMoves(
  view: MeetingView,
  opened: MeetingTab | null,
  field: RefObject<HTMLTextAreaElement | null>,
) {
  const navigator = useNavigator();
  const sources = useSources();
  const [tab, setTab] = useState<MeetingTab | null>(opened);
  const [note, setNote] = useState(false);
  const record = view.record;
  // Opened on a part (a paper pressed on the Calendar, a task's notification): it comes into view.
  useEffect(() => {
    if (opened) nextFrame(() => showPart(opened));
  }, [opened]);
  return {
    tab,
    note,
    // With no tabs, picking a paper (the Atlas line's move) brings its section into view.
    pick: (key: MeetingTab) => {
      setTab(key);
      navigator.remember({ doc: key });
      nextFrame(() => showPart(key));
    },
    onVerdict: (verdict: "up" | "down" | null) => {
      setNote(verdict === "down");
      if (verdict === "down") nextFrame(() => field.current?.focus());
    },
    /** After a thumbs down, the box's words are the note on the write-up, not a question. */
    takeNote: (words: string): Promise<boolean> | null => {
      if (!note || !record) return null;
      setNote(false);
      return sources.rateWriteUp(record.id, "down", words).then(
        () => {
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
  const people = usePeople(m.attendees).data?.people ?? [];
  const me = useMe();
  const [todayFrom, todayTo] = dayWindow(new Date(now));
  const today = useMeetings(todayFrom, todayTo).data?.meetings ?? [];
  const askField = useRef<HTMLTextAreaElement>(null);
  // The ask box's own ask, for a question the page offers to click (the transcript's).
  const askerRef = useRef<((words: string) => void) | null>(null);
  const canAsk = useSources().askAboutPage !== null;
  const moves = useMeetingMoves(view, opened, askField);
  const { inCall, join } = useJoin(now);
  const [chat, setChat] = useState<HTMLElement | null>(null);
  const [transcriptOpen, setTranscriptOpen] = useState(moves.tab === "transcript");
  const who = whoOf(m.attendees, people, me);
  // By moment (round 5, option B): before and during the call the page holds what helps now (the
  // brief, the people, Join); the write-up and transcript appear once there is one.
  // After it, the write-up leads and the brief from before is one press away.
  const phase = momentOf(m, now);
  const [briefShown, setBriefShown] = useState(false);
  const allDocs = docsOf(m, now);
  // A paper that exists shows whatever the moment (a recording kept early, a write-up already in).
  const docs = allDocs.filter((d) =>
    phase === "after"
      ? d.key !== "brief" || briefShown
      : d.key === "brief" || d.state === "ready" || d.state === "drafting",
  );
  const briefLater = phase === "after" && allDocs.some((d) => d.key === "brief") && !briefShown;
  const writeUpShown = docs.some((d) => d.key === "writeUp");
  // R98: the line only when it says what the page does not show, never the title or the time.
  const line = headless(pageLine(m, now, inCall.has(m.id), { record, writeUpShown }), {
    title: nameOf(view),
    briefOnPage: docs.some((d) => d.key === "brief" && d.state === "ready"),
  });
  // During a scheduled call the keys sit under "On now"; otherwise under what's on the invite.
  // Once, either way: a live meeting keeps its chat, so both places used to draw them.
  const keysAbove = phase === "during" && !m.transcriptOnly;
  // R98: one recording key at the head's right, where History sits on Person.
  const recordKey = keysAbove || ((m.transcriptOnly || m.retainedChat) && !isAllDay(m));
  const { at, when } = timesOf(view);

  return (
    <Page
      // R133: the meeting's title and time are its content.
      title={<span data-content="">{nameOf(view)}</span>}
      measure="read"
      docked
      stats={stats(dayName(at, now), when)}
      right={recordKey ? <RecordingKeys meetingId={m.id} head /> : undefined}
      line={line ? <Line line={line} onPick={moves.pick} /> : undefined}
    >
      <div className="flex flex-col gap-[18px]">
        {stale && <ReadFailed refresh what="this meeting" busy={retrying} onRetry={onChanged} />}
        <KeptRecordingIdentity view={view} onChanged={onChanged} />
        {phase === "during" && (
          <p className="m-0 flex items-center gap-2 text-meta font-medium text-ink">
            On now, until {timeOfDay(endOf(m))}
          </p>
        )}
        <MeetingAttendees meeting={m} who={who} me={me.name} />
        {(m.transcriptOnly || m.retainedChat) && !isAllDay(m) && <OnTheInvite view={view} />}
        {/* The call's link from the moment it is booked; Join only when the call is near. */}
        {webLink(m.joinUrl) && !isOver(m, now) && (
          <JoinRow
            url={m.joinUrl}
            inCall={inCall.has(m.id)}
            onJoin={joinable(m, now, nextToday(today, now)) ? () => join(m) : null}
          />
        )}
        {/* Brand v5: one scroll, no tabs. The meeting's papers in the order they happen (the brief
            before, the write-up and transcript after), each under its own heading, then what you
            asked about it. A paper that doesn't exist yet says when it will, in one line. */}
        {docs.map((d) => (
          <div
            key={d.key}
            id={`meeting-${d.key}`}
            // R98: a section under the one label style, 32 px from what is above it; no rule.
            className="mt-[14px] flex scroll-mt-4 flex-col gap-3"
          >
            <div className="flex items-baseline gap-3">
              <SectionLabel>{SHORT[d.key]}</SectionLabel>
              {d.key === "transcript" && record && (
                // The transcript is there when asked for ("where did Marcus say 15%?"), not read
                // through by scrolling.
                <button
                  type="button"
                  aria-expanded={transcriptOpen}
                  onClick={() => setTranscriptOpen(!transcriptOpen)}
                  className="text-meta text-ink-3 underline decoration-hair underline-offset-[3px] hover:text-ink"
                >
                  {transcriptOpen ? "Hide" : "Show"}
                </button>
              )}
            </div>
            {d.key === "transcript" && record?.speakerBleed && (
              <p className="m-0 text-meta text-ink-3">{headphonesNextTime}</p>
            )}
            {d.key === "transcript" && record && !transcriptOpen ? (
              <TranscriptHint
                moment={record.moments?.[0]}
                ask={canAsk ? (words) => askerRef.current?.(words) : null}
              />
            ) : (
              <Document
                view={view}
                row={d}
                who={who}
                invite={!docs.some((x) => x.key === "brief")}
                onChanged={onChanged}
                onVerdict={moves.onVerdict}
              />
            )}
          </div>
        ))}
        {phase !== "after" && !isAllDay(m) && !docs.some((d) => d.key !== "brief") && (
          <p className="m-0 text-meta text-ink-3">
            The write-up and transcript land here after the call.
          </p>
        )}
        {briefLater && (
          <button
            type="button"
            onClick={() => setBriefShown(true)}
            className="self-start text-meta text-ink-3 underline decoration-hair underline-offset-[3px] hover:text-ink"
          >
            The brief from before
          </button>
        )}
        <section
          ref={setChat}
          id="meeting-chat"
          aria-label="What you asked about this meeting"
          className="flex flex-col gap-2.5 empty:hidden"
        />
      </div>
      {(m.transcriptOnly || m.retainedChat) && <MeetingTaskProgress meetingId={m.id} />}
      <MeetingAsk
        key={m.transcriptOnly || m.retainedChat ? m.id : record ? record.id : m.id}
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

/** Who is on it: a row each, past three folded (R98). */
function MeetingAttendees({
  meeting,
  who,
  me,
}: {
  meeting: MeetingView["meeting"];
  who: readonly Who[];
  me: string | null;
}) {
  return meeting.offCalendar ? (
    <p className="m-0 text-ink-3">
      Not on your calendar. Recorded by Atlas; no invite guest list is available.
    </p>
  ) : (
    <MeetingPeople who={who} me={me} />
  );
}

function KeptRecordingIdentity({ view, onChanged }: { view: MeetingView; onChanged: () => void }) {
  const { record, meeting: m } = view;
  return (
    <>
      {record && (!m.transcriptOnly || m.offCalendar) && (
        <MeetingIdentity
          key={record.id}
          meetingId={m.id}
          record={record}
          title={record.title ?? m.title}
          scheduled={
            m.offCalendar || record.calendarGone ? null : { start: startOf(m), end: endOf(m) }
          }
          onChanged={onChanged}
        />
      )}
    </>
  );
}

/** The line and its one move. The ask box at the foot is the page's one invitation (R98). */
function Line({ line, onPick }: { line: MeetingLine; onPick: (doc: DocKey) => void }) {
  const act = line.act;
  return (
    <AtlasLine
      text={line.text}
      acts={act ? [{ label: act.label, run: () => onPick(act.doc) }] : []}
    />
  );
}

/** R98: the meeting's own line, or null. Drawn only when it says what the page does not already
 * show (drafting, no brief and why, recorded and being written up, not recorded): a ready brief on
 * the page under it draws no line and no key that opens it. A drawn line never repeats the head's
 * title or time: the sentence after them alone, and "Atlas is writing the brief." without its
 * "for <title>". */
export function headless(
  line: MeetingLine,
  page: { title: string; briefOnPage: boolean },
): MeetingLine | null {
  if (page.briefOnPage && line.act?.doc === "brief") return null;
  const writing = `Atlas is writing the brief for ${page.title}.`;
  if (line.text === writing) return { ...line, text: "Atlas is writing the brief." };
  // "<title> <when>. <what>": keep <what>; a line that is only the title and time says nothing.
  const lead = /^.*?\.(?:\s|$)/.exec(line.text)?.[0] ?? line.text;
  if (!lead.includes(page.title)) return line;
  const rest = line.text.slice(lead.length).trim();
  return rest ? { ...line, text: rest } : null;
}

/** The box at the page's foot: a question about the meeting, answered and kept in the Chat tab,
 * or after a thumbs down, the note on the write-up. */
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
  /** Set to this box's ask, which opens the conversation once asked. */
  askerRef: RefObject<((words: string) => void) | null>;
}) {
  const { meeting: m, record } = view;
  const { at, when } = timesOf(view);
  const key =
    m.transcriptOnly || m.retainedChat
      ? `meeting-page:${m.id}`
      : record
        ? `meeting-page:record:${record.id}`
        : `meeting-page:event:${m.id}`;
  const spec = meetingAsk({
    id: m.id,
    title: nameOf(view),
    when: `${dayName(at, now)}, ${when.toLowerCase()}`,
    over: overOf(view, now),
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
  // The ask box is the page's one act when no guest is a row: ArrowDown lands here (Rule C.2).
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

/** The transcript waits until asked for: the hint says what to ask, a moment Atlas found in this
 * call when it read the write-up, and that question is also a click that asks it in the meeting's
 * ask box (spec story 25), and a say phrase that does the same. With no moment, no hint
 * (.scratch/atlas-suggestions/spec.md): never a question the call doesn't hold. */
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

/** The open tab's document: the brief, the write-up or the transcript, or what it says before
 * there is one. A meeting with no Brief tab wears what the invite says at the head of its
 * write-up, so it never leaves the page. */
function Document({
  view,
  row,
  who,
  invite,
  onChanged,
  onVerdict,
}: {
  view: MeetingView;
  row: DocRow;
  who: readonly Who[];
  invite: boolean;
  onChanged: () => void;
  onVerdict: (verdict: "up" | "down" | null) => void;
}) {
  const record = view.record;
  const usable = recordUsable(record) && (row.key !== "writeUp" || !!record.summary.trim());
  return (
    <section aria-label={SHORT[row.key]} className="flex flex-col gap-2.5 text-row leading-[1.55]">
      {row.key === "writeUp" && invite && <OnTheInvite view={view} />}
      {row.key === "brief" ? (
        <BriefTab view={view} row={row} who={who} onChanged={onChanged} />
      ) : row.key === "writeUp" && usable && record ? (
        // Its parts once Atlas has read them (the promises made in this meeting only; the
        // person's page keeps every promise with them); the write-up's words until then.
        <WriteUpTab
          record={record}
          meeting={view.meeting.title || "a meeting"}
          onChanged={onChanged}
          onVerdict={onVerdict}
        />
      ) : row.key === "writeUp" && view.meeting.writeUp?.documentId ? (
        <BriefDocument id={view.meeting.writeUp.documentId} meetingId={view.meeting.id} />
      ) : !usable || !record ? (
        <p
          className={row.state === "drafting" || record?.writing ? "working m-0" : "m-0 text-ink-3"}
        >
          {row.key === "writeUp" ? writeUpSaid(row, record) : transcriptSaid(row, record)}
        </p>
      ) : (
        <TranscriptTab record={record} onChanged={onChanged} />
      )}
      {record?.transcriptState === "failed" && (
        <RetryTranscript recordId={record.id} onChanged={onChanged} />
      )}
      {row.key === "writeUp" && row.why === "failed" && record && !record.failed && (
        <RetryWriteUp recordId={record.id} onChanged={onChanged} />
      )}
    </section>
  );
}

function RetryTranscript({ recordId, onChanged }: { recordId: string; onChanged: () => void }) {
  const { retryRecording } = useSources();
  return (
    <TryAgain
      retry={retryRecording ? () => retryRecording(recordId) : null}
      failed="Atlas couldn't retry this transcript yet."
      onChanged={onChanged}
    >
      Try transcription again
    </TryAgain>
  );
}

function RetryWriteUp({ recordId, onChanged }: { recordId: string; onChanged: () => void }) {
  const { retryWriteUp } = useSources();
  return (
    <TryAgain
      retry={retryWriteUp ? () => retryWriteUp(recordId) : null}
      failed="Atlas couldn't start the write-up again yet."
      onChanged={onChanged}
      className="self-start"
    />
  );
}

/** The call is over: its recording ended, else its calendar slot did. */
const overOf = ({ meeting: m, record }: MeetingView, now: number) =>
  record ? now >= record.endedAt : isOver(m, now);

/** When it happened (its recording's times, once recorded) or happens. */
function timesOf({ meeting: m, record }: MeetingView) {
  const at = record?.startedAt ?? startOf(m);
  const when = record
    ? `${timeOfDay(record.startedAt)} to ${timeOfDay(record.endedAt)}`
    : isAllDay(m)
      ? "All day"
      : `${timeOfDay(startOf(m))} to ${timeOfDay(endOf(m))}`;
  return { at, when };
}

/** When it is. A meeting carries no money (.scratch/card-value-engine/spec.md, stories 31–33). */
function stats(day: string, when: string): Stat[] {
  return [["cal", <span key="day">{day}</span>, when, true]];
}

/** The invite's link, and Join while the call is near (`onJoin`), or In the call once the rep
 * joined from here. */
function JoinRow({
  url,
  inCall,
  onJoin,
}: {
  url: string;
  inCall: boolean;
  onJoin: (() => void) | null;
}) {
  return (
    // R98: a plain line, no ring: the page's only outlined thing at rest is the ask box.
    <div className="flex flex-wrap items-center gap-2.5 py-1 text-meta text-ink-2">
      <Icon name="headset" size="s" className="flex-none text-ink-3" />
      <span className="min-w-0 flex-1">The link on the invite: {hostOf(url)}.</span>
      {inCall ? (
        <Chip className="flex-none">
          <Icon name="headset" size="xs" />
          In the call
        </Chip>
      ) : (
        onJoin && (
          <Button variant="primary" size="sm" onClick={onJoin}>
            <Icon name="headset" size="xs" />
            Join
          </Button>
        )
      )}
    </div>
  );
}

/** Where the meeting stands now: still ahead, on, or over (a whole-day marker counts as over). */
function momentOf(m: MeetingView["meeting"], now: number): "before" | "during" | "after" {
  if (isAllDay(m) || isOver(m, now)) return "after";
  return startOf(m) > now ? "before" : "during";
}
