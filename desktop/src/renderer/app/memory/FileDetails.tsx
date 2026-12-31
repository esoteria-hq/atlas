// Everything Atlas knows: every memory file a section at a time, the sections down the side.
import { useState } from "react";
import type { MemoryFiles } from "../../api/memory";
import { useRepZone } from "../../api/settings";
import { Icon } from "../../components/icon";
import { lightOfIcon } from "../../components/icon-light";
import { usePassingStatus } from "../../components/toast";
import { AtlasOut, useUnanswered } from "../../components/atlas-out";
import { AtlasLine, Page, type Stat } from "../../components/page";
import { whenOf } from "../../lib/time";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { PageAsk } from "../page-ask/PageAsk";
import { usePageAsk } from "../page-ask/use-page-ask";
import { BusinessSection, SellingSection, VoiceSection } from "./FileSections";
import { ArchivedSection } from "./ArchivedSection";
import { DontRelearn } from "./ForgetLine";
import { LearnedSection, LinesSection } from "./LineSections";
import { CARD, Unread } from "./memory-parts";
import { learnedFrom, lineSaid, type MemorySection, type NewLine, SECTIONS } from "./memory-words";
import { useFileChanges } from "./use-file-changes";
import { useMemoryAsk, useMemoryQuestion } from "./use-memory-ask";

export function FileDetails({ section }: { section: MemorySection }) {
  const navigator = useNavigator();
  const { read, now, counts, week, spec } = useMemoryAsk(section);
  const changes = useFileChanges();
  const asking = usePageAsk(spec.page);
  const question = useMemoryQuestion(asking);
  const [lit, setLit] = useState<ReadonlySet<string>>(() => new Set());
  const [landed, setLanded] = usePassingStatus();
  const out = useUnanswered([read]);
  const files = read.data;
  const name = SECTIONS.find((s) => s.key === section)?.name ?? "Memory";
  const go = (key: MemorySection) => navigator.go("memory", { tab: key });
  const kept = Object.entries(counts).filter(([key]) => key !== "learned" && key !== "archived");
  const known = kept.every(([, n]) => n !== null);
  const total = kept.reduce<number>((sum, [, n]) => sum + (n ?? 0), 0);
  const stats: Stat[] = [
    ...(known ? [["layers", total, total === 1 ? "line" : "lines"] as const] : []),
    ...(files?.learned ? [["plus", week.length, "new this week"] as const] : []),
  ];
  const see = () => {
    const learned = week.filter((line) => line.section === "learned");
    const first = learned[0];
    setLit(new Set(learned.map((line) => line.key)));
    if (first) setLanded(`Recently learned: ${lineSaid(first.shown)}`);
    go(first ? "learned" : "voice");
  };
  if (out)
    return (
      <Page title="Everything Atlas knows">
        <AtlasOut />
      </Page>
    );
  return (
    <Page
      title="Everything Atlas knows"
      stats={stats}
      line={
        <WeekLine
          files={files}
          pending={read.isPending}
          week={week}
          now={now}
          onSee={section === "learned" ? null : see}
        />
      }
    >
      <p className="sr-only" role="status" aria-live="polite">
        {changes.said || landed}
      </p>
      <div className="flex flex-col gap-5">
        <SectionNav current={section} counts={counts} pending={read.isPending} onGo={go} />
        <article aria-label={name} className={CARD}>
          <Unread
            pending={read.isPending}
            failed={read.isError || (!!files && files[fileOf(section)] === null)}
            what={WHAT[section]}
            onRetry={() => void read.refetch()}
          >
            {files && (
              <Section
                section={section}
                files={files}
                now={now}
                lit={lit}
                changes={changes}
                onAsk={question}
              />
            )}
          </Unread>
        </article>
      </div>
      <DontRelearn />
      <PageAsk spec={spec} asking={asking} />
    </Page>
  );
}

const WHAT: Record<MemorySection, string> = {
  you: "what Atlas knows about you",
  context: "your context",
  business: "the facts Atlas keeps",
  sell: "your How you sell sheet",
  preferences: "your preferences",
  voice: "your voice",
  learned: "what Atlas learned",
  archived: "your archived memory",
};

const fileOf = (section: MemorySection): keyof MemoryFiles =>
  section === "sell" ? "selling" : section === "you" ? "about" : section;

function Section({
  section,
  files,
  now,
  lit,
  changes,
  onAsk,
}: {
  section: MemorySection;
  files: MemoryFiles;
  now: Date;
  lit: ReadonlySet<string>;
  changes: ReturnType<typeof useFileChanges>;
  onAsk: (question: string) => boolean;
}) {
  switch (section) {
    case "business":
      return (
        files.business && (
          <BusinessSection business={files.business} now={now} changes={changes} onAsk={onAsk} />
        )
      );
    case "sell":
      return files.selling && <SellingSection fields={files.selling} changes={changes} />;
    case "you":
      return (
        files.about && (
          <LinesSection
            file="about"
            lines={files.about.lines}
            full={files.about}
            now={now}
            changes={changes}
            onAsk={onAsk}
          />
        )
      );
    case "context":
      return (
        files.context && (
          <LinesSection
            file="context"
            lines={files.context}
            full={null}
            now={now}
            changes={changes}
            onAsk={onAsk}
          />
        )
      );
    case "preferences":
      return (
        files.preferences && (
          <LinesSection
            file="preferences"
            lines={files.preferences}
            full={null}
            now={now}
            changes={changes}
            onAsk={onAsk}
          />
        )
      );
    case "voice":
      return (
        files.voice && (
          <VoiceSection voice={files.voice} now={now} changes={changes} onAsk={onAsk} />
        )
      );
    case "learned":
      return (
        files.learned && (
          <LearnedSection learned={files.learned} now={now} lit={lit} changes={changes} />
        )
      );
    case "archived":
      return (
        files.archived && <ArchivedSection lines={files.archived} now={now} changes={changes} />
      );
    default:
      return null;
  }
}

const newestFrom = (line: NewLine) =>
  line.source && USERS_OWN_WORD.has(line.source.kind)
    ? `when ${learnedFrom(line)}`
    : `from ${learnedFrom(line)}`;
const USERS_OWN_WORD = new Set(["told", "corrected", "kept"]);

function WeekLine({
  files,
  pending,
  week,
  now,
  onSee,
}: {
  files: MemoryFiles | undefined;
  pending: boolean;
  week: NewLine[];
  now: Date;
  onSee: (() => void) | null;
}) {
  const zone = useRepZone();
  if (pending) return <AtlasLine text="Reading what Atlas knows." />;
  if (!files?.learned) {
    return (
      <AtlasLine text="Atlas can't read what it learned right now; it comes back when Atlas does." />
    );
  }
  const newest = week[0];
  if (!newest) return null;
  return (
    <AtlasLine
      text={`Atlas learned ${week.length} ${week.length === 1 ? "thing" : "things"} this week, most recently ${newestFrom(newest)}, ${whenOf(new Date(newest.at), now, zone).replace(/^today /, "")}.`}
      acts={onSee ? [{ label: "See them", run: onSee }] : []}
    />
  );
}

function SectionNav({
  current,
  counts,
  pending,
  onGo,
}: {
  current: MemorySection;
  counts: Record<MemorySection, number | null>;
  pending: boolean;
  onGo: (section: MemorySection) => void;
}) {
  return (
    <nav
      aria-label="What Atlas knows, by section"
      className="grid grid-cols-8 gap-1.5 max-[1000px]:grid-cols-4"
    >
      {SECTIONS.map((s) => {
        const on = s.key === current;
        return (
          <button
            data-raw="tab"
            key={s.key}
            type="button"
            aria-current={on ? "page" : undefined}
            onClick={() => onGo(s.key)}
            className={cn(
              "grid min-w-0 grid-cols-[1fr_auto] content-start items-center gap-y-2.5 rounded-[14px] p-3 text-left transition-[background-color,box-shadow] duration-150",
              on ? "bg-paper-2 shadow-(--shadow-card)" : "[@media(hover:hover)]:hover:bg-paper",
            )}
          >
            <span
              data-light={on ? lightOfIcon(s.icon) : undefined}
              className="kind-ink flex text-ink-3"
            >
              <Icon name={s.icon} size="m" solid={on} />
            </span>
            <b
              className={cn(
                "col-span-2 row-start-2 text-meta leading-[1.25] font-medium",
                on ? "text-ink" : "text-ink-2",
              )}
            >
              {s.name}
            </b>
            <em className="col-start-2 row-start-1 text-faint text-ink-3 not-italic">
              {counts[s.key] ??
                (pending ? <i className="inline-block h-2.5 w-4 rounded-[6px] bg-paper-3" /> : "")}
            </em>
          </button>
        );
      })}
    </nav>
  );
}
