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
import { useChatApi } from "../../api/chat-engine";
import { useMeetingsApi, useRecordingActionsApi } from "../../api/live-meetings";
import { AtlasLine, Page, ReadFailed, type Stat } from "../../components/page";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Chip } from "../../components/ui/chip";
import { Icon } from "../../components/icon";
import { attempt } from "../../lib/attempt";
import { useNow } from "../../lib/use-now";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { useShownReach } from "../../store/reach";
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

type MeetingTab = DocKey | "chat" | "task";
const SHORT: Record<DocKey, string> = {
  brief: "Brief",
  writeUp: "Write-up",
  transcript: "Transcript",
};
const isTab = (key: string | null | undefined): key is MeetingTab =>
  key === "brief" || key === "writeUp" || key === "transcript" || key === "chat" || key === "task";
const CLOCK_MS = 30_000;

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

function useMeetingMoves(
  view: MeetingView,
  opened: MeetingTab | null,
  field: RefObject<HTMLTextAreaElement | null>,
) {
  const navigator = useNavigator();
  const meetingsApi = useMeetingsApi();
  const [tab, setTab] = useState<MeetingTab | null>(opened);
  const [note, setNote] = useState(false);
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
      nextFrame(() => showPart(key));
    },
    onVerdict: (verdict: "up" | "down" | null) => {
      setNote(verdict === "down");
      if (verdict === "down") nextFrame(() => field.current?.focus());
    },
    takeNote: (words: string): Promise<boolean> | null => {
      if (!note || !record) return null;
      setNote(false);
      return meetingsApi.rateWriteUp(record.id, "down", words).then(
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
  const meetingsApi = useMeetingsApi();
  const offline = useShownReach() === "offline";
  const [sendingLink, setSendingLink] = useState(false);
  const people = usePeople(m.attendees).data?.people ?? [];
  const me = useMe();
  const [todayFrom, todayTo] = dayWindow(new Date(now));
  const today = useMeetings(todayFrom, todayTo).data?.meetings ?? [];
  const askField = useRef<HTMLTextAreaElement>(null);
  const askerRef = useRef<((words: string) => void) | null>(null);
  const canAsk = useChatApi().askAboutPage !== null;
  const moves = useMeetingMoves(view, opened, askField);
  const { inCall, join } = useJoin(now);
  const [chat, setChat] = useState<HTMLElement | null>(null);
  const [transcriptOpen, setTranscriptOpen] = useState(moves.tab === "transcript");
  const who = whoOf(m.attendees, people, me);
  const phase = momentOf(m, now);
  const allDocs = docsOf(m, now);
  const activeRow = (moves.tab && allDocs.find((d) => d.key === moves.tab)) ?? allDocs[0] ?? null;
  const writeUpShown = allDocs.some((d) => d.key === "writeUp");
  const line = headless(pageLine(m, now, inCall.has(m.id), { record, writeUpShown }), {
    title: nameOf(view),
    briefOnPage: allDocs.some((d) => d.key === "brief" && d.state === "ready"),
  });
  const keysAbove = phase === "during" && !m.flags?.transcriptOnly;
  const recordKey =
    keysAbove || ((m.flags?.transcriptOnly || m.flags?.retainedChat) && !isAllDay(m));
  const joined = inCall.has(m.id);
  const canJoin =
    webLink(m.joinUrl) && !isOver(m, now) && (joined || joinable(m, now, nextToday(today, now)));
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
    !isOver(m, now) &&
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
  const { at, when } = timesOf(view);

  return (
    <Page
      title={<span data-content="">{nameOf(view)}</span>}
      measure="wide"
      docked
      stats={stats(dayName(at, now), when)}
      right={headRight}
      line={line ? <Line line={line} onPick={moves.pick} /> : undefined}
    >
      <div className="flex flex-col gap-[18px] pb-6">
        {stale && <ReadFailed refresh what="this meeting" busy={retrying} onRetry={onChanged} />}
        <KeptRecordingIdentity view={view} onChanged={onChanged} />
        {phase === "during" && (
          <p className="m-0 flex items-center gap-2 text-meta font-medium text-ink">
            On now, until {timeOfDay(endOf(m))}
          </p>
        )}
        <MeetingAttendees meeting={m} who={who} me={me.name} />
        {(m.flags?.transcriptOnly || m.flags?.retainedChat) && !isAllDay(m) && (
          <OnTheInvite view={view} />
        )}
        {allDocs.length > 0 && activeRow && (
          <div className="mt-1 flex flex-col gap-4">
            <div
              role="tablist"
              aria-label="Meeting sections"
              className="flex flex-wrap items-center gap-5 border-b border-hair-2 pb-1"
            >
              {allDocs.map((d) => {
                const active = d.key === activeRow.key;
                return (
                  <button
                    key={d.key}
                    data-raw="tab"
                    type="button"
                    role="tab"
                    aria-selected={active}
                    aria-controls={`meeting-${d.key}`}
                    onClick={() => moves.pick(d.key)}
                    className={cn(
                      "relative inline-flex items-center gap-1.5 px-0 pt-1.5 pb-2.5 text-body transition-colors",
                      active
                        ? "font-medium text-ink after:absolute after:inset-x-0 after:-bottom-[5px] after:h-[2px] after:rounded-full after:bg-ink"
                        : "font-normal text-ink-3 hover:text-ink",
                    )}
                  >
                    <span>{SHORT[d.key]}</span>
                  </button>
                );
              })}
            </div>
            <div
              id={`meeting-${activeRow.key}`}
              role="tabpanel"
              className="flex max-w-[720px] scroll-mt-4 flex-col gap-3"
            >
              <h2 className="sr-only">{SHORT[activeRow.key]}</h2>
              {activeRow.key === "transcript" &&
                (record?.capture?.speakerBleed || recordUsable(record)) && (
                  <div className="flex items-center justify-between gap-3">
                    {record?.capture?.speakerBleed ? (
                      <p className="m-0 text-meta text-ink-3">{headphonesNextTime}</p>
                    ) : (
                      <span />
                    )}
                    {recordUsable(record) && (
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
                )}
              {activeRow.key === "transcript" && recordUsable(record) && !transcriptOpen ? (
                <TranscriptHint
                  moment={record.review?.moments?.[0]}
                  ask={canAsk ? (words) => askerRef.current?.(words) : null}
                />
              ) : (
                <Document
                  view={view}
                  row={activeRow}
                  who={who}
                  invite={!allDocs.some((x) => x.key === "brief")}
                  onChanged={onChanged}
                  onVerdict={moves.onVerdict}
                />
              )}
            </div>
          </div>
        )}
        <section
          ref={setChat}
          id="meeting-chat"
          aria-label="What you asked about this meeting"
          className="flex max-w-[720px] flex-col gap-2.5 empty:hidden"
        />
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
              : { start: startOf(m), end: endOf(m) }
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
  const { at, when } = timesOf(view);
  const key =
    m.flags?.transcriptOnly || m.flags?.retainedChat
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
        <WriteUpTab
          record={record}
          meeting={view.meeting.title || "a meeting"}
          meetingId={view.meeting.id}
          writeUpId={view.meeting.recording?.writeUp?.documentId ?? null}
          retainedChat={Boolean(
            view.meeting.flags?.transcriptOnly || view.meeting.flags?.retainedChat,
          )}
          onChanged={onChanged}
          onVerdict={onVerdict}
        />
      ) : row.key === "writeUp" && view.meeting.recording?.writeUp?.documentId ? (
        <BriefDocument id={view.meeting.recording.writeUp.documentId} meetingId={view.meeting.id} />
      ) : !usable || !record ? (
        <p
          className={
            row.state === "drafting" || record?.writeUp?.writing ? "working m-0" : "m-0 text-ink-3"
          }
        >
          {row.key === "writeUp" ? writeUpSaid(row, record) : transcriptSaid(row, record)}
        </p>
      ) : (
        <TranscriptTab record={record} onChanged={onChanged} />
      )}
      {(row.key === "transcript" || row.key === "writeUp") &&
        record?.transcript?.state === "failed" && (
          <RetryTranscript recordId={record.id} onChanged={onChanged} />
        )}
      {row.key === "writeUp" && row.why === "failed" && record && !record.writeUp?.failed && (
        <RetryWriteUp recordId={record.id} onChanged={onChanged} />
      )}
    </section>
  );
}

function RetryTranscript({ recordId, onChanged }: { recordId: string; onChanged: () => void }) {
  const { retryRecording } = useRecordingActionsApi();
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
  const { retryWriteUp } = useRecordingActionsApi();
  return (
    <TryAgain
      retry={retryWriteUp ? () => retryWriteUp(recordId) : null}
      failed="Atlas couldn't start the write-up again yet."
      onChanged={onChanged}
      className="self-start"
    />
  );
}

const overOf = ({ meeting: m, record }: MeetingView, now: number) =>
  record ? now >= record.endedAt : isOver(m, now);

function timesOf({ meeting: m, record }: MeetingView) {
  const at = record?.startedAt ?? startOf(m);
  const when = record
    ? `${timeOfDay(record.startedAt)} to ${timeOfDay(record.endedAt)}`
    : isAllDay(m)
      ? "All day"
      : `${timeOfDay(startOf(m))} to ${timeOfDay(endOf(m))}`;
  return { at, when };
}

function stats(day: string, when: string): Stat[] {
  return [["cal", <span key="day">{day}</span>, when, true]];
}

function momentOf(m: MeetingView["meeting"], now: number): "before" | "during" | "after" {
  if (isAllDay(m) || isOver(m, now)) return "after";
  return startOf(m) > now ? "before" : "during";
}
