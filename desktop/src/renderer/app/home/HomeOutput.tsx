// Home's Today: everything Atlas finished for the user today that needs nothing from them.
import { useStore } from "@nanostores/react";
import { atom } from "nanostores";
import { useEffect, useState } from "react";
import { type DocSummary, useDocuments } from "../../api/documents";
import { isUrgentAlert, resultsOf, useExecutionCards } from "../../api/executions";
import { useHomeResults, useResultsShown, useTodayRecords } from "../../api/home-results";
import { $openNeedKey, useNeeds } from "../../api/needs";
import { useTeammates } from "../../api/teammates";
import type { TrailEntry } from "../../api/trail";
import { useNavigator } from "../../store/nav";
import { $target, dropRow, pickRow } from "../../store/voice";
import { findingRead, foundToday, readFinding } from "../../store/found-today";
import { useSyncState } from "../../store/sync-state";
import type { SyncState } from "../../api/sync";
import type {
  ExecutionCard,
  PrimaryDeliveryLink,
  SeenCard,
  TeammateView,
} from "../../../contract/generated";
import { useDiscoveryVisibility } from "../../api/first-discovery";
import { aboutWords } from "../../components/card-frame";
import { OutOfDateNote, useOutOfDate } from "../../components/out-of-date";
import { ReadFailed, Skeleton } from "../../components/page";
import { putAwayFor } from "../../components/row-hand";
import { clockIn, daysFrom, pastWhenOf } from "../../lib/time";
import { useRepZone, useTimeZone } from "../../api/settings";
import { useNow } from "../../lib/use-now";
import { bringOpenedIntoView } from "../shell/open-in-view";
import { $comingBackTo } from "../shell/keep-place";
import { ResultCard } from "../cards/ResultCard";
import { AppPlate } from "../approvals";
import { resultIcon, resultLight, workLogo } from "../cards/result-mark";
import { ReasonPlace } from "../cards/DismissReasons";
import { $whyDismissed, leavingFinding } from "../../store/dismiss-reasons";
import { CutWords } from "../../components/cut-words";
import { HomeMore, HomeRow, HomeRows, HomeSection, newName } from "./home-parts";
import { HomeResult, ownWordsMarked } from "./HomeResult";
import { homeByWords } from "./result-words";
import { useOpenDoc } from "./use-open-doc";
import { docIcon, headingOf, kindName, titleLook, topLine, unreadName } from "../documents";
import { CategoryTag, WorkCategoryTag } from "../approvals";
import { TeammateAvatar } from "../teammates/TeammateAvatar";
import { iconOf, isNoCardResult } from "../trail";

type OutputLine =
  | { kind: "wrote"; at: number; doc: DocSummary }
  | { kind: "found"; at: number; work: ExecutionCard }
  | { kind: "did"; at: number; record: TrailEntry };

const keyOf = (line: OutputLine) =>
  line.kind === "wrote"
    ? `wrote:${line.doc.id}`
    : line.kind === "found"
      ? `found:${line.work.id}`
      : `did:${line.record.id}`;

const NONE: readonly string[] = [];

function isPrimaryDeliveryRead(
  delivery: PrimaryDeliveryLink | null | undefined,
  sync: SyncState,
  fallbackAtSec?: number,
): boolean {
  if (!delivery) return false;
  const cursor = sync.seen_cursors[delivery.session_id];
  if (cursor === undefined) return false;
  const deliveredAt = delivery.delivered_at ?? fallbackAtSec;
  return deliveredAt !== undefined && Number.isFinite(deliveredAt) && cursor >= deliveredAt;
}

function isDocRead(doc: DocSummary, sync: SyncState): boolean {
  if (doc.readAt !== null) return true;
  return isPrimaryDeliveryRead(doc.attachment?.primaryDelivery, sync, Date.parse(doc.at) / 1000);
}

/** How Today's output stands; "empty" only once every read has answered with nothing today. */
export const $homeOutput = atom<"reading" | "failed" | "empty" | "some">("reading");
const SINCE_LAST = 5;
/** What came in is a stack: this many deep, and the rest a press away. */
const DEEP = 6;

/** The morning briefs that stood first in this window. */
const first = new Set<string>();

/** `told`: the meetings with a leaf of their own, which holds their brief. */
export function HomeOutput({ told }: { told: readonly string[] }) {
  const navigator = useNavigator();
  const documents = useDocuments();
  const openDoc = useOpenDoc();
  const { data: teammates = [] } = useTeammates({ includeHidden: true });
  const primaryTeammate = teammates.find((member) => member.is_primary) ?? null;
  const syncState = useSyncState();
  const now = useNow(60_000);
  const timeZone = useTimeZone();
  const zone = timeZone.data?.name;
  const today = (at: number) => daysFrom(at, now, zone) === 0;
  const cards = useExecutionCards();
  const unseen = useHomeResults();
  const todays = useTodayRecords();
  const needs = useNeeds();
  const leaving = leavingFinding(useStore($whyDismissed));
  const findings = (
    cards.data && !timeZone.isPending
      ? foundToday(cards.data.cards, resultsOf(cards.data.cards), zone, new Date(now), leaving)
      : []
  ).filter((work) => !work.status_card && !isUrgentAlert(work) && today(work.scheduled_at * 1000));
  const asking = findings.some((work) => work.id === leaving?.id) ? 1 : 0;
  const [opened, setOpened] = useState<string | null>(null);
  // One card at a time over the row: what waits, opened, puts away what was being read.
  useEffect(() => {
    if (!opened) return;
    const stop = $openNeedKey.listen((key) => key && setOpened(null));
    return () => {
      stop();
      dropRow(opened);
    };
  }, [opened]);
  const [reading, setReading] = useState<TrailEntry | null>(null);
  const noCard = (unseen.data ?? []).filter(
    (record) => isNoCardResult(record) && record.display?.link?.to !== "session" && !!record.at,
  );
  const isToday = (record: TrailEntry) => !!record.at && today(Date.parse(record.at));
  const keepReading = (records: TrailEntry[]) =>
    reading && opened === `did:${reading.id}` && !records.some((r) => r.id === reading.id)
      ? [...records, reading]
      : records;
  const unseenIds = new Set(noCard.map((record) => record.id));
  const listed = [
    ...noCard.filter(isToday),
    ...(todays.data ?? []).filter(
      (record) =>
        !unseenIds.has(record.id) &&
        !!record.flags?.wentWithoutCard &&
        record.display?.link?.to !== "session" &&
        isToday(record),
    ),
  ];
  const results = keepReading(listed).filter(isToday);
  const carded = new Set(findings.map((work) => work.id));
  const [all, setAll] = useState(false);
  const written = documents.data?.documents ?? [];
  // One leaf a call: its brief is in the meeting's own, and once it is written up, in that.
  const saidElsewhere = (doc: DocSummary) =>
    doc.kind === "pre" &&
    !!doc.meeting?.id &&
    (told.includes(doc.meeting.id) ||
      written.some((one) => one.kind === "post" && one.meeting?.id === doc.meeting?.id));
  const wrote = written.filter(
    (doc) =>
      doc.kind !== "document" &&
      !saidElsewhere(doc) &&
      today(Date.parse(doc.at)) &&
      !(doc.origin?.taskId && carded.has(doc.origin.taskId)),
  );
  // Read, it keeps its place until the window closes: nothing moves as the user comes back.
  const brief = wrote.find(
    (doc) => doc.kind === "morning" && (first.has(doc.id) || !isDocRead(doc, syncState)),
  );
  if (brief) first.add(brief.id);
  const lines: OutputLine[] = [
    ...findings.map((work) => ({ kind: "found" as const, at: work.scheduled_at * 1000, work })),
    ...wrote
      .filter((doc) => doc !== brief)
      .map((doc) => ({ kind: "wrote" as const, at: Date.parse(doc.at), doc })),
    ...results.map((record) => ({
      kind: "did" as const,
      at: record.at ? Date.parse(record.at) : 0,
      record,
    })),
  ].sort((a, b) => b.at - a.at);
  const earlier: OutputLine[] =
    lines.length === 0 && !brief
      ? keepReading(noCard.filter((record) => !isToday(record)))
          .map((record) => ({
            kind: "did" as const,
            at: record.at ? Date.parse(record.at) : 0,
            record,
          }))
          .sort((a, b) => b.at - a.at)
      : [];
  const returning = earlier.length > 0;
  const backTo = useStore($comingBackTo);
  if (!all && !returning && backTo && lines.slice(DEEP).some((line) => keyOf(line) === backTo))
    setAll(true);
  const whole = returning ? earlier : lines;
  const rows = all ? whole : whole.slice(0, returning ? SINCE_LAST : DEEP);
  const settled =
    needs.bothListsRead &&
    [documents, cards, unseen, todays].every((read) => !read.isPending && !read.isFetching);
  useResultsShown(
    settled ? rows.flatMap((line) => (line.kind === "did" ? [line.record.id] : [])) : NONE,
  );
  const count = returning ? earlier.length : lines.length + (brief ? 1 : 0);
  const reads = [documents, cards, unseen, todays];
  const outOfDate = useOutOfDate(reads);
  const loading = count === 0 && reads.some((read) => read.isPending);
  const failed = count === 0 && !loading && reads.some((read) => read.isError);
  const stands = count > 0 ? "some" : loading ? "reading" : failed ? "failed" : "empty";
  useEffect(() => {
    $homeOutput.set(stands);
  }, [stands]);
  if (loading)
    return (
      <HomeSection label="Updates">
        <div className="home-note leaf">
          <Skeleton rows={1} />
        </div>
      </HomeSection>
    );
  if (failed)
    return (
      <div className="home-note leaf">
        <ReadFailed
          what="today's work"
          busy={reads.some((read) => read.isFetching)}
          onRetry={() => {
            for (const read of reads) void read.refetch();
          }}
        />
      </div>
    );
  if (count === 0) return null;
  const openPrimary = (delivery: PrimaryDeliveryLink) => {
    navigator.go("session", {
      id: delivery.session_id,
      message: `s${delivery.message_id}`,
    });
  };
  const toggle = (key: string) => () => {
    if (opened !== key) {
      if ($openNeedKey.get()) putAwayFor(document.activeElement);
      pickRow(key);
      if (key.startsWith("found:")) readFinding(key.slice("found:".length), zone);
      bringOpenedIntoView(() =>
        document.querySelector<HTMLElement>(`main [data-card="${CSS.escape(key)}"]`),
      );
    }
    setOpened(opened === key ? null : key);
  };
  return (
    <HomeSection
      label={returning ? "Since you were last here" : "Updates"}
      count={count - asking || undefined}
    >
      {(brief || rows.length > 0) && (
        <HomeRows>
          {brief && (
            <Wrote
              doc={brief}
              pinned={!isDocRead(brief, syncState)}
              primary={primaryTeammate}
              onOpen={() => openDoc(brief)}
            />
          )}
          {rows.map((line) => {
            const key = keyOf(line);
            switch (line.kind) {
              case "found":
                return (
                  <Finding
                    key={key}
                    rowKey={key}
                    work={line.work}
                    primary={primaryTeammate}
                    open={opened === key}
                    onToggle={toggle(key)}
                    onJumpPrimary={openPrimary}
                  />
                );
              case "wrote":
                return (
                  <Wrote
                    key={key}
                    doc={line.doc}
                    primary={primaryTeammate}
                    onOpen={() => openDoc(line.doc)}
                  />
                );
              case "did":
                return (
                  <Did
                    key={key}
                    rowKey={key}
                    record={line.record}
                    open={opened === key}
                    onToggle={() => {
                      setReading(line.record);
                      toggle(key)();
                    }}
                  />
                );
              default: {
                const _exhaustive: never = line;
                return _exhaustive;
              }
            }
          })}
          {rows.length < whole.length && (
            <HomeMore
              words={`${whole.length - rows.length} more${returning ? "" : " today"}`}
              onOpen={() => setAll(true)}
            />
          )}
        </HomeRows>
      )}
      {outOfDate && (
        <div className="home-note leaf">
          <OutOfDateNote />
        </div>
      )}
    </HomeSection>
  );
}

/** The hour a thing came in; the day too, once that isn't today. */
function useWhen(at: number): { said: string; today: boolean } {
  const zone = useRepZone();
  const now = new Date(useNow(60_000));
  const today = daysFrom(at, now.getTime(), zone) === 0;
  return today ? { said: clockIn(at, zone), today } : { said: pastWhenOf(at, now, zone), today };
}

function briefKindLabel(doc: Pick<DocSummary, "kind" | "meeting">): string | null {
  if (doc.kind === "morning") return "Morning brief";
  if (doc.kind === "pre") return doc.meeting?.notAMeeting ? null : "Pre-meeting brief";
  if (doc.kind === "post") return "Post-meeting brief";
  return null;
}

/** What the clock calls it: a call's brief is not the call. */
const spokenOf = (doc: DocSummary): string => {
  const word = doc.kind === "pre" ? "Brief" : doc.kind === "post" ? "Write-up" : null;
  return word ? `${word}: ${headingOf(doc)}` : headingOf(doc);
};

/** Its hour, and before it what kind of page it is or who sent it, where the plate can't say. */
const kindAndHour = (kind: string | null, at: string) => (kind ? `${kind} · ${at}` : at);

function Wrote({
  doc,
  primary,
  pinned = false,
  onOpen,
}: {
  doc: DocSummary;
  primary: TeammateView | null;
  /** The morning's brief, first until it is read. */
  pinned?: boolean;
  onOpen: () => void;
}) {
  const syncState = useSyncState();
  const read = !pinned && isDocRead(doc, syncState);
  const made = Date.parse(doc.at);
  const { said: at, today } = useWhen(made);
  const from = doc.attachment?.primaryDelivery ? (primary?.name ?? "Atlas") : null;
  return (
    <HomeRow
      {...(from ? { lead: <TeammateLead primary={primary} /> } : { icon: docIcon(doc) })}
      title={<CutWords className={read ? titleLook(read) : undefined}>{headingOf(doc)}</CutWords>}
      line={doc.line || undefined}
      when={kindAndHour(briefKindLabel(doc) ?? from, at)}
      {...(today ? { time: { at: made, title: spokenOf(doc) } } : {})}
      label={unreadName(headingOf(doc), !read)}
      description={(pinned
        ? [from, kindName(doc), doc.line, at]
        : [from ?? "Wrote", doc.line ? kindName(doc) : null, doc.line || topLine(doc), at]
      )
        .filter(Boolean)
        .join(", ")}
      onOpen={onOpen}
      listKey={`wrote:${doc.id}`}
    />
  );
}

/** Atlas's own mark, in the plate's place, on what it sent the user in their chat. */
function TeammateLead({ primary }: { primary: TeammateView | null }) {
  return <TeammateAvatar color={primary?.avatar_color} size="lg" />;
}

function resultSeen(record: TrailEntry): readonly SeenCard[] {
  const id = record.id.startsWith(CARD_RECORD) ? record.id.slice(CARD_RECORD.length) : "";
  return id ? [{ card_id: id, card: "approval" }] : [];
}

const CARD_RECORD = "card:";

function Did({
  rowKey,
  record,
  open,
  onToggle,
}: {
  rowKey: string;
  record: TrailEntry;
  open: boolean;
  onToggle: () => void;
}) {
  const lit = useStore($target) === rowKey;
  const done = record.at ? Date.parse(record.at) : 0;
  const { said, today } = useWhen(done);
  const at = record.at ? said : null;
  return (
    <HomeRow
      icon={iconOf(record)}
      title={
        record.flags?.unseen ? (
          record.text
        ) : (
          <CutWords className="font-normal text-ink-2">{record.text}</CutWords>
        )
      }
      line={ownWordsMarked(homeByWords(record.attribution?.by)) || undefined}
      when={at}
      {...(done && today ? { time: { at: done, title: record.text } } : {})}
      end={
        <CategoryTag
          figureOnly
          {...(record.value?.financial !== undefined ? { financial: record.value.financial } : {})}
          {...(typeof record.value?.worth === "object" ? { worth: record.value.worth } : {})}
        />
      }
      label={newName(record.text, !!record.flags?.unseen)}
      expanded={open}
      description={["Did", homeByWords(record.attribution?.by), at].filter(Boolean).join(", ")}
      onOpen={onToggle}
      listKey={rowKey}
      card={rowKey}
      lit={lit}
      onClose={onToggle}
      seen={resultSeen(record)}
      body={open && <HomeResult record={record} />}
    />
  );
}

function summaryOf(communication: string | null | undefined): string | undefined {
  if (!communication) return undefined;
  const collapsed = communication.replace(/\s+/g, " ").trim();
  if (!collapsed) return undefined;
  if (collapsed.length <= 140) return collapsed;
  const cut = collapsed.slice(0, 140);
  return `${cut.slice(0, cut.lastIndexOf(" ")).replace(/[\s,;:.]+$/, "")}…`;
}

function Finding({
  rowKey,
  work,
  primary,
  open,
  onToggle,
  onJumpPrimary,
}: {
  rowKey: string;
  work: ExecutionCard;
  primary: TeammateView | null;
  open: boolean;
  onToggle: () => void;
  onJumpPrimary: (delivery: PrimaryDeliveryLink) => void;
}) {
  const seen = useDiscoveryVisibility<HTMLSpanElement>(work.id);
  const lit = useStore($target) === rowKey;
  const zone = useRepZone();
  const syncState = useSyncState();
  const delivery = work.primary_delivery ?? null;
  const read =
    (findingRead(work.id, zone) || isPrimaryDeliveryRead(delivery, syncState, work.scheduled_at)) &&
    (delivery !== null || !open);
  const at = clockIn(work.scheduled_at * 1000, zone);
  const from = delivery ? (primary?.name ?? "Atlas") : null;
  const fact = summaryOf(work.communication) ?? aboutWords(work) ?? undefined;
  const light = resultLight(work);
  const logo = workLogo(work);
  return (
    <HomeRow
      {...(from
        ? { lead: <TeammateLead primary={primary} /> }
        : logo
          ? { lead: <AppPlate id={logo} light={light} small /> }
          : { icon: resultIcon(work) })}
      {...(!from || light === "amber" ? { light } : {})}
      title={
        <span ref={seen}>
          <CutWords className={read ? "font-normal text-ink-2" : undefined}>{work.title}</CutWords>
        </span>
      }
      fact={fact}
      when={kindAndHour(from, at)}
      time={{ at: work.scheduled_at * 1000, title: work.title }}
      end={<WorkCategoryTag work={work} figureOnly />}
      label={newName(work.title, !read)}
      description={[from ?? "Found", aboutWords(work), at].filter(Boolean).join(", ")}
      listKey={rowKey}
      card={rowKey}
      lit={lit}
      seen={[{ card_id: work.id, card: "atlas" }]}
      {...(delivery
        ? {
            onOpen: () => {
              readFinding(work.id, zone);
              onJumpPrimary(delivery);
            },
          }
        : {
            expanded: open,
            onOpen: onToggle,
            onClose: onToggle,
            body: open && (
              <ReasonPlace place={{ list: "found", work }}>
                <ResultCard work={work} />
              </ReasonPlace>
            ),
          })}
    />
  );
}
