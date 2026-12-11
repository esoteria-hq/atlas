// A document open: its sections in its writer's words and order, an index beside them, and
// Earlier and Later among documents of its kind.
import { type RefObject, useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import type {
  DocFile,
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
import { weekdayDateOf } from "../../lib/time";
import { useTimer } from "../../lib/timers";
import { useNavigator } from "../../store/nav";
import { useLinks } from "../shell/links";
import { cn } from "../../lib/utils";
import { FileKeys } from "../files/FileKeys";
import { FileBody } from "../files/FileView";
import { PictureViewer } from "../files/PictureViewer";
import { isPictureNamed, viewedPicture } from "../files/viewed-pictures";
import { useFilesApi } from "../../api/published-files";
import { docIcon, headingOf, topLine } from "./documents-words";

const GLYPH: Record<string, IconName> = {
  lead: "target",
  first_move: "flag",
  needs_you: "yes",
  money: "trend",
  the_day: "cal",
  overnight: "moon",
  watching: "eye",
};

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

export function DocumentReader({
  open,
  copyText,
  onStep,
  onOpenDocument,
  onOpenFile,
  onOpenMeeting,
}: {
  open: OpenDocument;
  copyText?: string | undefined;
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
  const day = weekdayDateOf(new Date(`${doc.forDate}T12:00:00`));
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
      <div className="mb-5 flex flex-col gap-2 border-b border-hair-2 pb-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="inline-flex items-center gap-1 rounded-[10px] border border-hair-2 bg-paper-2 px-1 py-0.5 text-meta text-ink-2">
            <Pager step={open.earlier} word="Earlier" icon="left" onStep={onStep} />
            <span className="px-1 tabular-nums">{day}</span>
            <Pager step={open.later} word="Later" icon="right" onStep={onStep} />
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            {doc.meeting?.id && (
              <Button
                variant="ghost"
                size="sm"
                onClick={() => onOpenMeeting(doc.meeting?.id ?? "", !!doc.meeting?.notAMeeting)}
              >
                <Icon name="cal" size="xs" />
                {doc.meeting.notAMeeting ? "Open in Calendar" : "Open the meeting"}
              </Button>
            )}
            {doc.origin?.routine && (
              <Button
                variant="ghost"
                size="sm"
                onClick={() => navigator.go("routines", { id: doc.origin?.routine?.id ?? "" })}
              >
                <Icon name="repeat" size="xs" />
                Open the routine
              </Button>
            )}
            {doc.kind === "post" && briefId && (
              <Button variant="ghost" size="sm" onClick={() => onOpenDocument(briefId)}>
                <Icon name="doc" size="xs" />
                The brief before it
              </Button>
            )}
            <Button variant="ghost" size="sm" onClick={copyDocument}>
              <Icon name={copied ? "check" : "copy"} size="xs" />
              {copied ? "Copied" : "Copy"}
            </Button>
          </div>
        </div>
        <span className="mt-1 flex items-center gap-1.5 text-faint text-ink-3">
          <Icon name={docIcon(doc)} size="s" />
          {topLine(doc)}
        </span>
        <h1 id={titleId} tabIndex={-1} className="m-0 font-display text-page outline-none">
          {headingOf(doc)}
        </h1>
        {doc.line && <p className="m-0 text-row leading-[1.55] text-ink-3">{doc.line}</p>}
      </div>
      {doc.attachment?.file ? (
        <DocumentFile
          id={doc.attachment.file}
          fromRoutine={!!doc.origin?.routine}
          session={doc.attachment.session}
        />
      ) : sections.length === 0 ? (
        <p className="m-0 text-faint text-ink-3">Atlas filed this document with no words in it.</p>
      ) : (
        <div
          className={cn(
            "grid gap-8 max-[900px]:grid-cols-1",
            sections.length >= 4 ? "grid-cols-[max-content_minmax(0,1fr)]" : "grid-cols-1",
          )}
        >
          <nav
            aria-label="Sections"
            className={cn(
              "sticky top-4 flex flex-col gap-0.5 self-start max-[900px]:hidden",
              sections.length < 4 && "hidden",
            )}
          >
            <span className="label mb-2">In this document</span>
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
          <div ref={body} data-reading-column className="flex max-w-[720px] flex-col gap-[22px]">
            {sections.map((section) => (
              <SectionWords key={section.key} section={section} onOpenFile={onOpenFile} />
            ))}
          </div>
        </div>
      )}
      {!!doc.sources?.records.length && <Sources records={doc.sources.records} />}
    </article>
  );
}

export function Sources({
  records,
  label = "What Atlas read",
}: {
  records: readonly SourceRecord[];
  label?: string;
}) {
  const links = useLinks();
  const [open, setOpen] = useState(false);
  const listId = useId();
  const opens = (record: SourceRecord) =>
    !!record.open && ("url" in record.open || links.leads(record.open.link));
  const follow = ({ open: to }: SourceRecord) => {
    if (!to) return;
    if ("url" in to) window.atlas.links.open(to.url);
    else links.follow(to.link);
  };
  return (
    <section aria-label="Recorded sources" className="my-5 flex flex-col gap-1">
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
          <span className="font-normal text-ink-3 tabular-nums">· {records.length}</span>
        </button>
      </h3>
      <div id={listId} hidden={!open} className="flex flex-col gap-1 pl-5">
        {records.map((record, i) => (
          <p key={`${i}-${record.title}`} className="m-0 flex items-baseline gap-2 text-meta">
            <Icon name="eye" size="xs" />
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
  const name = step ? `${word}: ${weekdayDateOf(new Date(step.at))}` : word;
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
  const label = section.label ? <h3 className="label m-0">{section.label}</h3> : null;
  return (
    <section
      data-key={section.key}
      className={cn(
        "flex scroll-mt-4 flex-col gap-2",
        section.alarm && "rounded-inset bg-deny-soft px-3.5 py-3",
      )}
    >
      {glyph ? (
        <header className="flex items-center gap-2">
          <Icon name={glyph} size="xs" className="text-ink-3" />
          {label}
        </header>
      ) : (
        label
      )}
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
              className="flex w-full items-center gap-2.5 rounded-inset border border-hair bg-paper-2 px-3 py-2 text-left hover:bg-paper-3 active:scale-[0.97]"
            >
              <Icon name={pictures.includes(file) ? "camera" : "file"} size="s" />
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
  fromRoutine,
  session,
}: {
  id: string;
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
      <FileBody file={file.data} />
    </div>
  );
}
