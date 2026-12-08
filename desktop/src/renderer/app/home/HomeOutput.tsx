import { useStore } from "@nanostores/react";
import { atom } from "nanostores";
import { useEffect, useState } from "react";
import { type DocSummary, useDocuments } from "../../api/documents";
import { resultsOf, useExecutionCards } from "../../api/executions";
import { useHomeResults, useResultsShown, useTodayRecords } from "../../api/home-results";
import { needCounts, useNeeds } from "../../api/needs";
import type { TrailRecord } from "../../api/trail";
import { useNavigator } from "../../store/nav";
import { $target, dropRow, pickRow } from "../../store/voice";
import { findingRead, foundToday, readFinding } from "../../store/found-today";
import type { ExecutionCard, SeenCard } from "../../../contract/generated";
import { useDiscoveryVisibility } from "../../api/first-discovery";
import { aboutWords } from "../../components/card-frame";
import { OutOfDateNote, useOutOfDate } from "../../components/out-of-date";
import { ReadFailed, Skeleton } from "../../components/page";
import { clockIn, daysFrom } from "../../lib/time";
import { useRepZone, useTimeZone } from "../../api/settings";
import { useNow } from "../../lib/use-now";
import { bringOpenedIntoView } from "../shell/open-in-view";
import { $comingBackTo } from "../shell/keep-place";
import { useShorterThan } from "../../lib/use-window-height";
import { ResultCard } from "../cards/ResultCard";
import { ReasonPlace } from "../cards/DismissReasons";
import { $whyDismissed, leavingFinding } from "../../store/dismiss-reasons";
import { HomeMore, HomeRow, HomeRows, HomeSection, newName, ROW_TIME } from "./home-parts";
import { HomeResult, ownWordsMarked } from "./HomeResult";
import { docIcon, headingOf, kindName, titleLook, topLine, unreadName } from "../documents";
import { CategoryTag, WorkCategoryTag } from "../approvals";
import { byWords, iconOf, isNoCardResult } from "../trail";

type OutputLine =
  | { kind: "wrote"; at: number; doc: DocSummary }
  | { kind: "found"; at: number; work: ExecutionCard }
  | { kind: "did"; at: number; record: TrailRecord };

const keyOf = (line: OutputLine) =>
  line.kind === "wrote"
    ? `wrote:${line.doc.id}`
    : line.kind === "found"
      ? `found:${line.work.id}`
      : `did:${line.record.id}`;

const NONE: readonly string[] = [];

/** How Today's output stands; "empty" only once every read has answered with nothing today. */
export const $homeOutput = atom<"reading" | "failed" | "empty" | "some">("reading");
const SINCE_LAST = 5;

export function HomeOutput() {
  const navigator = useNavigator();
  const documents = useDocuments();
  const now = useNow(60_000);
  const timeZone = useTimeZone();
  const zone = timeZone.data?.name;
  const dayDelta = (at: number) => daysFrom(at, now, zone);
  const today = (at: number) => dayDelta(at) === 0;
  const cards = useExecutionCards();
  const unseen = useHomeResults();
  const todays = useTodayRecords();
  const needs = useNeeds();
  const holding = !needs.bothListsRead || needCounts(needs.items).stops > 0;
  const low = useShorterThan(760);
  const lowest = useShorterThan(640);
  const leaving = leavingFinding(useStore($whyDismissed));
  const findings = (
    cards.data && !timeZone.isPending
      ? foundToday(cards.data.cards, resultsOf(cards.data.cards), zone, new Date(now), leaving)
      : []
  ).filter((work) => !work.status_card && today(work.scheduled_at * 1000));
  const asking = findings.some((work) => work.id === leaving?.id) ? 1 : 0;
  const [opened, setOpened] = useState<string | null>(null);
  useEffect(() => (opened ? () => dropRow(opened) : undefined), [opened]);
  const [reading, setReading] = useState<TrailRecord | null>(null);
  const noCard = (unseen.data ?? []).filter(
    (record) => isNoCardResult(record) && record.link?.to !== "session" && !!record.at,
  );
  const isToday = (record: TrailRecord) => !!record.at && today(Date.parse(record.at));
  const keepReading = (records: TrailRecord[]) =>
    reading && opened === `did:${reading.id}` && !records.some((r) => r.id === reading.id)
      ? [...records, reading]
      : records;
  const unseenIds = new Set(noCard.map((record) => record.id));
  const listed = [
    ...noCard.filter(isToday),
    ...(todays.data ?? []).filter(
      (record) =>
        !unseenIds.has(record.id) &&
        !!record.wentWithoutCard &&
        record.link?.to !== "session" &&
        isToday(record),
    ),
  ];
  const results = keepReading(listed).filter(isToday);
  const carded = new Set(findings.map((work) => work.id));
  const [all, setAll] = useState(false);
  const wrote = (documents.data?.documents ?? []).filter(
    (doc) =>
      doc.kind !== "document" &&
      today(Date.parse(doc.at)) &&
      !(doc.taskId && carded.has(doc.taskId)),
  );
  const brief = wrote.find((doc) => doc.kind === "morning" && !doc.readAt);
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
  const earlier = keepReading(noCard)
    .filter((record) => !!record.at && dayDelta(Date.parse(record.at)) < 0)
    .sort((a, b) => Date.parse(b.at ?? "") - Date.parse(a.at ?? ""));
  const earlierRows = earlier.slice(0, SINCE_LAST);
  const shown = holding ? (lowest ? (brief ? 0 : 1) : brief ? 1 : low ? 2 : 3) : 6;
  const backTo = useStore($comingBackTo);
  if (!all && backTo && lines.slice(shown).some((line) => keyOf(line) === backTo)) setAll(true);
  const rows = all ? lines : lines.slice(0, shown);
  const settled =
    needs.bothListsRead &&
    [documents, cards, unseen, todays].every((read) => !read.isPending && !read.isFetching);
  useResultsShown(
    settled
      ? [
          ...rows.flatMap((line) => (line.kind === "did" ? [line.record.id] : [])),
          ...earlierRows.map((record) => record.id),
        ]
      : NONE,
  );
  const todayCount = lines.length + (brief ? 1 : 0);
  const hasOutput = todayCount > 0 || earlier.length > 0;
  const reads = [documents, cards, unseen, todays];
  const outOfDate = useOutOfDate(reads);
  const loading = !hasOutput && reads.some((read) => read.isPending);
  const failed = !hasOutput && !loading && reads.some((read) => read.isError);
  const stands = hasOutput ? "some" : loading ? "reading" : failed ? "failed" : "empty";
  useEffect(() => {
    $homeOutput.set(stands);
  }, [stands]);
  if (loading)
    return (
      <HomeSection label="Today">
        <Skeleton rows={3} />
      </HomeSection>
    );
  if (failed)
    return (
      <ReadFailed
        what="today's work"
        busy={reads.some((read) => read.isFetching)}
        onRetry={() => {
          for (const read of reads) void read.refetch();
        }}
      />
    );
  if (!hasOutput) return null;
  const open = (doc: DocSummary) => navigator.go("documents", { id: doc.id });
  const toggle = (key: string) => () => {
    if (opened !== key) {
      pickRow(key);
      if (key.startsWith("found:")) readFinding(key.slice("found:".length), zone);
      bringOpenedIntoView(() =>
        document.querySelector<HTMLElement>(`main [data-card="${CSS.escape(key)}"]`),
      );
    }
    setOpened(opened === key ? null : key);
  };
  const resultRow = (record: TrailRecord) => {
    const key = `did:${record.id}`;
    return (
      <Did
        key={key}
        rowKey={key}
        record={record}
        open={opened === key}
        onToggle={() => {
          setReading(record);
          toggle(key)();
        }}
      />
    );
  };
  const trail = { label: "All", go: () => navigator.go("trail") };
  const links = [
    ...((documents.data?.documents.length ?? 0) > 0
      ? [{ label: "Documents", go: () => navigator.go("documents") }]
      : []),
    trail,
  ];
  return (
    <>
      {todayCount > 0 && (
        <HomeSection label="Today" count={todayCount - asking || undefined} links={links}>
          {(brief || rows.length > 0) && (
            <HomeRows>
              {brief && <BriefRow brief={brief} onRead={() => open(brief)} />}
              {rows.map((line) => {
                const key = keyOf(line);
                switch (line.kind) {
                  case "found":
                    return (
                      <Finding
                        key={key}
                        rowKey={key}
                        work={line.work}
                        open={opened === key}
                        onToggle={toggle(key)}
                      />
                    );
                  case "wrote":
                    return <Wrote key={key} doc={line.doc} onOpen={() => open(line.doc)} />;
                  case "did":
                    return resultRow(line.record);
                  default: {
                    const _exhaustive: never = line;
                    return _exhaustive;
                  }
                }
              })}
              {rows.length < lines.length && (
                <HomeMore
                  words={`${lines.length - rows.length} more today`}
                  onOpen={() => setAll(true)}
                />
              )}
            </HomeRows>
          )}
          {outOfDate && <OutOfDateNote />}
        </HomeSection>
      )}
      {earlierRows.length > 0 && (
        <HomeSection
          label="Since you were last here"
          count={earlier.length}
          links={todayCount > 0 ? [trail] : links}
        >
          <HomeRows>{earlierRows.map(resultRow)}</HomeRows>
          {todayCount === 0 && outOfDate && <OutOfDateNote />}
        </HomeSection>
      )}
    </>
  );
}

function RowTime({ at }: { at: string }) {
  return <span className={ROW_TIME}>{at}</span>;
}

function Wrote({ doc, onOpen }: { doc: DocSummary; onOpen: () => void }) {
  const read = doc.readAt !== null;
  const at = clockIn(new Date(doc.at), useRepZone());
  return (
    <HomeRow
      icon={docIcon(doc)}
      title={<span className={read ? titleLook(read) : undefined}>{headingOf(doc)}</span>}
      line={doc.line || undefined}
      end={<RowTime at={at} />}
      label={unreadName(headingOf(doc), !read)}
      description={["Wrote", doc.line ? kindName(doc) : null, doc.line || topLine(doc), at]
        .filter(Boolean)
        .join(", ")}
      onOpen={onOpen}
      listKey={`wrote:${doc.id}`}
    />
  );
}

function resultSeen(record: TrailRecord): readonly SeenCard[] {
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
  record: TrailRecord;
  open: boolean;
  onToggle: () => void;
}) {
  const lit = useStore($target) === rowKey;
  const zone = useRepZone();
  const at = record.at ? clockIn(new Date(record.at), zone) : null;
  return (
    <HomeRow
      icon={iconOf(record)}
      done={record.out ? "out" : true}
      title={
        record.unseen ? record.text : <span className="font-normal text-ink-2">{record.text}</span>
      }
      line={ownWordsMarked(byWords(record.by)) || undefined}
      end={
        <>
          {at && <RowTime at={at} />}
          <CategoryTag
            figureOnly={!open}
            financial={record.financial}
            worth={typeof record.worth === "object" ? record.worth : undefined}
          />
        </>
      }
      label={newName(record.text, !!record.unseen)}
      expanded={open}
      description={["Did", byWords(record.by), at].filter(Boolean).join(", ")}
      onOpen={onToggle}
      listKey={rowKey}
      card={rowKey}
      lit={lit}
      onClose={onToggle}
      seen={resultSeen(record)}
      body={
        open && (
          <div className="animate-open py-2.5 pr-3 pl-12 motion-reduce:animate-none">
            <HomeResult record={record} bare />
          </div>
        )
      }
    />
  );
}

function BriefRow({ brief, onRead }: { brief: DocSummary; onRead: () => void }) {
  const at = clockIn(new Date(brief.at), useRepZone());
  return (
    <HomeRow
      icon={docIcon(brief)}
      unread
      title={headingOf(brief)}
      line={brief.line || kindName(brief)}
      end={<RowTime at={at} />}
      label={unreadName(headingOf(brief), true)}
      description={[kindName(brief), brief.line, at].filter(Boolean).join(", ")}
      onOpen={onRead}
      listKey={`wrote:${brief.id}`}
    />
  );
}

function Finding({
  rowKey,
  work,
  open,
  onToggle,
}: {
  rowKey: string;
  work: ExecutionCard;
  open: boolean;
  onToggle: () => void;
}) {
  const seen = useDiscoveryVisibility<HTMLSpanElement>(work.id);
  const lit = useStore($target) === rowKey;
  const zone = useRepZone();
  const read = findingRead(work.id, zone) && !open;
  const at = clockIn(work.scheduled_at * 1000, zone);
  return (
    <HomeRow
      icon="eye"
      title={
        <span ref={seen} className={read ? "font-normal text-ink-2" : undefined}>
          {work.title}
        </span>
      }
      end={
        <>
          <RowTime at={at} />
          <WorkCategoryTag work={work} figureOnly={!open} />
        </>
      }
      label={newName(work.title, !read)}
      expanded={open}
      description={["Found", aboutWords(work), at].filter(Boolean).join(", ")}
      onOpen={onToggle}
      listKey={rowKey}
      card={rowKey}
      lit={lit}
      onClose={onToggle}
      seen={[{ card_id: work.id, card: "atlas" }]}
      body={
        open && (
          <div className="animate-open py-2.5 pr-3 pl-12 motion-reduce:animate-none">
            <ReasonPlace place={{ list: "found", work }}>
              <ResultCard work={work} bare />
            </ReasonPlace>
          </div>
        )
      }
    />
  );
}
