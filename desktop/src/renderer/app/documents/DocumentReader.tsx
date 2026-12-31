// A document open: its sections in its writer's words and order, an index beside them, and
// Earlier and Later among documents of its kind.
import { type RefObject, useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import type {
  DocFile,
  DocSummary,
  DocumentStep,
  OpenDocument,
  ReaderSection,
  SourceRecord,
} from "../../api/documents";
import { useFile } from "../../api/files";
import { Icon, type IconName } from "../../components/icon";
import { Skeleton } from "../../components/page";
import { Markdown } from "../../components/markdown";
import { Button } from "../../components/ui/button";
import { useRepZone } from "../../api/settings";
import { dateIn, dayKeyIn } from "../../lib/time";
import type { Light } from "../../lib/lights";
import { alsoOn } from "../../lib/shelf-days";
import { useTimer } from "../../lib/timers";
import { useMinute } from "../../lib/use-now";
import { useNavigator } from "../../store/nav";
import { useLinks } from "../shell/links";
import { cn } from "../../lib/utils";
import { FileKeys } from "../files/FileKeys";
import { FileBody } from "../files/FileView";
import { PictureViewer } from "../files/PictureViewer";
import { isPictureNamed, viewedPicture } from "../files/viewed-pictures";
import { useFilesApi } from "../../api/published-files";
import { BesideGroup, BesidePieces, BesideRow, lightOf, type Lookable, WithBeside } from "../make";
import { docIcon, headingOf, kindName, topLine } from "./documents-words";

const GLYPH: Record<string, IconName> = {
  lead: "target",
  first_move: "flag",
  needs_you: "yes",
  money: "trend",
  the_day: "cal",
  overnight: "moon",
  watching: "watch",
};

/** From this many sections, a document has an index beside it. */
const INDEXED = 3;

function documentCopyBody(open: OpenDocument, fileText?: string): string {
  const { document: doc, sections } = open;
  const parts: string[] = [headingOf(doc)];
  if (doc.line) parts.push(doc.line);
  if (fileText?.trim()) {
    parts.push(fileText.trim());
  } else {
    for (const section of sections) {
      const content = section.md?.trim() || (section.lines ?? []).join("\n").trim();
      if (!content) continue;
      parts.push(section.label ? `${section.label}\n${content}` : content);
    }
  }
  return parts.join("\n\n");
}

/** "Wed Dec 23", of a day as YYYY-MM-DD. */
const dayWords = (day: string): string =>
  dateIn(Date.parse(`${day}T12:00:00Z`), "UTC", {
    weekday: "short",
    month: "short",
    day: "numeric",
  }).replace(",", "");

export function DocumentReader({
  open,
  copyText,
  sameDay,
  onStep,
  onOpenDocument,
  onOpenFile,
  onOpenMeeting,
}: {
  open: OpenDocument;
  copyText?: string | undefined;
  /** What else Atlas wrote for that day. */
  sameDay: readonly DocSummary[];
  onStep: (id: string) => void;
  onOpenDocument: (id: string) => void;
  onOpenFile: (file: DocFile) => void;
  onOpenMeeting: (meetingId: string, notAMeeting: boolean) => void;
}) {
  const titleId = useId();
  const navigator = useNavigator();
  const { document: doc, sections, briefId } = open;
  const body = useRef<HTMLDivElement>(null);
  const lit = useSectionInView(body, sections);
  const day = dayWords(doc.forDate);
  const now = useMinute().getTime();
  const light = lightOf({ as: "brief", doc }, docIcon(doc));
  const [copied, setCopied] = useState(false);
  const copyTimer = useTimer();
  const copyDocument = () => {
    const text = documentCopyBody(open, copyText);
    if (!text) return;
    void window.navigator.clipboard?.writeText(text).catch(() => undefined);
    setCopied(true);
    copyTimer.start(1_500, () => setCopied(false));
  };
  const jump = (key: string) =>
    body.current?.querySelector(`[data-key="${key}"]`)?.scrollIntoView({
      behavior: window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth",
      block: "start",
    });
  return (
    <article aria-labelledby={titleId} data-reading="" className="pb-6">
      <header className="mb-7 flex flex-col gap-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="-ml-1.5 inline-flex items-center gap-1 text-meta text-ink-2">
            <Pager step={open.earlier} word="Earlier" icon="left" onStep={onStep} />
            <span className="px-1">{day}</span>
            <Pager step={open.later} word="Later" icon="right" onStep={onStep} />
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            {doc.meeting?.id && (
              <Button
                variant="quiet"
                size="sm"
                onClick={() => onOpenMeeting(doc.meeting?.id ?? "", !!doc.meeting?.notAMeeting)}
              >
                <Icon name="cal" size="xs" />
                {doc.meeting.notAMeeting ? "Open in Calendar" : "Open the meeting"}
              </Button>
            )}
            {doc.origin?.routine && (
              <Button
                variant="quiet"
                size="sm"
                onClick={() => navigator.go("routines", { id: doc.origin?.routine?.id ?? "" })}
              >
                <Icon name="repeat" size="xs" />
                Open the routine
              </Button>
            )}
            {doc.kind === "post" && briefId && (
              <Button variant="quiet" size="sm" onClick={() => onOpenDocument(briefId)}>
                <Icon name="doc" size="xs" />
                The brief before it
              </Button>
            )}
            <Button variant="quiet" size="sm" onClick={copyDocument}>
              <Icon name={copied ? "check" : "copy"} size="xs" />
              {copied ? "Copied" : "Copy"}
            </Button>
          </div>
        </div>
        <div className="flex flex-col gap-1.5">
          <div className="contents">
            <span className="flex items-center gap-2 text-meta leading-5 text-ink-3">
              <span data-light={light} className="kind-ink flex text-ink-3">
                <Icon name={docIcon(doc)} size="s" solid />
              </span>
              {topLine(doc)}
            </span>
            <h1
              id={titleId}
              tabIndex={-1}
              className="m-0 font-display text-page text-balance outline-none"
            >
              {headingOf(doc)}
            </h1>
            {doc.line && <p className="m-0 mt-1 text-row leading-[1.55] text-ink-3">{doc.line}</p>}
          </div>
        </div>
      </header>
      <WithBeside
        beside={
          <>
            {!doc.attachment?.file && sections.length >= INDEXED && (
              <nav aria-label="Sections" className="flex flex-col gap-0.5 max-[1080px]:hidden">
                <h2 className="m-0 mb-2 text-meta font-medium text-ink">In this document</h2>
                {sections.map((section) => (
                  <button
                    key={section.key}
                    type="button"
                    aria-current={lit === section.key ? "true" : undefined}
                    onClick={() => jump(section.key)}
                    className={cn(
                      "flex items-center gap-2 py-[5px] pr-2 text-left text-meta transition-colors duration-[160ms]",
                      lit === section.key
                        ? "border-l-2 border-ink pl-[9px] font-bold text-ink"
                        : "border-l border-hair pl-2.5 text-ink-3 hover:text-ink [&_svg]:text-ink-4",
                    )}
                  >
                    <SectionGlyph sectionKey={section.key} />
                    {section.label}
                  </button>
                ))}
              </nav>
            )}
            {!!doc.sources?.records.length && <Read records={doc.sources.records} />}
            <BesidePieces
              name={alsoOn(Date.parse(`${doc.forDate}T12:00:00Z`), now, "UTC")}
              pieces={sameDay.map(lookOfDoc)}
              onOpen={onOpenDocument}
            />
          </>
        }
      >
        {doc.attachment?.file ? (
          <DocumentFile
            id={doc.attachment.file}
            title={headingOf(doc)}
            light={light}
            fromRoutine={!!doc.origin?.routine}
            session={doc.attachment.session}
          />
        ) : sections.length === 0 ? (
          <p className="m-0 text-meta text-ink-3">Atlas filed this document with no words in it.</p>
        ) : (
          <div data-light={light} className="reading-sheet">
            <div ref={body} data-reading-column className="flex flex-col gap-8">
              {sections.map((section) => (
                <SectionWords key={section.key} section={section} onOpenFile={onOpenFile} />
              ))}
            </div>
          </div>
        )}
      </WithBeside>
    </article>
  );
}

const lookOfDoc = (doc: DocSummary): Lookable => ({
  id: doc.id,
  title: headingOf(doc),
  icon: docIcon(doc),
  word: kindName(doc),
  source: { as: "brief", doc },
  facts: [],
});

/** What Atlas read to write it, each opening where it is kept. */
function Read({ records }: { records: readonly SourceRecord[] }) {
  const { opens, follow } = useSource();
  return (
    <BesideGroup name="What Atlas read">
      <div>
        {records.map((record, i) => (
          <BesideRow
            key={`${i}-${record.title}`}
            icon="eye"
            line={record.detail ?? record.unavailable}
            onOpen={opens(record) ? () => follow(record) : undefined}
          >
            {record.title}
          </BesideRow>
        ))}
      </div>
    </BesideGroup>
  );
}

function useSource() {
  const links = useLinks();
  return {
    opens: (record: SourceRecord) =>
      !!record.open && ("url" in record.open || links.leads(record.open.link)),
    follow: ({ open: to }: SourceRecord) => {
      if (!to) return;
      if ("url" in to) window.atlas.links.open(to.url);
      else links.follow(to.link);
    },
  };
}

export function Sources({
  records,
  label = "What Atlas read",
}: {
  records: readonly SourceRecord[];
  label?: string;
}) {
  const { opens, follow } = useSource();
  const [open, setOpen] = useState(false);
  const listId = useId();
  return (
    <section aria-label="Recorded sources" className="my-6 flex flex-col gap-1">
      <h3 className="label m-0">
        <button
          type="button"
          aria-expanded={open}
          aria-controls={listId}
          onClick={() => setOpen(!open)}
          className="flex items-center gap-1.5 rounded-[6px] text-left hover:text-ink"
        >
          <Icon
            name="chev"
            size="xs"
            className={cn(
              "transition-transform duration-150 motion-reduce:transition-none",
              open && "rotate-90",
            )}
          />
          {label}
          <span className="font-normal text-ink-3">· {records.length}</span>
        </button>
      </h3>
      <div id={listId} hidden={!open} className="flex flex-col gap-1 pl-5">
        {records.map((record, i) => (
          <p key={`${i}-${record.title}`} className="m-0 flex items-baseline gap-2 text-meta">
            <Icon name="watch" size="xs" />
            <span>
              {record.title}
              {record.detail ? `, ${record.detail}` : ""}
              {opens(record) ? (
                <>
                  {" · "}
                  <button
                    type="button"
                    onClick={() => follow(record)}
                    className="text-faint text-ink-2 underline decoration-ink-4 underline-offset-2"
                  >
                    Open it
                  </button>
                </>
              ) : record.unavailable ? (
                <span className="text-ink-3"> · {record.unavailable}</span>
              ) : null}
            </span>
          </p>
        ))}
      </div>
    </section>
  );
}

function SectionGlyph({ sectionKey }: { sectionKey: string }) {
  const glyph = GLYPH[sectionKey];
  return glyph ? <Icon name={glyph} size="xs" /> : null;
}

function Pager({
  step,
  word,
  icon,
  onStep,
}: {
  step: DocumentStep | undefined;
  word: "Earlier" | "Later";
  icon: "left" | "right";
  onStep: (id: string) => void;
}) {
  const zone = useRepZone();
  const name = step ? `${word}: ${dayWords(dayKeyIn(Date.parse(step.at), zone))}` : word;
  return (
    <Button
      variant="plain"
      size="icon-sm"
      disabled={!step}
      aria-label={name}
      title={step ? name : undefined}
      onClick={() => step && onStep(step.id)}
    >
      <Icon name={icon} size="s" />
    </Button>
  );
}

export function SectionWords({
  section,
  onOpenFile,
}: {
  section: ReaderSection;
  onOpenFile: (file: DocFile) => void;
}) {
  const glyph = GLYPH[section.key];
  const label = section.label ? (
    <h3 className="m-0 text-body leading-8 font-medium text-ink">{section.label}</h3>
  ) : null;
  return (
    <section
      data-key={section.key}
      className={cn(
        "grid scroll-mt-4 gap-x-4",
        glyph && "grid-cols-[18px_minmax(0,1fr)]",
        section.alarm && "rounded-inset bg-deny-soft px-3.5 py-3",
      )}
    >
      {glyph && <Icon name={glyph} className="mt-[7px] text-ink-2" />}
      <div className="flex min-w-0 flex-col gap-1">
        {label}
        {section.files ? (
          <SectionFiles files={section.files} onOpenFile={onOpenFile} />
        ) : section.md ? (
          <Markdown text={section.md} inner />
        ) : (
          (section.lines ?? []).map((line, i) => (
            <p key={`${i}-${line}`} className={cn("m-0", i === 0 && "font-bold text-ink")}>
              {line}
            </p>
          ))
        )}
      </div>
    </section>
  );
}

function SectionFiles({
  files,
  onOpenFile,
}: {
  files: DocFile[];
  onOpenFile: (file: DocFile) => void;
}) {
  const filesApi = useFilesApi();
  const [viewing, setViewing] = useState<number | null>(null);
  const pictures = files.filter((file) => isPictureNamed(file.name));
  return (
    <>
      <ul className="m-0 flex list-none flex-col gap-1.5 p-0">
        {files.map((file) => (
          <li key={file.id}>
            <button
              data-raw="row"
              type="button"
              onClick={() =>
                pictures.includes(file) ? setViewing(pictures.indexOf(file)) : onOpenFile(file)
              }
              className="leaf group flex w-full items-center gap-3 rounded-paper-2 p-2 pr-3.5 text-left text-body text-ink"
            >
              <Icon
                name={pictures.includes(file) ? "camera" : "file"}
                className="ml-1.5 text-ink-2"
              />
              <span className="min-w-0 flex-1 truncate">{file.name}</span>
              <Icon name="right" size="xs" />
            </button>
          </li>
        ))}
      </ul>
      {viewing !== null && (
        <PictureViewer
          pictures={pictures.map((file) => viewedPicture(filesApi, file))}
          at={viewing}
          onClose={() => setViewing(null)}
        />
      )}
    </>
  );
}

function useSectionInView(
  body: RefObject<HTMLDivElement | null>,
  sections: readonly ReaderSection[],
): string | null {
  const [inView, setInView] = useState<string | null>(sections[0]?.key ?? null);
  const [fits, setFits] = useState(true);
  useLayoutEffect(() => {
    const root = body.current;
    const page = root?.closest("main") ?? document.documentElement;
    if (!root) return;
    const measure = () => setFits(root.offsetHeight <= page.clientHeight);
    measure();
    const sized = new ResizeObserver(measure);
    sized.observe(root);
    sized.observe(page);
    return () => sized.disconnect();
  }, [body]);
  useEffect(() => {
    const root = body.current;
    if (!root || typeof IntersectionObserver === "undefined") return;
    const seen = new IntersectionObserver(
      (entries) => {
        const top = entries
          .filter((entry) => entry.isIntersecting)
          .sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)[0];
        if (top?.target instanceof HTMLElement) setInView(top.target.dataset.key ?? null);
      },
      { rootMargin: "0px 0px -60% 0px" },
    );
    for (const el of root.querySelectorAll("[data-key]")) seen.observe(el);
    return () => seen.disconnect();
  }, [body, sections]);
  return fits ? null : inView;
}

function DocumentFile({
  id,
  title,
  light,
  fromRoutine,
  session,
}: {
  id: string;
  title: string;
  light: Light;
  fromRoutine: boolean;
  session: string | undefined;
}) {
  const file = useFile(id);
  if (file.isError)
    return <p className="m-0 text-faint text-ink-3">Atlas can&apos;t open this file right now.</p>;
  if (!file.data)
    return file.data === null ? (
      <p className="m-0 text-faint text-ink-3">This file isn&apos;t kept any more.</p>
    ) : (
      <Skeleton />
    );
  return (
    <div className="flex flex-col gap-4">
      <FileKeys file={file.data} removable={false} chatLink={!fromRoutine} chat={session} />
      <div data-light={light} className="piece-read">
        <FileBody file={file.data} titled={title} />
      </div>
    </div>
  );
}
